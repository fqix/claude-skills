---
name: autoflow
description: 用 autoflow（配置驱动的终端自动化 CLI）执行或新增自动化流程：自动应答交互式命令里的密码、OTP 和确认提示，多步编排，对一组主机或集群批量执行，让 ssh / scp / rsync / git / VS Code Remote-SSH 自动通过 MFA 堡垒机，用无界面浏览器登录自己运维的 Web 系统，从自建 IdP 取 OAuth token，保管 TOTP 账号和密码（autoflow otp / pass / keepass）。凡是要把需要人工输入的命令或登录写成可复用流程、同一套步骤要跑多台机器、新增或修改 flow / secret、添加或迁移 OTP 账号、处理主密钥（AUTOFLOW_OTP_KEY）、在容器或 CI 里跑 autoflow、排查 autoflow 报错或退出码 2/3/4/124，或用户提到 autoflow、~/.config/autoflow 时都应使用，即使用户只说「每次都要输验证码，能不能自动」。Teleport、JumpServer 的 MFA 登录优先用 teleport / jumpserver skill。
---

# autoflow

autoflow 是一个单二进制 CLI，源码在 [fqix/autoflow](https://github.com/fqix/autoflow)，本机安装在 `~/go/bin/autoflow`。

- 本文和 `references/` 按 v0.14.0 写。先 `autoflow version` 核对，本机更旧时有些功能没有，先建议升级。
- 每个命令和子命令都有 `--help`，不确定接受哪些选项时先看它，不要凭记忆写。长选项两个横线，写在子命令之后（`autoflow otp list --json`）。
- 升级（会替换本机二进制，先告诉用户目标版本）：`curl -fsSL https://raw.githubusercontent.com/fqix/autoflow/main/install.sh | sh -s -- --dir ~/go/bin`，可加 `--version vX.Y.Z`；脚本会校验 sha256。升级后跑一次 `autoflow lint`。
- 配置在 `~/.config/autoflow/`：目录下所有 `*.yaml` 合并读取，是本机文件，不进 Git。只写秘密的**来源**，不写值。
- 完整字段见仓库 README 的「Configuration reference」，按场景写好的示例在 `examples/`（`examples/README.md` 有清单）。

## 按需读的参考

做到对应的事情之前先读，不用一次全读：

| 要做什么 | 读哪个 |
|---|---|
| 添加、导入、迁移 OTP 账号；主密钥；`autoflow pass`；没有钥匙串的机器用存储文件；相关报错 | [references/secrets.md](references/secrets.md) |
| KeePass 数据库；更换 Teleport / JumpServer 的密码或 OTP 种子 | [references/keepass.md](references/keepass.md) |
| 写 `when`、`needs`、`outputs`、`on_fail`、`sensitive`、`handoff`；相关 lint 报错 | [references/flow-syntax.md](references/flow-syntax.md) |
| 让 ssh / scp / VS Code Remote-SSH 自动过堡垒机 | [references/ssh-proxy.md](references/ssh-proxy.md) |
| 登录 Web 系统（browser step）、OAuth | [references/browser.md](references/browser.md) |
| 在容器或 CI 里运行、构建镜像 | [references/container.md](references/container.md) |
| Alfred 里的 `af` / `otp` / `pw` | [references/alfred.md](references/alfred.md) |

## 秘密的规则

任何时候都适用，细节在 `references/secrets.md`：

- 秘密不经过对话，也不进命令行参数。用户贴了 `otpauth://` 链接、密钥或密码时，提醒这算一次暴露。
- 可以直接做的只读操作：`autoflow otp list`、`autoflow otp key status`、`autoflow pass list`、`autoflow keepass ls`、`autoflow secrets check <名字>`（只显示长度）。
- 会把秘密打到 stdout 的命令，Claude 不要运行，把命令给用户在自己的终端执行：`pass show`、`pass gen`、`otp key new`、任何 `export --plain`。`otp code` 和 `otp list --codes` 只在用户要求时用。脚本里用变量接住、不显示出来的不算（例如 `container-image` skill 的 `image-sync.sh`）。
- 会改动密钥库、KeePass 或导出文件的命令（`add`、`rm`、`edit`、`import`、`export`、`set`、`init`、`migrate`、`rotate`），先给用户看完整命令、等批准；要输入秘密的由用户在自己的终端运行。
- Claude 的 Bash 没有终端，拿不到主密钥或 KeePass 口令时命令会以退出码 2 结束。这时把命令给用户，**不要绕过**：不自己去读钥匙串里的密钥，不塞进环境变量，不换别的方式取种子。

## 执行已有 flow

登录后要执行命令时，直接用 `exec`（v0.14.0 起），一步完成「检查、按需登录、执行」：

```bash
autoflow exec <flow> [-p k=v] -- <命令> [参数...]
```

- 登录有效就直接执行命令，失效才先登录；同时跑几条只登录一次。`--` 不能省。
- 登录过程写到 stderr，stdout 只有命令的输出，可以接管道；登录成功后退出码是命令自己的，登录失败时命令不会执行，退出码是 flow 的（见「退出码」）。
- flow 必须有 `check`，不能有 `handoff` 或 `proxy` 步骤。
- `exec` 只解决登录：后面的命令是修改类的，仍按用户的审批规则先批准，并把完整命令写给用户看。

单独查看或执行 flow：

1. `autoflow list` 查看有哪些 flow 和参数；`autoflow check --all [--json]` 一次列出所有登录是否有效、何时到期（只查看，不登录）。
2. `autoflow check <flow> [-p k=v]`：已满足（例如已经登录）就不要再执行。重复执行会多消耗 OTP，审计日志里也会多一条记录。check 配了 `expires` / `expires_in` 时，输出里会带到期时间（`expires 12-11 22:30 (1h30m left)`），汇报时一并引用。
3. `autoflow run <flow> [-p k=v]`。只想看计划时加 `--dry-run`：它会跑 guard 和 check（都是只读），但不取秘密、不执行 step；依赖图 flow 会先打印图，register 和输出用 `‹…›` 占位值显示。
4. 汇报时引用输出里的进度行（`✅ 1/2 › …`）和 check 结果作为依据。

flow 里如果包含修改类命令（改远程主机、改集群、删除文件），执行前仍要遵守用户的审批规则：配置写好了，不代表每次执行都已经获得批准。

## 批量执行

```bash
autoflow run <flow> --targets <分组或目标,...> [--parallel 4] [--fail-fast] [--json]
autoflow check <flow> --targets <分组> --json
```

- `--targets` 每项可以是 inventory 分组名（展开为成员），也可以是单个目标值；目标代入哪个参数由 `--target-param` 指定，flow 只有一个参数时可以省略。
- 全部目标先统一校验参数（`allow` / `allow_from`），有一个不合法就整体退出 2，任何目标都不会执行。
- 批量执行修改类 flow 前：
  - 先 `--dry-run`：汇总表里每个目标显示 `📝 planned`。
  - 再把目标列表和命令给用户确认。批量操作的影响面是单次的 N 倍，审批要覆盖全部目标。
  - 建议加 `--fail-fast`，出现第一个失败后不再启动新目标。
- 要把结果交给后续处理（统计、比对）时用 `--json`，从 `results[].status` / `exit_code` / `output` 取。终端或聊天里汇报时直接引用汇总表。
- 多个目标 `ensure` 同一个登录 flow 是安全的：同一个 ensure 目标串行执行，只会登录一次。

## 新增或修改 flow

1. 先说明方案：
   - 要自动化的命令、会出现哪些提示、用哪个秘密来源。
   - 如果是修改类操作，说明作用对象。
2. 写到 `~/.config/autoflow/<序号>-<主题>.yaml`，建议一个主题一个文件。改已有文件前，先把它备份到 scratchpad。
3. 按下面的安全默认值写：
   - 命令优先用**数组形式**（`run: [prog, arg]`），不经过 shell，不用处理转义。必须用字符串形式时，拼接参数要用 `{{quote .params.x}}`。lint 会按 bash 语法检查字符串形式的命令（包括 `check.run`、`on_fail` 和 `command` 来源），执行时仍用 `/bin/sh -c`，所以不要写只有 bash 才支持的语法（如 `[[ ]]`）。
   - 每个 `answers` 都要写得足够具体，并且保留 `max: 1`（默认值）。确实会重复出现的提示才放宽 `max`。
   - 一定要写 `fail` 规则，匹配「密码错误 / 被拒绝 / 账号锁定」等输出：命中后立即中止，也不会重试。
   - 会把凭据发给远程主机的 flow，要加 `params.allow` 白名单；如果走 ssh，还要加 `guards: [{ssh_direct: ...}]`。
   - 能判断「是否已达成」的 flow 都写 `check`：这样 flow 是幂等的，也能被其他 flow `ensure` 引用。
   - 会批量执行的 flow，把目标列表写进 `inventory` 分组，参数用 `allow_from: <分组>` 限定，不要把允许值散落在各个 flow 的 `allow` 里。
   - 秘密只能出现在 `answers[].send` 里，不要写进命令参数，也不要用 `command` 来源去回显秘密。
   - 后面的步骤只需要前面步骤的一两个值时，用 `outputs`（写 `$AUTOFLOW_OUTPUT`，读 `{{.steps.<id>.outputs.<key>}}`），不要用 `register` 再在模板里切字符串；命令临时取到的密码、token 放 `sensitive_outputs`，用 `send_reg: <id>.<key>` 发送。
4. 按顺序验证：
   1. `autoflow lint`
   2. `autoflow secrets check <新 secret>`：只显示长度，不显示值。
   3. `autoflow run <flow> --dry-run`
   4. 真实执行一次：会消耗 OTP 或产生副作用的，先告诉用户。
5. 新增的 secret 需要写入值时：OTP 账号让用户自己在终端运行 `autoflow otp add <名字>`；密码优先用 `autoflow pass add <名字> --user <用户名>`，同样由用户自己运行；放在系统密钥库里的其他秘密让用户自己执行写入命令（macOS：`security add-generic-password -s <service> -a <account> -w`，不带值会提示输入；Linux：`secret-tool store --label <名称> service <service> account <account>`，会提示输入），不要在对话里传递秘密。

## 退出码

| 码 | 含义 | 处理 |
|---|---|---|
| 0 | 成功，或 check 已满足 | — |
| 1 | step 失败、check 执行后仍不满足、命令非 0 退出；`check --all` 有登录失效；`doctor` 发现问题 | 看 `❌` 行和上面的输出 |
| 2 | 配置或用法错误（lint 不过、参数不在 allow 里、flow 不存在、未知命令或选项、OTP 主密钥拿不到或不匹配、模板引用的密码条目不存在） | 修配置或参数；**不要**通过放宽 allow 或删除 guard 绕过；主密钥、密码条目、KeePass 相关的见 references |
| 3 | 同一提示超过 `max` 次 | 多半是密码或 OTP 错了，被要求重输。**不要重试**，先跑 `autoflow doctor <flow>`（只检查，不登录），再告诉用户 |
| 4 | 命中 `fail` 规则 | 同上，不要重试 |
| 124 | 超时 | 网络或提示正则没匹配上（可以用 `--dry-run` 看实际要匹配的正则，对照 echo 出来的真实提示） |

## 排障

登录不上、原因不明时先跑 `autoflow doctor [flow]`（v0.14.0 起）：检查配置、要用的程序、秘密能否读取（只显示长度）、本机时间、浏览器和登录是否有效，不会登录，也不发送秘密。用字符串写的命令不检查程序。全部正常还是被拒绝，多半是保存的密码或 OTP 种子过期了。

| 现象 | 处理 |
|---|---|
| 一直卡到超时，echo 里能看到提示 | 正则没匹配上：提示里的括号、问号要转义；行尾有空格时用 `\s*$` |
| 提示出现了，但没有应答 | 同上；或者提示前有终端控制序列。autoflow 匹配的是原始输出，控制序列只在转发时去掉，正则不要依赖行首 `^` |
| guard `ssh_direct` 拒绝 | 目标配置了 ProxyJump / ProxyCommand。确认要连的确实是目标主机后再改 ssh 配置；不要删掉 guard |
| 输出里出现 `******` | 正常现象：已发送的秘密（包括终端回显）都会被屏蔽。 |
| `unknown flag: --xxx (see autoflow <命令> --help)` | 选项按命令归属：这个命令不接受该选项，或选项写在了子命令前面。看 `autoflow <命令> --help` |
| `unknown command "x" for "autoflow otp"` | 子命令拼错了；`autoflow otp --help` / `autoflow pass --help` 列出全部子命令 |

lint 和 `when` / `needs` / `outputs` 的报错见 `references/flow-syntax.md`；主密钥、密码条目的见 `references/secrets.md`；KeePass 的见 `references/keepass.md`；容器里的见 `references/container.md`。
