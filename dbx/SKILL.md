---
name: dbx
description: 通过 DBX MCP（t8y2/dbx 的 dbx-mcp，工具名形如 dbx_query、dbx_search_schema、dbx_describe_table，按 connection_name 选连接）查询数据库，以及管理 DBX 里的连接和 MCP 权限（只读、允许的连接、工具白名单）。凡是要查库里的数据或表结构、核对某条记录 / 状态、统计数量、排查数据问题、写 SQL，或者新增 / 修改 / 排障数据库连接、收紧 MCP 权限、升级 dbx-mcp，都应使用，即使用户没提 DBX，只说「查一下库」「看下表里」「dev / 生产环境数据」。
---

# DBX：查库规范与连接管理

DBX 是一个桌面数据库客户端，`dbx-mcp` 是它的 MCP server：读 DBX 本地库里保存的连接，按 `connection_name` 选连接执行查询。本 skill 分两部分：
1. **查库**：怎样安全、准确地用这些工具拿数据。
2. **连接与权限**：连接和 MCP 权限都在 DBX 桌面应用里改，这里讲怎么核对。

脚本：`~/.claude/skills/dbx/scripts/dbx-info.py`（下文简称 `dbx-info.py`），只读概览：
- MCP 注册和 `dbx-mcp` 版本、签名
- 每个连接的名字、类型、地址、库，密码是否加密存储，连接参数里的 `time_zone`
- MCP 权限：全局只读、允许的连接、工具白名单、每个连接的单独规则，以及风险提示

它以只读方式打开 DBX 的本地库，不输出密码。不要用别的方式去读 `dbx.db` 或 `connection_secrets` 表。

本 skill 的行为说明对照 dbx-mcp 0.4.151（DBX 桌面 0.6.80）实测和源码核实；换版本后，涉及默认值、工具名的结论要重新核对。

## 开始前：弄清有哪些连接

先执行 `python3 -I ~/.claude/skills/dbx/scripts/dbx-info.py`，或者调用 `dbx_list_connections`。连接名就是查库时的 `connection_name`；`dbx_list_connections` 还会列出连接的备注（Note），用来区分环境。

- 用户点名了环境（dev / 测试 / 生产 / 某个连接名），就用对应的连接。
- 没点名，又存在多个同名库（比如同一个库分 dev 和生产两套），要先问用户，不要自己挑一个查。查错环境得到的结论是错的，而且查生产库本身就有成本和风险。
- 名字或备注表明是生产 / RDS / 线上的连接，只在用户明确要求时才查。
- 环境和连接的对应关系见 `envs` skill：环境清单里的 `db` 就是 DBX 的连接名。

## 查库规范

**用哪个工具**

| 要做什么 | 工具 |
|---|---|
| 执行查询 | `dbx_query`：只接受单条 SELECT / SHOW / DESC / EXPLAIN / WITH … SELECT；写语句、多语句、`EXPLAIN ANALYZE`、加锁读、`INTO OUTFILE`、`USE` 都会被拒绝 |
| 看执行计划 | `dbx_explain_query`：传查询本身，不要加 `EXPLAIN` 前缀；只估算，不执行 |
| 按关键字找表或列 | `dbx_search_schema`（`keyword` 匹配表名、列名和注释，最多搜 250 张表） |
| 看表结构 | `dbx_describe_table`；要给写 SQL 用的紧凑上下文时用 `dbx_get_schema_context`（`tables` 指定表，最多 20 张） |
| 列库、列表 | `dbx_list_databases`、`dbx_list_tables` |

- 不用 `dbx_execute_query` / `dbx_execute_batch` / `dbx_open_session` 查数据：它们是可写路径，靠全局只读兜底，`dbx_query` 本身就拒绝写。
- 不用 `dbx_open_table` / `dbx_execute_and_show`：它们在用户的 DBX 桌面上打开界面。

**先看结构，再写 SQL**
- 不要凭印象猜表名、列名或状态码含义：先 `dbx_search_schema` 找，再对目标表 `dbx_describe_table`。枚举值先用 `SELECT DISTINCT col` 或 `GROUP BY col` 看实际取值。
- 大表的查询先 `dbx_explain_query`，确认会走索引再执行。超时的查询拿不到任何结果；`timeout_secs` 可以单次调大，但先改写查询。

**控制结果量**
- 能用聚合（`COUNT`、`GROUP BY`、`MIN/MAX`）回答的问题，不要拉明细。
- 明细查询要只选需要的列，并显式加 `ORDER BY ... LIMIT n`，结果才确定、可复现。
- `dbx_query` 默认只返回 **100 行**，`max_rows` 最多 1000（再大也按 1000）。达到上限时结果末尾有一行 `... (showing N rows; the N-row cap was reached — the result may be truncated)`。看到它要说明结果不完整，然后改写查询（加条件或改用聚合），不要把截断后的数据当成全量来下结论。
- 每个字符串单元格默认只显示前 200 个字符，被截断时带 `[chars 0..200; next cell_char_offset=200]`。要看完整值用 `cell_char_limit`（最多 4000）和 `cell_char_offset` 翻页，只对需要的列这样做。

**时间与时区**
- DATETIME 按库里存的原值返回，不做时区换算，也不带 `Z` 后缀。
- 会话时区以服务端为准，各连接可能不同（实测有的是 `SYSTEM`，有的是 `+08:00`）。所以按时间过滤一律用 `UTC_TIMESTAMP()`，不要用 `NOW()`：`NOW()` 返回会话时区的时间，会差出几个小时。拿不准时先 `SELECT @@session.time_zone, NOW(), UTC_TIMESTAMP()`。
- 在 DBX 的连接参数里加 `time_zone=UTC`（或 `Z`）时，DBX 连上后会执行 `SET time_zone = '+00:00'`，`NOW()` 也就是 UTC 了；`dbx-info.py` 会显示每个连接有没有这个参数。
- 给用户展示时说明是 UTC，或者用 `CONVERT_TZ(col, '+00:00', '+08:00')` 换算后注明。

**只读与写操作**
- MCP 权限设为「只读」时，`dbx_execute_query` 等可写路径上的写语句也会被拒绝：`Error [MCP_READ_ONLY]: ... SQL write blocked.`（实测）。只读模式下，增删改连接的工具也不会出现在工具列表里。
- 只读是防线，不是许可。不要尝试用函数、存储过程、多语句或会话来绕过。
- 用户要改数据时，即使权限允许写，也只给出 SQL，由人来执行。SQL 要包括：
  1. 先执行的影响范围查询：`SELECT COUNT(*) ... WHERE <同一条件>`
  2. 变更语句：WHERE 条件要精确，必要时加 `LIMIT`
  3. 回滚语句，或者变更前备份相关行的 SELECT
- `dbx-info.py` 提示不是只读、或者某个连接有单独的可写规则时，要告诉用户。

**数据与隐私**
- 查询结果可能有手机号、邮箱、证件号、token 等敏感数据。只取回答问题需要的列；汇报时对这类值打码，不要把它们写进文件、提交或日志。

**汇报格式**：说明以下几点，用户才能复核和复现：
- 用的是哪个连接、哪个工具
- 执行的 SQL
- 返回行数，有没有被截断
- 时间列是什么时区

## 连接与权限

连接和 MCP 权限都保存在 DBX 的本地库里（macOS：`~/Library/Application Support/com.dbx.app/dbx.db`，可以用环境变量 `DBX_DATA_DIR` 改目录），由用户在 DBX 桌面应用里修改。

**新增或修改连接**
- 让用户在 DBX 里操作。密码由用户在 DBX 界面里输入，不要让用户把密码发到对话里，也不要用 `dbx_add_connection` / `dbx_update_connection`（它们要把密码作为工具参数传，只读模式下也不会出现）。
- DBX 把密码用 AES-256-GCM 加密后存进 `connection_secrets` 表，密钥放在 macOS 钥匙串（服务名 `com.dbx.app.secret-store.v1`），不会明文落盘。`dbx-info.py` 会核对每个连接的密码是不是加密存储。
- 连接名建议和环境清单里的 `db` 一致；用备注写清是哪个环境、是不是生产。不要在备注里写密码：MCP 客户端能看到备注。
- 改完用 `dbx-info.py` 核对，再用 `dbx_query` 跑一次 `SELECT 1` 确认能连通。

**MCP 权限**：在 DBX 的「设置 → MCP」里设置，每次请求都会重新读取。这是最关键的安全点：
- ❗ 从没配置过时，默认是**可写**（「数据读写」模式），所有连接、所有工具都开放（dbx-core 源码 `persistence/storage.rs`：未配置时 `read_only: false`、`allowed_connection_ids: None`、`allowed_tool_names: None`）。
- 应当这样设：
  - 权限模式：只读
  - 允许的连接：只勾需要查的连接。不勾选（`null`）时，以后在 DBX 里新建的连接（包括生产库）会自动暴露给 MCP
  - 工具：只留 `dbx_list_connections`、`dbx_list_databases`、`dbx_list_tables`、`dbx_describe_table`、`dbx_search_schema`、`dbx_get_schema_context`、`dbx_query`、`dbx_explain_query`
- 连接级的只读保护、生产保护在任何模式下都是上限，不会被全局设置放宽。
- `dbx-info.py` 会逐项检查上面几条，🟡 提示要告诉用户，由用户在 DBX 里改。

**MCP 注册与升级**
- 注册在 `~/.claude.json` 的 `mcpServers.dbx`，命令是 DBX 安装的二进制 `~/.dbx/bin/dbx-mcp`（版本写在同目录的 `.dbx-mcp-version`），不用 `npx -y @dbx-app/mcp-server`：那样每次启动都可能拉到新版本。
- 二进制由 DBX 桌面应用安装和升级。`dbx-info.py` 会显示版本和签名团队，应为 `TVDM965TDL`，与 DBX.app 一致。
- 修改 `~/.claude.json`、`claude mcp add/remove` 都属于修改用户配置，执行前要列出完整命令，等用户批准。
- 升级后先看 release notes，再用 `dbx-info.py` 和一次实际查询核对；工具列表在会话启动时注册，增删工具后要重启会话或在 `/mcp` 里重连 dbx。

## 排障

| 现象 | 处理 |
|---|---|
| 会话里没有 `dbx_*` 工具 | `claude mcp get dbx` 看是否注册、是否 Connected；刚注册或刚改了工具白名单时，重启会话或在 `/mcp` 里重连 |
| 找不到某个连接 | `dbx-info.py` 看连接是否存在、是否在允许的连接里；连接名要完全一致 |
| `KEYRING_ACCESS_FAILED` | 读不到钥匙串里的密钥。让用户先解锁钥匙串，在终端运行一次 `~/.dbx/bin/dbx-mcp --authorize-keychain`，系统询问时选「始终允许」，再重启会话。不要把这个参数加进 MCP 配置 |
| 连接超时或被拒绝 | 核对 host/port 是否需要 VPN、内网或 SSH 隧道；RDS 检查白名单 |
| `Error [MCP_READ_ONLY]` | 语句被只读权限拒绝。按「只读与写操作」给出 SQL，由用户执行，不要绕过 |
| 查询超时 | 先 `dbx_explain_query` 看执行计划，再加索引列上的条件、缩小时间范围或改用聚合 |
| 时间对不上，差几个小时 | 先查 `@@session.time_zone`；过滤时改用 `UTC_TIMESTAMP()` |
