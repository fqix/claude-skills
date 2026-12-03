---
name: dbhub
description: 通过 DBHub MCP（bytebase/dbhub，工具名形如 execute_sql_<源>、search_objects_<源>）查询数据库，以及管理 DBHub 的数据源配置（dbhub.toml）。凡是要查库里的数据或表结构、核对某条记录 / 状态、统计数量、排查数据问题、写 SQL，或者新增 / 修改 / 排障 DBHub 数据源、升级 DBHub、处理配置里的明文密码，都应使用，即使用户没提 DBHub，只说「查一下库」「看下表里」「dev / 生产环境数据」。
---

# DBHub：查库规范与配置管理

DBHub 是一个 MCP server：把 `dbhub.toml` 里配置的每个数据源，暴露成一组按源命名的工具。本 skill 分两部分：
1. **查库**：怎样安全、准确地用这些工具拿数据。
2. **配置**：怎样新增或修改数据源，并让改动生效。

脚本目录：`~/.claude/skills/dbhub/scripts/`（下文简称 `scripts/`）

| 脚本 | 作用 |
|---|---|
| `dbhub-info.py [--config FILE]` | 只读概览：MCP 注册和版本、配置路径和权限、每个数据源对应的工具名、只读 / 行数上限、风险提示。不输出密码，DSN 中的凭据会打码 |
| `dbhub-launch.sh --config=FILE -- <启动命令>` | 可选的启动包装：把配置中的 `${VAR}` 从钥匙串（service=`dbhub`，account=变量名）取出设成环境变量，再启动 DBHub，配置里就不用写明文密码 |

## 开始前：弄清有哪些源

先执行 `python3 -I scripts/dbhub-info.py`。不要直接 `cat` 配置文件，因为里面可能有明文密码，会进入对话记录。

这个脚本会告诉你：
- 每个源的 `description`：说明是哪个环境、是否是生产 / RDS
- 对应的工具名：`execute_sql_<id>`、`search_objects_<id>`，id 里的非字母数字字符会变成 `_`
- 是否只读、`max_rows` 是多少
- `timezone` 等连接参数

当前会话里实际可用的工具，以工具列表为准。配置改了但还没重启会话时，两者可能不一致，见下文「生效方式」。

## 查库规范

**选对数据源**
- 用户点名了环境（dev / 测试 / 生产 / 某个源 id），就用对应的工具。
- 没点名，又存在多个同名库（比如同一个库分 dev 和生产两套），要先问用户，不要自己挑一个查。查错环境得到的结论是错的，而且查生产库本身就有成本和风险。
- 描述里标明生产 / RDS / 线上的源，只在用户明确要求时才查。

**先看结构，再写 SQL**
- 用 `search_objects_<id>` 查结构：
  - `object_type` 可选：schema / table / view / column / procedure / function / index
  - `pattern` 是 LIKE 模式
  - 按 `schema` / `table` 过滤
  - `detail_level` 可选 names / summary / full，先用 names 或 summary 缩小范围，再对目标表用 full
- 不要凭印象猜表名、列名或状态码含义。枚举值先用 `SELECT DISTINCT col` 或 `GROUP BY col` 看实际取值。
- 大表的查询先 `EXPLAIN`，只读模式允许 EXPLAIN，确认会走索引再执行。`query_timeout` 一般只有几十秒，超时的查询拿不到任何结果。

**控制结果量**
- 能用聚合（`COUNT`、`GROUP BY`、`MIN/MAX`）回答的问题，不要拉明细。
- 明细查询要只选需要的列，并显式加 `ORDER BY ... LIMIT n`，结果才确定、可复现。
- `max_rows` 是兜底：DBHub 会多取一行来探测，超出上限的结果会被截断并带上截断标记。看到截断，要说明结果不完整，然后改写查询（加条件或改用聚合），不要把截断后的数据当成全量来下结论。

**时间与时区**
- 先看源配置里的 `timezone` 和注释。`timezone = "Z"` 表示 DATETIME 按 UTC 存储和解读。
- 这种情况下，按时间过滤要用 `UTC_TIMESTAMP()`，不要用 `NOW()`：`NOW()` 返回的是会话本地时间，例如 +08:00，用它过滤会差出几个小时。
- 给用户展示时说明是 UTC，或者用 `CONVERT_TZ(col, '+00:00', '+08:00')` 换算后注明。

**只读与写操作**
- `readonly = true` 的工具由 DBHub 双重拦截：
  - 关键字白名单：MySQL 只允许 SELECT / WITH / EXPLAIN / SHOW / DESCRIBE / DESC
  - 只读事务加只读会话：DML 和 DDL 都会被服务端拒绝
- 只读是防线，不是许可。不要尝试用函数、存储过程或多语句来绕过。
- 用户要改数据时，即使工具可写，也只给出 SQL，由人来执行。SQL 要包括：
  1. 先执行的影响范围查询：`SELECT COUNT(*) ... WHERE <同一条件>`
  2. 变更语句：WHERE 条件要精确，必要时加 `LIMIT`
  3. 回滚语句，或者变更前备份相关行的 SELECT
- `dbhub-info.py` 提示某个工具「可写」时，要告诉用户。

**数据与隐私**
- 查询结果可能有手机号、邮箱、证件号、token 等敏感数据。只取回答问题需要的列；汇报时对这类值打码，不要把它们写进文件、提交或日志。

**汇报格式**：说明以下几点，用户才能复核和复现：
- 用的是哪个源、哪个工具
- 执行的 SQL
- 返回行数，有没有被截断
- 时间列是什么时区

## 配置管理

配置文件路径以 MCP 启动参数里的 `--config=` 为准，`dbhub-info.py` 会打印出来，常见位置是 `~/.config/dbhub/dbhub.toml`。

**修改前**
- 先备份到 scratchpad，并告诉用户备份路径。
- 不要读出或复述里面的密码。改动时只编辑需要的字段，用 Edit 对精确片段做替换。
- 配置文件不能进 Git，权限要保持 `600`。

**新增数据源**：`[[sources]]` 常用字段（v2.1.0 源码 `src/types/config.ts`）：
- 必填：`id`、`type`（postgres / mysql / mariadb / sqlserver / sqlite / oracle / clickhouse）
- 连接：`host`、`port`、`database`、`user`、`password`，或者整体写一个 `dsn`
- 建议填：`description`，要写清楚环境，比如 dev / 生产、是否只读，查库时靠它选源
- 可选参数：
  - 超时：`connection_timeout`、`query_timeout`（秒）
  - 时区和字符集：`timezone`（MySQL/MariaDB：`"Z"` / `"local"` / `"+08:00"`）、`charset`
  - 其他：`lazy`（首次查询时才连接）、`sslmode`
  - SSH 隧道：`ssh_host`、`ssh_port`、`ssh_user`、`ssh_key` 等
- 字段有类型限制，配置不符合时 DBHub 会**拒绝加载**（v2.1.0 `src/config/toml-loader.ts`）。从别的源复制配置时尤其要注意：
  - `timezone`、`charset`、`collation` 仅 MySQL / MariaDB 可用
  - `search_path`、`sslrootcert` 仅 PostgreSQL 可用；`sslrootcert` 还要求 `sslmode` 为 `verify-ca` 或 `verify-full`（`require` 只加密，不校验证书）
  - `[sources.session]` 仅 MySQL、PostgreSQL、ClickHouse 可用
  - `readonly`、`max_rows` 只能写在 `[[tools]]` 上，写在 `[[sources]]` 上会报错
  - 这些 `dbhub-info.py` 都会用 ❌ 标出来。要核实更多字段，直接看 GitHub 上对应版本 tag 的源码 `src/types/config.ts` 和 `src/config/toml-loader.ts`，不用去翻 npx 缓存里编译后的 dist。
- 密码处理：
  - 不要让用户把密码发到对话里。
  - 可以写成 `password = "<请填写>"`，让用户自己在编辑器里填；或者用环境变量引用 `password = "${DBHUB_<ID>_PASSWORD}"`，配合 `dbhub-launch.sh` 从钥匙串读取，见下文。
  - 引用了未设置的变量时，DBHub 会直接报错，不会拿占位符去登录，所以不会因此锁账号。

**为每个源显式声明工具**。这是最关键的安全点：
```toml
[[tools]]
name = "execute_sql"
source = "<id>"
readonly = true      # 不写 readonly，默认就是可写的
max_rows = 1000

[[tools]]
name = "search_objects"
source = "<id>"
```
- 源码依据：`policyFromReadonly(undefined)` 返回的是允许写；一个源没有任何 `[[tools]]` 时，默认给它 `execute_sql` 和 `search_objects`，其中 `execute_sql` 是可写的。
- 另外还有两个可选的内置工具：`explain_sql`、`health_check`。
- 改完用 `python3 -I scripts/dbhub-info.py --config <文件>` 校验：TOML 能否解析、id 是否重复、工具名后缀是否冲突、工具是否引用了不存在的源、哪些工具可写。🟡 提示要逐条处理或告诉用户。

**生效方式**
- DBHub 会监听配置文件并热加载连接。
- 但 STDIO 模式下工具列表只在启动时注册一次。新增或删除源、工具后，要重启 Claude Code 会话，或者在 `/mcp` 里重连 dbhub，新工具才会出现；只改已有源的连接参数，不用重启。
- 生效后，用新工具做一次 `search_objects`（object_type=schema）确认能连通。

**MCP 注册与升级**
- 注册信息在 `~/.claude.json` 的 `mcpServers`，DBHub 版本固定在 `@bytebase/dbhub@<版本>`。
- 升级前先看目标版本的 release notes，并和用户确认。修改 `~/.claude.json`、`claude mcp add/remove` 都属于修改用户配置，执行前要列出完整命令，等用户批准。
- 本 skill 里的行为说明，是对照 v2.1.0 源码核实的。换版本后，涉及默认值、工具名的结论要重新核对。

**去掉明文密码**（可选，需要用户同意）：
1. 用户录入密码：`security add-generic-password -s dbhub -a DBHUB_<ID>_PASSWORD -w`，`-w` 不带值，会提示输入。
2. 配置里改成 `password = "${DBHUB_<ID>_PASSWORD}"`。
3. MCP 的 command 改成 `scripts/dbhub-launch.sh` 的绝对路径，args 改成 `--config=<文件> -- npx -y @bytebase/dbhub@<版本> --transport stdio --config=<文件>`。
4. 重启会话后，用 `dbhub-info.py` 确认「密码来源：环境变量」，并实际查询一次。

## 排障

| 现象 | 处理 |
|---|---|
| 会话里没有某个源的工具 | `dbhub-info.py` 看配置里有没有这个源和它的工具；有的话，是 STDIO 工具列表还没刷新，重启会话或在 `/mcp` 里重连 |
| 连接超时或被拒绝 | 核对 host/port 是否需要 VPN、内网或 SSH 隧道（`ssh_*` 字段）；RDS 检查白名单 |
| `references unset environment variable(s)` | 配置里用了 `${VAR}`，但启动环境里没有。检查 `dbhub-launch.sh` 对应的钥匙串条目，或者 MCP 的 `env` |
| 只读工具报 `read-only` 相关错误 | 语句被只读策略拒绝。按「只读与写操作」给出 SQL，由用户执行，不要绕过 |
| 查询超时 | 先 EXPLAIN 看执行计划，再加索引列上的条件、缩小时间范围或改用聚合；不要随意调大 `query_timeout` |
| 时间对不上，差几个小时 | 对照 `timezone` 配置，过滤时改用 `UTC_TIMESTAMP()` |
