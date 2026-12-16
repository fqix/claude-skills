---
name: autoflow
description: 用 autoflow（配置驱动的终端自动化 CLI）执行或新增自动化流程：在 pty 里自动应答交互式命令（密码、OTP、确认提示）、登录后交还终端（handoff）、多步编排（run / interact / ensure，when / retry / register，命名输出 $AUTOFLOW_OUTPUT，按 needs 并行的依赖图，on_fail，sensitive）、对一组主机或集群批量执行（--targets / inventory）、作为 ssh ProxyCommand 让 ssh / scp / rsync / VS Code Remote-SSH 自动通过 MFA 堡垒机（autoflow proxy）、用无界面浏览器登录自己运维的 Web 系统并保存会话（browser step）、从自己的 IdP 获取 OAuth token、管理 TOTP 账号和密码（autoflow otp / pass、KeePass 数据库：批量导入、主密钥加密、导出导入、存储文件 AUTOFLOW_STORE_FILE）、在容器或 CI 里用镜像 ghcr.io/fqix/autoflow 运行。遇到这些情况都应使用：要自动化一个需要交互输入的命令、要把登录或操作步骤写成可复用流程、要在多台主机 / 多个集群上批量执行同一套步骤、要让 ssh / scp / rsync / git / VS Code Remote-SSH 经过需要密码或 OTP 的堡垒机时不再手动输入、要自动登录内部 Web 系统（Grafana、JumpServer Web、带 TOTP 的 SSO 页面）、要从自建 IdP（Keycloak 等）获取 OAuth token、要添加 / 导入 / 迁移 OTP 账号或处理 OTP 主密钥（AUTOFLOW_OTP_KEY、otp_key、报 "protected by a master key"）、要保存 / 导出 / 导入密码或在 flow 里用保存的用户名密码、要在容器或 CI 里运行或构建镜像、用户提到 autoflow 或 ~/.config/autoflow、要新增或修改 flow / secret、排查 autoflow 报错或退出码 2/3/4/124。Teleport、JumpServer 的 MFA 登录优先用 teleport / jumpserver skill。
---

# autoflow

autoflow 是一个单二进制 CLI，源码在 [fqix/autoflow](https://github.com/fqix/autoflow)，本机安装在 `~/go/bin/autoflow`。
- 本文按 v0.13.0 写。用标了「vX.Y.Z 起」的特性前，先 `autoflow version` 确认本机版本够新。
- v0.6.0 把命令行换成了 cobra，写命令时注意（旧版本不受影响）：
  - 长选项必须两个横线（`--dry-run`）；`-c`、`-p`、`-v` 是 `--config`、`--param`、`--verbose` 的短写。
  - 选项按命令归属：给了命令不用的选项会报 `unknown flag`（以前会被忽略），选项写在子命令之后（`autoflow otp list --json`）。
  - 每个命令和子命令都有 `--help`，不确定某个命令接受哪些选项时先看它，不要凭记忆写。
  - 补全脚本改由 cobra 生成（`autoflow completion bash|zsh|fish|powershell`）；存成文件的旧脚本要重新生成。
- 升级（会替换本机二进制，先告诉用户目标版本）：`curl -fsSL https://raw.githubusercontent.com/fqix/autoflow/main/install.sh | sh -s -- --dir ~/go/bin`，可加 `--version vX.Y.Z` 指定版本；脚本会校验 sha256。升级后跑一次 `autoflow lint` 确认现有配置仍然有效。
- 配置在 `~/.config/autoflow/`：目录下所有 `*.yaml` 合并读取，这些是本机文件，不进 Git。
- 配置里只写秘密的**来源**（系统密钥库、`autoflow otp` 账号、`autoflow pass` 密码、KeePass 数据库（v0.11.0 起；v0.8.0～v0.10.0 是 gopass 库）、cotp、内置 TOTP、命令、环境变量），不写值。`keychain` 来源在 macOS 上读钥匙串，在 Linux 上通过 `secret-tool` 读 Secret Service。
- 完整字段见仓库 README 的「Configuration reference」一节，按场景写好的示例在 `examples/`（`examples/README.md` 有清单）。

## 执行已有 flow

1. `autoflow list` 查看有哪些 flow 和参数。
2. `autoflow check <flow> [-p k=v]`：已满足（例如已经登录）就不要再执行。重复执行会多消耗 OTP，审计日志里也会多一条记录。check 配了 `expires` / `expires_in` 时，输出里会带到期时间（`expires 12-11 22:30 (1h30m left)`，v0.5.0 起），汇报时一并引用。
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

## OTP 账号（autoflow otp）

- autoflow 可以自己管理 TOTP 账号：存在系统密钥库 service `autoflow-otp` 里（macOS 钥匙串 / Linux Secret Service），在 flow 里用 `secrets: {x: {otp: {name: <名字>}}}` 引用。
- 只读操作可以直接做：`autoflow otp list`（只显示参数）、`autoflow otp key status`（是否启用了主密钥，见下文）。
- `autoflow otp code <名字>` 和 `autoflow otp list --codes` 会把验证码打到 stdout，也就进了对话：只在用户要求时使用，不要主动取。
- 下面这些会改动密钥库，要先给用户看完整命令、等用户批准：
  - `otp add`
  - `otp rm --yes`
  - `otp import --qr <图片>`（v0.5.0 起）、`otp import-cotp`：先跑 `--dry-run` 给用户看会导入哪些账号、叫什么名字
- `--qr` 的来源：图片文件、`clipboard`（剪贴板里的图片）或 `screen`（框选屏幕区域）。macOS 上 `--qr clipboard` 到 v0.11.0 都会报 `osascript: illegal option -- -`，v0.12.0 起才能用；旧版本先把图片存成文件再传路径。
- 批量导入（`otp import --qr`，v0.5.0 起）：把图片里的账号全部导入，支持 Google Authenticator 的导出二维码（转移账号 → 导出账号，`otpauth-migration://`）和普通 `otpauth://` 二维码。
  - 账号按签发方命名（`github`）；同批签发方重复或名字被占用时用「签发方-账号」。已存在的同一账号沿用原名并提示已存在，加 `--force` 才覆盖，重复导入是安全的。
  - 账号多时 Google Authenticator 会拆成多个二维码，输出里会提示 `export code 1 of 3`，逐个导入。HOTP 和 MD5 会跳过并提示。
  - `otp add <名字> --qr` 也接受只含一个账号的导出码。
- 密钥不要出现在对话或命令行参数里。`otp add` 只从这几个地方读取：隐藏输入的终端、管道、`--qr` 图片。
- 终端里的隐藏输入（`otp add`、`pass add`、`keepass set` 和口令、主密钥）v0.13.0 起每个字符显示一个 `*`，退格删一个、⌃U 清空、⌃C 中断；旧版本什么都不显示。用户说“输入了没反应”时，先确认版本。
  - `--qr` 可以是图片路径、`clipboard`（剪贴板图片）或 `screen`（让用户拖选屏幕区域）。
  - macOS 用自带的 CoreImage 识别，不用装工具；Linux 需要 `zbarimg`，剪贴板还要 `wl-paste` 或 `xclip`，截屏还要 `grim`+`slurp` / `gnome-screenshot` 等。缺什么报错里会写明。
  - `clipboard` 和 `screen` 需要用户在自己的桌面上操作。Claude 只能导入用户明确给出路径的图片文件。
  - 用户把 otpauth 链接贴到对话里时：提醒这算一次暴露，建议用户自己在终端运行 `autoflow otp add <名字>` 再粘贴。
- `otp add` 之后会显示当前验证码，让用户和手机上的核对一致。

## OTP 主密钥（v0.5.0 起）

默认每个账号以明文 `otpauth://` 链接存在密钥库里，任何以用户身份运行的进程都能静默读出来。启用主密钥后密钥库里只有密文，所有 `otp` 命令和用到 OTP 账号的 flow 都要拿到主密钥。v0.6.0 起，`autoflow pass` 保存的密码也由这把主密钥加密（见「密码」），所以 `pass` 命令和用到 `pass` 来源的 flow 同样需要它。

- **先看状态**：`autoflow otp key status`（只读，不需要密钥）。
  - `not protected by a master key`：没启用，行为和以前一样，下面的内容都不适用。
  - `protected by master key <标识>`：已启用。再看第二行：`... provides that key` 表示当前环境拿得到密钥；`no master key at hand` 表示拿不到。
- **autoflow 取密钥的顺序**：`AUTOFLOW_OTP_KEY`，其次 `AUTOFLOW_OTP_KEY_FILE`（文件权限须 0600）→ 配置里 `otp_key` 指向的 secret（写了才读）→ 在终端上提示输入（不回显，1 分钟没输入就报错）。提示出现在 flow 开始之前。
- **Claude 的 Bash 工具没有终端**，所以 `otp key status` 显示 `no master key at hand` 时，不要运行用到 OTP 账号的 flow，也不要运行 `autoflow otp code` 等命令。
  - v0.5.1 起，这种情况下 autoflow 会在 flow 开始前以退出码 2 退出，报 `protected by a master key`，不发送任何东西。
  - ❗ v0.5.0 有个 bug（v0.5.1 已修复）：flow 仍会启动，回答完密码提示后才在 OTP 一步失败（退出码 1），服务端会记一次失败的登录。所以先用 `autoflow version` 确认不是 v0.5.0；是的话先升级，不要靠「跑一下看报不报错」来判断。
- 拿不到密钥时：
  - 把命令给用户，让用户在自己的终端里运行（会提示输入密钥）。
  - **不要绕过**：不要自己去读钥匙串里的主密钥再塞进环境变量，不要让用户把密钥贴进对话，不要改用别的方式取种子。
  - 是否在配置里加 `otp_key`、或设置 `AUTOFLOW_OTP_KEY_FILE`，由用户决定：这两种做法都会让本机上的进程不经确认就能拿到验证码，属于降低保护的持久化配置，要先说明影响、等用户批准。
- **主密钥本身不经过对话**：
  - `autoflow otp key new` 会把新密钥打到 stdout。Claude 不要运行它，让用户自己在终端运行并存进密码管理器。
  - `otp key migrate`（启用保护并加密全部账号，可先 `--dry-run`）和 `otp key rotate`（换密钥）会改写密钥库、且要输入密钥：给用户完整命令，由用户在终端执行。迁移后没有恢复成明文的命令，密钥丢了所有账号都要重新绑定、所有保存的密码也读不出来，执行前要提醒。v0.6.0 起这两个命令和 `otp key status` 都覆盖密码条目。
  - 用户要把密钥放进系统密钥库时，给出命令让用户自己执行，不带值、由工具提示输入：macOS `security add-generic-password -s autoflow -a AUTOFLOW_OTP_KEY -w`（加 `-T ""` 后每次读取都要用户确认），Linux `secret-tool store --label 'autoflow OTP master key' service autoflow account AUTOFLOW_OTP_KEY`。再在配置里写 `secrets: {otp-master: {keychain: {service: autoflow, account: AUTOFLOW_OTP_KEY}}}` 和 `otp_key: otp-master`；也可以用 `command: "pass show ..."` 接密码管理器。
- 有了主密钥后，flow 里的写法不变（仍是 `secrets: {x: {otp: {name: <名字>}}}`）。

## 密码（autoflow pass，v0.6.0 起）

autoflow 可以自己保管密码：存在系统密钥库 service `autoflow-pass` 里，和 OTP 账号共用主密钥。同名的密码和 OTP 账号视为同一个登录。

- **密码只以密文存放**。没启用主密钥的密钥库不接受密码，报 `passwords are only stored encrypted with a master key`：让用户自己在终端执行 `autoflow otp key new` 和 `autoflow otp key migrate`（见「OTP 主密钥」），不要替用户做。
- 只读操作可以直接做：`autoflow pass list`（名字、用户名、网址、是否存了密码 / OTP，不显示秘密）。密钥库已保护而当前环境拿不到主密钥时它也会以退出码 2 结束，这时不要绕过。
- **会把密码打到 stdout 的命令，Claude 不要运行**，把命令给用户，让用户在自己的终端里执行：
  - `autoflow pass show <名字>`
  - `autoflow pass gen <名字>`（生成随机密码，保存后在 stdout 显示一次）
  - `autoflow pass export --plain`（明文导出全部密码和 OTP 种子）
- 密码不要出现在对话或命令行参数里。`pass add` 只从隐藏输入的终端（输两次）或管道读取：让用户自己运行 `autoflow pass add <名字> --user <用户名> [--url <网址>]`，不要由 Claude 用 `echo ... |` 喂进去。
- 下面这些会改动密钥库或写文件，先给用户看完整命令、等用户批准：
  - `pass edit <名字> --user / --url`（只改用户名和网址，密码不变；空值表示清除）
  - `pass rm <名字> --yes`（不可恢复；同名 OTP 账号不受影响，要删用 `otp rm`）
  - `pass export [名字...] --out <文件>`：默认导出密文，只有同一把主密钥能导入；文件权限 0600，已存在时要 `--force`
  - `pass import <文件|->`：先跑 `--dry-run` 给用户看会导入什么；已有条目保持不动，`--force` 才覆盖
- 导出文件同时包含密码和 OTP 账号。密文导出的文件可以当备份，但没有主密钥就没用；明文导出的文件按密码本身对待，用完就删，不要 cat 到对话里。
- 密码必须是单行的 UTF-8 文本，最长 1024 字节。

在 flow 里使用：

```yaml
secrets:
  tp_pw:  {pass: {name: teleport}}
  tp_otp: {otp:  {name: teleport}}
flows:
  teleport:
    steps:
      - interact:
          run: [tsh, login, "--user={{.pass.teleport.user}}"]
          answers:
            - {expect: 'Enter password', send: tp_pw}
            - {expect: 'Enter an OTP code', send: tp_otp}
```

- 模板用 `{{.pass.<名字>.user}}` / `{{.pass.<名字>.url}}` 读条目的用户名和网址；名字里有 `.` 或 `-` 时写 `{{(index .pass "my-login").user}}`。
  - 名字必须直接写出来，不能用参数或变量算出来（lint 会报 `index .pass needs the entry name as a quoted string`）。
  - 密码不是字段，只能通过 `send` 发送。
  - 读用户名和网址不需要主密钥，所以 `--dry-run` 能显示它们。
  - flow 需要执行时，会在第一个 step 之前查好用到的条目：条目不存在以退出码 2 结束，报 `no such password entry is stored`，什么都不会执行。check 已满足而被跳过的 flow 不会去查。
  - 条目存在但没填模板要读的字段（例如没有网址却读 `.url`）：v0.6.1 起同样在第一个 step 之前以退出码 2 结束，报 `the entry has no url (set it with autoflow pass edit <名字> --url <value>)`。这个预检按 flow 进行：前面已经通过 `ensure` 执行过的 flow 不受影响。
  - ❗ v0.6.0 没有字段预检：要到渲染该模板的那一步才失败（退出码 1，报 `map has no entry for key`），前面的步骤已经执行过。所以先 `autoflow version` 确认不是 v0.6.0；是的话先用 `autoflow pass list` 确认用到的字段都有值，或先跑 `--dry-run`。
  - 字段只有 `user` 和 `url`。v0.6.1 起写别的字段（包括 `.password`）lint 直接报 `a password entry has the fields user and url`。
  - 允许为空的字段用 `{{index .pass.<名字> "url"}}` 读取（名字里有 `.` 或 `-` 时写 `{{index (index .pass "my-login") "url"}}`）：没填时得到空字符串，不触发预检。只在确实可以为空时用，不要用它绕过预检。
- 模板见 autoflow 仓库的 `examples/skopeo.yaml`（两个私有镜像仓库的登录和镜像同步）。

## 编排进阶（依赖图 / 步骤间传值 / 失败分支 / on_fail / sensitive / handoff）

- **条件（when）**：❗ `when` 是 [expr](https://expr-lang.org) 表达式，不是模板。
  - 结果必须是布尔值，按真值判断的要写成显式比较：`params.host != ""`，不是 `params.host`；`reg.x.rc == 0`，不是 `reg.x.rc`。
  - 可读 `vars.<名>`、`params.<名>`、`reg.<名>.rc` / `.out`、`steps.<id>.outcome` / `.rc` / `.outputs.<键>`，`on_fail` 里还有 `fail.step` / `fail.error`；id 带 `-` 写 `steps["my-id"]`。名字要直接写出，不能计算（`reg[params.x]` 过不了 lint）。
  - 常用运算符：`== != < <= > >=`、`&& || !`（或 `and or not`）、`contains`、`startsWith`、`endsWith`、`matches`（正则）、`in`。
  - 读不到秘密：sensitive register 的 `.out`、敏感输出、`pass` 都读不到。读一个没执行过的步骤的 register 会报错（不会当成 `rc == 0`），即使它在 `||` 的另一侧。
  - lint 会编译并检查类型、检查名字是否存在；在依赖图里，`when` 读到的步骤和 register 也必须在 `needs` 里。
  - `--dry-run` 只计算只读 `vars` / `params` 的 `when`，读了 `reg` / `steps` 的显示 ❓。

- **依赖图（needs，v0.3.0 起）**：step 加 `id` 和 `needs: [id...]`，flow 就按依赖图执行。互不依赖的步骤并行（`max_parallel` 默认 4），出现失败立即取消其他步骤、再执行 `on_fail`。
  - 只有步骤之间真的互相独立时才用，例如多个集群 / 主机的只读检查；有先后关系的操作仍写成顺序步骤。
  - 步骤只能读取它（直接或间接）依赖的步骤的 register，lint 会检查；含 handoff / proxy 的 flow 不能用 needs。
  - 执行前会打印依赖图（每步一行：`L<层>  <id>  <- <needs>`）。先用 `autoflow run <flow> --dry-run` 看图和分层，再真实执行。模板见 autoflow 仓库的 `examples/dag.yaml`。

- **步骤间传值（outputs，v0.3.0 起）**：同 GitHub Actions 的 `$GITHUB_OUTPUT`。
  - 带 `id` 的 run / interact 步骤往 `$AUTOFLOW_OUTPUT` 追加 `key=value`（多行用 `key<<EOF` ... `EOF`），并在 `outputs: [key]` 里声明；后面用 `{{.steps.<id>.outputs.<key>}}` 读取。
  - `{{.steps.<id>.outcome}}`（success / failure / cancelled / skipped）和 `.rc` 可用于 `when` 和 `on_fail`；v0.8.0 起 `when` 里写 `steps.<id>.outcome == "failure"`。
  - 只需要一两个值时优先用 outputs，不要用 `register` 再在模板里切字符串。
  - 密码、token 放 `sensitive_outputs`，只能用 `send_reg: <id>.<key>` 发送；`$AUTOFLOW_OUTPUT` 是管道，不落盘。模板见 `examples/outputs.yaml`。

- **失败后分支**：`ignore_error: true` 的 step 失败后流程继续，`register` 仍会记下失败时的 `rc` 和输出（v0.2.0 起）。后面的 step 用 `when: 'reg.<名字>.rc != 0'` 只在失败时执行，用 `when: 'reg.<名字>.rc == 0'` 只在成功时执行。典型用法：先静默刷新 token，失败才走完整登录。

- **on_fail**：flow 失败（包括执行后 check 仍不满足）时按顺序执行的清理步骤。
  - 模板可用 `{{.fail.step}}` 和 `{{.fail.error}}`；v0.8.0 起 `when` 里写 `fail.step` / `fail.error`（例如 `when: 'fail.error contains "timeout"'`）。
  - 每步独立执行，失败只记 🟡；返回的仍是原错误；Ctrl-C 后也会执行。
  - 写修改类 flow 时，优先把回滚写进 `on_fail`。
- **sensitive + send_reg**：用命令临时取到的值（一次性 token 等）不要写进模板。
  - 用 `register` 加 `sensitive: true` 保存，再用 interact 的 `send_reg` 发给提示。
  - lint 会拒绝模板里引用敏感 register 的 `.out`；执行时输出显示「sensitive：输出已隐藏」。
- **handoff**：interact 加 `handoff: true`，自动应答完（命中 `success`，或每条应答都用过）后把终端交还给用户。
  - v0.7.0 起：配了 `success` 的 interact 可以不写 `answers`，用来「启动程序、等某个提示出现、交还终端」，例如 `claude auth login`（模板见 `examples/claude-code.yaml`）。
  - 典型用法：自动过 OTP 后进入远程 shell。
  - 只能由用户在交互式终端里运行。Claude 的 Bash 工具没有终端，会报「handoff 需要在交互式终端里运行」：这时把命令给用户自己执行，不要尝试绕过。
  - 含 handoff 的 flow 不能批量执行。

## ssh ProxyCommand（autoflow proxy）

- 用途：让 ssh / scp / rsync / git / VS Code Remote-SSH 经过需要密码 + OTP 的堡垒机时自动完成登录。`~/.ssh/config` 里写 `ProxyCommand autoflow proxy <flow> -p target=%h:%p`，flow 的最后一步是 `interact: {run: [ssh, <堡垒机>, -W, "{{.params.target}}"], proxy: true, echo: false}`。模板见 autoflow 仓库的 `examples/ssh-proxycommand.yaml`。
- 堡垒机必须支持 `-W`（direct-tcpip 转发）。先让用户手动执行 `ssh <堡垒机> -W <目标>:22` 确认：能看到 `SSH-2.0-...` banner 就说明支持。不支持的堡垒机（只给交互菜单的那种）用不了 proxy，改用 handoff。
- flow 里加 `guards: [{ssh_direct: <堡垒机>}]`：确保密码只发给直连的堡垒机，也能防止 `Host` 通配同时匹配到堡垒机、导致 ssh 递归调用 autoflow。
- 建议在堡垒机的 Host 段加 `ControlMaster auto` / `ControlPath` / `ControlPersist 10m`，后续连接复用登录，不再消耗 OTP。
- 调试：`autoflow proxy <flow> -p target=x:22 --dry-run` 看计划；`ssh -o ProxyCommand='autoflow proxy <flow> -v -p target=%h:%p' <host>` 在 stderr 看实时日志。不加 `-v` 时只有失败才输出。
- 修改 `~/.ssh/config` 属于本地 SSH 配置变更：先把要加的 Host 段完整给用户看，等用户批准后再写入。
- 并发连接会按 flow 逐个登录；跨进程 OTP 账本（状态目录 `~/.local/state/autoflow` 里的 `otp-ledger.json`，目录可用 `--state-dir` 指定）保证不会重复发送同一个验证码，第二个连接可能要等下一个验证码周期（最多约 30 秒）。
- OTP 账号启用了主密钥时，proxy 会在登录前取密钥；ssh 是从终端启动的话会在终端上提示输入。没有终端的场合（VS Code Remote-SSH）需要用户配置 `AUTOFLOW_OTP_KEY_FILE` 或 `otp_key`，见上面「OTP 主密钥」。

## 浏览器登录（browser step）

- 用途：自己或公司运维的 Web 系统（内部 Grafana、JumpServer Web、带 TOTP 的 SSO）。动作有 `goto`、`fill`（`text` / `send` / `send_reg`）、`click`、`press`、`wait_for`、`wait_url`，页面文字命中 `fail` 立即中止。v0.7.0 起还有 `select`（按 `value` 或 `label` 选下拉框选项）、`read`（把元素文字读成一个名字，同一步骤里用 `fill` 的 `from` 填回，声明成 `outputs` / `sensitive_outputs` 后传给后面的步骤；读到的值不进日志）、`frame`（进入 iframe，再写一个就进入它里面的 iframe，`frame: ''` 回到页面）、`window`（`new` 切到刚打开的新窗口，有好几个时取最先打开的那个，`{url: 正则}` 按地址选，`main` 切回），以及写在任意动作旁边的 `if: {read: 名字, match: 正则}`（读到的值匹配时才执行这个动作）。写法见 autoflow 仓库 README 的「Browser logins」一节，里面有一段完整的 Grafana 登录配置。`examples/authentication-test.yaml` 有 11 个对着公开练习站 Authentication Test 可以直接运行的例子（分页登录、慢响应、动态字段名、下拉框、页面上的验证码、安全问题、iframe、新窗口、TOTP 加会话复用），里面的密码和种子是对方公布的测试值，只作演示，真实的秘密仍然用密钥库来源。
- 会话保存在 `~/.local/state/autoflow/browser/<state>.json`（0600，含 cookie，按密码对待）；配 `check.browser` 后只有会话失效才重新登录。同一个 flow 用于多个主机时，`state` 写成模板（如 `web-{{.params.host}}`），每个主机一份会话，否则会互相覆盖。
- 首次使用要 `autoflow browser install`：会下载 Playwright 驱动和 Chromium（约 800 MB，Linux 实测：浏览器 681 MB + 驱动 135 MB，放在用户缓存目录）。这是下载操作，先告诉用户大小和位置，等批准；`autoflow browser status` 只读检查。
- 写选择器前先只读看页面：可以用 Claude 的浏览器工具打开登录页，读出表单字段的 `name` / `id` / `autocomplete`，不要猜。调试时可临时加 `headed: true` 让用户看到窗口。
- Go 正则（RE2）不支持 `(?!...)` 之类的环视，`wait_url` / `expect_url` 用白名单写法，例如 `'^https://grafana\.example\.com/(?:$|d/)'`；`autoflow lint` 会报出不支持的写法。
- 不写 `state` 时每次用全新的浏览器、不保存会话。适合每次都必须看到登录页的场景（如 OAuth 设备授权批准）。
- OAuth：对接自己的 IdP（Keycloak / Dex 等）的设备授权和客户端凭据。示例目录里不再有 OAuth 的示例，v0.6.1 及更早的标签下有 `examples/oauth.yaml`（Keycloak 版），可以从那里取。按它的约定，token 存在 `~/.cache/autoflow/oauth/<名字>.json`（0600，含 access / refresh token，按密码对待，不要 cat 到对话里），check 输出 `expires_in`，`autoflow check` 会显示到期时间。换 IdP 时按页面实际字段改选择器。
- 不用于 Google、GitHub 等公共登录：它们会拦截自动化浏览器，也不要尝试伪装或绕过人机验证。这些场景用 token（`examples/github.yaml`、`examples/google-cloud.yaml`）。

## 存储文件（v0.7.0 起）

没有钥匙串、也没有 Secret Service 的机器（容器、无桌面的服务器）上，用 `AUTOFLOW_STORE_FILE=<文件>` 让 OTP 账号和密码存进一个文件，代替系统密钥库。

- 文件里只放密文：没有主密钥时拒绝写入（退出码 2，报 `a store file only holds encrypted entries`）；第一次带主密钥写入会记录这把密钥，之后每条命令都要它。v0.7.1 起，在终端里对一个还没有密钥的新文件执行写入命令（`otp add` / `otp import`、`pass add` / `pass gen` / `pass import`）而没给主密钥时，会提示输入两次（`OTP master key for the new store file`）；Claude 的 Bash 没有终端，仍然是退出码 2 的那条报错（实测），这时把命令给用户自己运行。主密钥的来源和规则同「OTP 主密钥」，Claude 同样不读、不设、不让用户贴进对话。
- 只影响 `otp`、`pass` 两种来源和 `autoflow otp` / `autoflow pass` 命令；`keychain` 来源仍然读系统密钥库。不能和 `--keychain` 同时用。配置里给 `otp` / `pass` 条目写的 `keychain:` 也不会被用到，v0.7.1 起会提示 `the keychain <名字> named in the config is not used: AUTOFLOW_STORE_FILE is set`。
- `autoflow otp key status` 会显示当前用的是哪个文件，排查「账号怎么不见了」时先看这一行：变量没带上就会回到系统密钥库。
- 从钥匙串搬到文件：在有钥匙串的机器上 `autoflow pass export --out backup.json`（密文），再带同一把主密钥在目标机器上 `autoflow pass import backup.json`。导入会写入存储，先 `--dry-run` 给用户看。
- 文件权限是 0600，里面的名字、签发方、用户名、URL 是明文：按敏感文件对待，不要 cat 到对话里，也不要提交进 Git。

## KeePass 来源（v0.11.0 起）

- v0.11.0 起 gopass 来源、顶层 `gopass_key` 和 `autoflow gopass` 都已移除（配置里再出现 `gopass:` 会 lint 报错），改用 KeePass 数据库（KDBX 文件），autoflow 在进程内读写，KeePassXC 和手机上的 KeePass 应用能打开同一个文件。
- 配置：顶层 `keepass: {file: ..., key: <secret>, key_file: ...}`，三项都可选。`file` 不写时用 `$AUTOFLOW_KEEPASS_FILE`，再不行用 `~/.local/share/autoflow/secrets.kdbx`；`key` 指向保存口令的 keychain / command / env 来源；`key_file` 是可选的 KeePass 密钥文件。
- 来源：`{keepass: {entry: work/vpn}}` 取条目的 Password，`field: UserName` 取别的字段（用 KeePass 的字段名，也可以是自定义字段），`otp: true` 用条目 `otp` 字段（KeePassXC 存种子的位置，或指定的 `field`）里的 `otpauth://` 链接或 base32 种子算 TOTP 验证码。条目用根分组下的路径指定，分组和标题之间用 `/`。`otp_key` 也可以指向 KeePass 条目。
- 命令：
  - `autoflow keepass init`：新建 KDBX 4 数据库（Argon2d、64 MiB，按本机约半秒调整；ChaCha20），口令取自 `keepass.key`，没有就在终端输入两次。已有文件时什么都不改。
  - `autoflow keepass set <条目> [--field UserName|URL|Notes|otp|...] [--force]`：值从终端（隐藏输入、输两次）或管道读，不走命令行参数；改已有条目要 `--force`，旧状态进条目历史，其他字段保留。
  - `autoflow keepass import --all [--prefix autoflow/]` 把 autoflow pass / otp 的条目复制过去（Password、UserName、URL，OTP 写进 `otp` 字段）；`--secret <secret>=<条目>[#<字段>]` 复制配置里 keychain / command / env 来源的值。已有条目默认跳过，要么全部写入要么都不写；先 `--dry-run` 给用户看（dry-run 也要解锁数据库）。
  - `autoflow keepass export [名字...] | --all [--prefix af/] [--out <文件>] [--plain]`（v0.12.0 起）：把条目写成 `autoflow pass export` 的 JSON 格式，`autoflow pass import` 能直接读（`import --prefix` 的反向）。Password / UserName / URL 成为密码条目，`otp` 字段成为同名 OTP 账号；备注、其他字段、附件和历史不导出（只在 stderr 列字段名）。秘密默认用 OTP 主密钥加密，只有同一把密钥能导入；`--plain` 是明文，按密码本身对待。条目名必须是 autoflow 能用的名字（字母开头，不含 `/`），否则什么都不写，用 `--prefix` 或逐个指定。导出会读出秘密，先说明再让用户执行。
  - `autoflow keepass ls` 列条目路径；KeePass 连条目名也加密，所以也要口令。
  - 🔒 init、set、import 都要输入口令或秘密，Claude 的 Bash 没有终端：没配置 `keepass.key` 时把命令给用户在自己的终端运行。`import` 会读出主密钥保护的明文（只在内存里），也要先说明再让用户执行。
- 解锁：flow 开始前用 `keepass.key` 读口令，没配置就在终端询问；数据库立即解密，口令或密钥文件不对时以退出码 2 结束（`wrong passphrase or key file`），什么都不发送。既没 `keepass.key` 也没终端时直接报错（`needs its passphrase`），没有 agent，也不会弹窗。每次运行解密一次（`autoflow proxy` 每条连接一次，约半秒），只保留配置里用到的条目。
- 兼容性：能打开 Argon2d 或 AES-KDF 的 KDBX 3.1 / 4 数据库；Argon2id 的打不开（报 `uses the Argon2id key derivation`），要在 KeePassXC 的数据库安全设置里改成 Argon2d。只写 KDBX 4；KDBX 3.1 的库只读。
- 写入时在数据库旁边加锁，原子替换；期间文件被别的程序改过（KeePassXC 保存了它）就什么都不写（`changed by another program`），让用户先在 KeePassXC 里关掉数据库再重试。只是开着不会被拒绝：autoflow 写完后 KeePassXC 再保存旧状态会盖掉改动，所以写入前都让用户先关掉。
- 验证用 `autoflow secrets check <名字>`（只显示长度）；`--dry-run` 不读库。容器里把数据库放在卷上：`-e AUTOFLOW_KEEPASS_FILE=/store/secrets.kdbx -v autoflow-store:/store`，口令用 `keepass.key`（如 env 来源）。
- 从 gopass 迁移：v0.11.0 已经读不了 gopass，要先在还能读 gopass 的版本上把值复制过去（有 `gopass` 命令的话用 `command` 来源 `gopass show -o <条目>`、`gopass show <条目> otpauth` 加 `keepass import --secret`）。本机已在 2026-12-15 迁移完成。
- 写法见 autoflow 仓库 README 的「KeePass」一节和 `examples/keepass.yaml`。

## Alfred workflow（macOS，v0.12.0 起；v0.13.0 起随 Release 发布）

- 仓库的 `contrib/alfred` 是一个 Alfred workflow（需要 Powerpack）。v0.13.0 起每个 Release 都带 `autoflow.alfredworkflow`（`https://github.com/fqix/autoflow/releases/latest/download/autoflow.alfredworkflow`，校验和在 `checksums.txt`）；也可以在 macOS 上的仓库克隆里 `contrib/alfred/build.sh [版本]` 生成 `dist/autoflow.alfredworkflow`。`open` 它，用户在 Alfred 的导入窗口里点 Import。同一个 bundle id 重新导入就是更新。
- 关键字：`af <flow>` 执行 flow（带 check 的：⌘ 只跑 check，⌥ 加 `--force`）；`otp <名字>` 复制验证码（剩余不足 5 秒时等下一个），⌃ 删除，`otp add <名字>` 从屏幕 / 剪贴板二维码或对话框里的 seed 添加；`pw <名字>` 复制 `autoflow pass` 的密码，⌃ 删除；v0.13.0 起 ⇧ 复制用户名，⌘ 打开 URL（只认 http(s)），⌥ 换成新生成的密码（先确认，保留用户名和 URL）。`pw add <名字> [user] [URL]` 输入或生成，v0.13.0 起也能取剪贴板上的密码（一行，存好后清空剪贴板）。KeePass 里的密码不在 `pw` 里列出。
- 复制的验证码和密码标记为 concealed / transient（剪贴板历史跳过），30 秒后清空；对话框输入的秘密经 stdin 交给 autoflow。结果由脚本用 osascript 发通知，macOS 里显示为「脚本编辑器」：Alfred 自己的 Post Notification 在本机（macOS 27）执行了却到不了通知中心。flow 输出在 `~/Library/Logs/autoflow-alfred.log`。
- Alfred 里没有终端也不读 shell 配置：`autoflow` 在 `~/.local/bin`、`~/go/bin`、Homebrew 目录里找；`AUTOFLOW_*` 变量要设成 workflow 的环境变量；主密钥和 KeePass 口令必须来自 `otp_key` / `keepass.key`；带 `handoff` 或参数没有默认值的 flow 只能在终端跑。
- 编辑器里的结构（v0.13.0 起）：每个动作是一个 Arg and Vars 对象（设 `af_action`），修饰键标在通往它的连线上；`otp add` / `pw add` 是单独的关键字，后接按 `af_method` 分支的 Conditional；每组只有一个 Run Script：`./af.sh "$af_action" "$1"`。要改某个键，改连线上的修饰键。
- 用户说 Alfred 里某个操作没反应时：先看 Alfred workflow 调试器（虫子图标）里 Run Script 的输出，再看上面的日志；通知不出现先查系统设置里「脚本编辑器」的通知开关。

## 容器镜像（v0.5.2 起）

- 官方镜像是 `ghcr.io/fqix/autoflow`，有 amd64 和 arm64。标签：每次发版的 `:vX.Y.Z` 和 `:latest`，以及跟随 main 分支的 `:main`。要可复现就写具体版本，不要用 `:latest` 或 `:main`。
- 镜像内容：`debian:trixie-slim` 上的 autoflow 二进制，带 shell、`ssh`、CA 证书和密钥库（v0.5.3 起）；入口是 `autoflow`（v0.5.3 起是先处理密钥库再启动 autoflow 的入口脚本，用法不变），以非 root 用户（uid 10001）运行，配置从 `/config` 读取（`AUTOFLOW_CONFIG=/config`）。
  ```bash
  docker run --rm -v "$PWD/flows":/config:ro -e VPN_SEED ghcr.io/fqix/autoflow:v0.13.0 run <flow>
  ```
- 容器里和本机不一样的地方，写 flow 时要按这个来：
  - 密钥库（gnome-keyring）v0.5.3 起才有；`:v0.5.2` 里没有系统密钥库，`keychain`、`otp` 两种来源和 `autoflow otp` 都用不了。
    - 给了密钥库密码才启动：`-e AUTOFLOW_KEYRING_PASSWORD`（不带值，传宿主机上已有的变量），或 `AUTOFLOW_KEYRING_PASSWORD_FILE` 指向挂进去的文件。启动后 `keychain`、`otp`、`pass` 来源、`autoflow otp` / `autoflow pass` 和 OTP 主密钥的用法与 Linux 桌面一致。
    - 密钥库在 `/home/autoflow/.local/share/keyrings`：挂一个卷才能保留，例如 `-v autoflow-keyring:/home/autoflow/.local/share/keyrings`；不挂卷时容器退出就没了。
    - 这个密码是卷里内容的唯一保护，按秘密对待：不写进命令行、compose 文件或镜像，Claude 也不要替用户设定或读取它。
    - 密码不对时入口脚本以退出码 2 退出，报 `the keyring did not unlock`。
    - 不给密码就没有密钥库：秘密用 `env` 或 `command` 来源，TOTP 验证码用 `totp` 来源、种子来自前两者之一。
    - 另一条路是存储文件（v0.7.0 起，镜像里的 `/store` 目录也是这个版本才有）：`-e AUTOFLOW_STORE_FILE=/store/autoflow.json -v autoflow-store:/store`，再用不带值的 `-e AUTOFLOW_OTP_KEY` 传主密钥。OTP 账号和密码存在这个文件里，不需要密钥库；见下面「存储文件」。
  - 没带 Chromium 和二维码识别工具（`zbarimg`）：browser step 和 `--qr` 用不了；容器里添加 OTP 账号用 `docker run -it ... otp add <名字>`，由用户在自己的终端里输入种子。
  - 含 `handoff` 的 flow 要 `docker run -it`，由用户在自己的终端里运行。
  - 挂载进去的配置和其他文件要让 uid 10001 读得到，否则报 `permission denied`。
  - 长时间运行的容器加 `--init`：autoflow 作为 1 号进程不回收孤儿进程。
- 秘密的值不要写在命令行里（`-e VAR=值` 会进 shell 历史）：用不带值的 `-e VAR` 传递宿主机上已有的变量，或者用编排系统的 secret 注入（Kubernetes secret、CI 的 secret 变量）。
- 自己构建用仓库根目录的 `Dockerfile`：`docker build -t autoflow --build-arg VERSION=$(git describe --tags --always) .`。构建环境访问不了 `proxy.golang.org` 时加 `--build-arg GOPROXY=direct` 或一个镜像代理地址；Google Cloud Shell 上的 `docker build` 就属于这种情况（实测）。
- 按用户的全局规则，在本机用 podman 构建和试运行（`podman build`、`podman run`，`-t`、`--build-arg`、`-e`、`-v` 写法与 docker 相同，见 `container-image` skill）。不要手动往任何仓库推镜像。镜像的发布由 autoflow 仓库的 `Image` 工作流完成：推送到 main 发布 `:main`，推送 `v*` tag 发布带版本号的标签和 `:latest`。

## 新增或修改 flow

1. 先说明方案：
   - 要自动化的命令、会出现哪些提示、用哪个秘密来源。
   - 如果是修改类操作，说明作用对象。
2. 写到 `~/.config/autoflow/<序号>-<主题>.yaml`，建议一个主题一个文件。改已有文件前，先把它备份到 scratchpad。
3. 按下面的安全默认值写：
   - 命令优先用**数组形式**（`run: [prog, arg]`），不经过 shell，不用处理转义。必须用字符串形式时，拼接参数要用 `{{quote .params.x}}`。v0.8.0 起 lint 会按 bash 语法检查字符串形式的命令（包括 `check.run`、`on_fail` 和 `command` 来源），执行时仍用 `/bin/sh -c`，所以不要写只有 bash 才支持的语法（如 `[[ ]]`）。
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
5. 新增的 secret 需要写入值时：OTP 账号让用户自己在终端运行 `autoflow otp add <名字>`（见上面「OTP 账号」）；密码在 v0.6.0 起优先用 `autoflow pass add <名字> --user <用户名>`（见「密码」），同样由用户自己运行；放在系统密钥库里的其他秘密让用户自己执行写入命令（macOS：`security add-generic-password -s <service> -a <account> -w`，不带值会提示输入；Linux：`secret-tool store --label <名称> service <service> account <account>`，会提示输入），不要在对话里传递秘密。

## 退出码

| 码 | 含义 | 处理 |
|---|---|---|
| 0 | 成功，或 check 已满足 | — |
| 1 | step 失败、check 执行后仍不满足、命令非 0 退出 | 看 `❌` 行和上面的输出 |
| 2 | 配置或用法错误（lint 不过、参数不在 allow 里、flow 不存在、未知命令或选项、OTP 主密钥拿不到或不匹配、模板引用的密码条目不存在） | 修配置或参数；**不要**通过放宽 allow 或删除 guard 绕过；主密钥相关的见「OTP 主密钥」 |
| 3 | 同一提示超过 `max` 次 | 多半是密码或 OTP 错了，被要求重输。**不要重试**，先查秘密来源和时间同步，再告诉用户 |
| 4 | 命中 `fail` 规则 | 同上，不要重试 |
| 124 | 超时 | 网络或提示正则没匹配上（可以用 `--dry-run` 看实际要匹配的正则，对照 echo 出来的真实提示） |

## 排障

| 现象 | 处理 |
|---|---|
| 一直卡到超时，echo 里能看到提示 | 正则没匹配上：提示里的括号、问号要转义；行尾有空格时用 `\s*$` |
| 提示出现了，但没有应答 | 同上；或者提示前有终端控制序列。autoflow 匹配的是原始输出，控制序列只在转发时去掉，正则不要依赖行首 `^` |
| `secrets check` 报 cotp 输出不是纯数字 | issuer / label 匹配到了多个账号，或者一个都没匹配到；cotp 的 `extract` 是整串通配匹配 |
| guard `ssh_direct` 拒绝 | 目标配置了 ProxyJump / ProxyCommand。确认要连的确实是目标主机后再改 ssh 配置；不要删掉 guard |
| 输出里出现 `******` | 正常现象：已发送的秘密（包括终端回显）都会被屏蔽。v0.7.0 的浏览器步骤如果 `read` 到的值短于 4 个字节，报错文本里相同的字符也会被打成 `******`（例如超时毫秒数里的数字）；v0.7.1 起只在这个值单独出现时才屏蔽 |
| lint 报 `when: expected bool, but got string` 之类（v0.8.0 起） | 表达式结果不是布尔值，例如 `when: 'params.host'`。改成显式比较 `params.host != ""` |
| 某一步报 `when: register "x" has not been set`（v0.8.0 起） | `when` 读了一个没执行过（被跳过）的步骤的 register。改成先判断那一步的 `steps.<id>.outcome`，或让登记 register 的步骤总会执行 |
| lint 报 `shell syntax error at line N, column M: ...`（v0.8.0 起） | 字符串形式的命令有 shell 语法错误（行列号从命令第一行算起）。修正语法，或改成数组形式；靠模板拼出引号、`fi` 等语法的命令也会报错，要改成数组形式 |
| 报 `the KeePass database ... needs its passphrase`（v0.11.0 起） | 没配置 `keepass.key` 又没有终端（Claude 的 Bash、IDE 里的 ProxyCommand、CI）：配置 `keepass.key`，或让用户在自己的终端运行 |
| 报 `wrong passphrase or key file`（v0.11.0 起，退出码 2） | KeePass 口令或密钥文件不对，flow 还没开始。让用户核对 `keepass.key` 指向的条目；不要重试 |
| 报 `uses the Argon2id key derivation`（v0.11.0 起） | 数据库用了 Argon2id，autoflow 打不开。让用户在 KeePassXC 的数据库安全设置里改成 Argon2d |
| `keepass set` / `import` 报 `changed by another program`（v0.11.0 起） | KeePassXC 开着数据库并保存过。什么都没写，让用户在 KeePassXC 里关掉数据库再重试 |
| lint 报 `field gopass not found in type config.Secret`（v0.11.0 起） | gopass 来源已移除，见「KeePass 来源」里的迁移说明 |
| lint 报 `needs cycle: edge between 'x' and 'y' would create a loop`（v0.8.0 起；之前是 `needs cycle: x -> y -> x`） | `needs` 成环，报的是闭合环的那条依赖。`ensure dependency cycle: ...` 同理，是 flow 之间通过 `ensure` 成环 |
| `declared outputs not written to $AUTOFLOW_OUTPUT: x` | 命令没写出声明的键：检查是不是写到了 stdout（要 `>> "$AUTOFLOW_OUTPUT"`），或命令提前退出。只在部分情况下才有的值不要声明，或者总是写一个空值 `x=` |
| lint 报 `uses step "x", which has not run yet` / `which it does not need` | 引用了后面才执行的步骤，或依赖图里没 `needs` 它。调整顺序或补上 `needs`，不要删掉引用绕过 |
| `the OTP accounts and passwords are protected by a master key`（v0.5.x 是 `the OTP accounts are protected ...`） | 账号和密码已用主密钥加密，而当前环境拿不到密钥（Claude 的 Bash 没有终端可以提示）。让用户在自己的终端运行同一条命令；不要绕过，见「OTP 主密钥」。如果这条报错出现在 flow 的某一步里（v0.5.0，退出码 1），说明登录已经开始过：**不要重试**，并告诉用户这算一次失败的登录尝试 |
| `the OTP master key does not match the stored accounts` | 给的密钥不是这批账号的那一把（消息里会说它来自环境变量、`otp_key` 还是终端）。让用户核对密码管理器里的密钥；`autoflow otp key status` 可以看两边的密钥标识 |
| `no master key was entered within 1m0s` / `did not provide the master key within 1m0s` | 终端提示或 `otp_key` 的密钥源 1 分钟内没有结果。让用户重新运行并及时输入 / 确认 |
| `unknown shorthand flag: 'd' in -dry-run` 之类 | v0.6.0 起长选项要写两个横线：`--dry-run` |
| `unknown flag: --xxx (see autoflow <命令> --help)` | v0.6.0 起选项按命令归属：这个命令不接受该选项，或选项写在了子命令前面。看 `autoflow <命令> --help` |
| `unknown command "x" for "autoflow otp"` | 子命令拼错了；`autoflow otp --help` / `autoflow pass --help` 列出全部子命令 |
| `passwords are only stored encrypted with a master key` | 密钥库还没启用主密钥，不能保存密码。让用户执行 `otp key new` 和 `otp key migrate`，见「密码」 |
| `template reads .pass.x, but no such password entry is stored` | 模板引用的条目不存在或名字写错：`autoflow pass list` 核对；缺的话让用户自己 `pass add` |
| `template reads .pass.x.url, but the entry has no url`（v0.6.1 起，退出码 2） | 条目存在，但模板读的字段没填；flow 的 step 都还没执行。让用户按报错里给的 `autoflow pass edit <名字> --url <value>` 补上，或改模板 |
| 某一步报 `map has no entry for key "url"`（或 `"user"`，v0.6.0） | 同上，但 v0.6.0 没有预检：这一步之前的步骤已经执行过，重跑前先确认；建议升级到 v0.6.1 |
| lint 报 `a password entry has the fields user and url, not "x"`（v0.6.1 起） | 模板读了不存在的字段。密码不是字段，只能用 `send`；其余只有 `user` 和 `url` |
| `the export cannot be used: it is encrypted with master key ...` | 导出文件是用另一把主密钥加密的，或当前没有密钥。让用户用导出时的那把密钥导入，或改用明文导出再导入 |
| 容器里报 `permission denied`，读不了 `/config` | 镜像以 uid 10001 运行，挂载的配置只有属主可读。放宽文件权限，不要改成以 root 运行来绕过 |
| 容器里 `keychain` / `otp` 来源报 `Cannot autolaunch D-Bus without X11 $DISPLAY`，或找不到 `secret-tool` | 密钥库没启动：容器没拿到密钥库密码（`AUTOFLOW_KEYRING_PASSWORD` / `_FILE`），或镜像是没有密钥库的 `:v0.5.2`。让用户提供密码，或改用 `env` / `command` / `totp` 来源，见「容器镜像」 |
| 容器启动即退出码 2，报 `autoflow-entrypoint: the keyring did not unlock` | 密钥库密码和卷里已有的密钥库对不上。让用户核对密码；不要删卷重建来绕过，那会丢掉里面的全部秘密 |
| lint 报 `cannot read an id with '-'` | 模板里写不了 `.steps.cluster-a`；要在模板里读输出的步骤，id 不要带 `-`（`send_reg: cluster-a.key` 不受影响） |
