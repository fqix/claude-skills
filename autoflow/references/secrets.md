# OTP 账号、主密钥、密码、存储文件

目录：OTP 账号 / OTP 主密钥 / 密码 / 存储文件 / 报错对照。KeePass 见 [keepass.md](keepass.md)。

## OTP 账号（autoflow otp）

- autoflow 可以自己管理 TOTP 账号：存在系统密钥库 service `autoflow-otp` 里（macOS 钥匙串 / Linux Secret Service），在 flow 里用 `secrets: {x: {otp: {name: <名字>}}}` 引用。
- 只读操作可以直接做：`autoflow otp list`（只显示参数）、`autoflow otp key status`（是否启用了主密钥，见下文）。
- `autoflow otp code <名字>` 和 `autoflow otp list --codes` 会把验证码打到 stdout，也就进了对话：只在用户要求时使用，不要主动取。
- 下面这些会改动密钥库，要先给用户看完整命令、等用户批准：
  - `otp add`
  - `otp rm --yes`
  - `otp import --qr <图片>`、`otp import-cotp`：先跑 `--dry-run` 给用户看会导入哪些账号、叫什么名字
- `--qr` 的来源：图片文件、`clipboard`（剪贴板里的图片）或 `screen`（框选屏幕区域）。
- 批量导入（`otp import --qr`）：把图片里的账号全部导入，支持 Google Authenticator 的导出二维码（转移账号 → 导出账号，`otpauth-migration://`）和普通 `otpauth://` 二维码。
  - 账号按签发方命名（`github`）；同批签发方重复或名字被占用时用「签发方-账号」。已存在的同一账号沿用原名并提示已存在，加 `--force` 才覆盖，重复导入是安全的。
  - 账号多时 Google Authenticator 会拆成多个二维码，输出里会提示 `export code 1 of 3`，逐个导入。HOTP 和 MD5 会跳过并提示。
  - `otp add <名字> --qr` 也接受只含一个账号的导出码。
- 密钥不要出现在对话或命令行参数里。`otp add` 只从这几个地方读取：隐藏输入的终端、管道、`--qr` 图片。
- 终端里的隐藏输入（`otp add`、`pass add`、`keepass set` 和口令、主密钥）每个字符显示一个 `*`，退格删一个、⌃U 清空、⌃C 中断。
  - macOS 用自带的 CoreImage 识别，不用装工具；Linux 自带识别（v0.14.0 起），只支持 PNG、JPEG 和 GIF，其他格式先转换；剪贴板要 `wl-paste` 或 `xclip`，截屏还要 `grim`+`slurp` / `gnome-screenshot` 等。缺什么报错里会写明。
  - `clipboard` 和 `screen` 需要用户在自己的桌面上操作。Claude 只能导入用户明确给出路径的图片文件。
  - 用户把 otpauth 链接贴到对话里时：提醒这算一次暴露，建议用户自己在终端运行 `autoflow otp add <名字>` 再粘贴。
- `otp add` 之后会显示当前验证码，让用户和手机上的核对一致。

## OTP 主密钥

默认每个账号以明文 `otpauth://` 链接存在密钥库里，任何以用户身份运行的进程都能静默读出来。启用主密钥后密钥库里只有密文，所有 `otp` 命令和用到 OTP 账号的 flow 都要拿到主密钥。`autoflow pass` 保存的密码也由这把主密钥加密（见「密码」），所以 `pass` 命令和用到 `pass` 来源的 flow 同样需要它。

- **先看状态**：`autoflow otp key status`（只读，不需要密钥）。
  - `not protected by a master key`：没启用，下面的内容都不适用。
  - `protected by master key <标识>`：已启用。再看第二行：`... provides that key` 表示当前环境拿得到密钥；`no master key at hand` 表示拿不到。
- **autoflow 取密钥的顺序**：`AUTOFLOW_OTP_KEY`，其次 `AUTOFLOW_OTP_KEY_FILE`（文件权限须 0600）→ 配置里 `otp_key` 指向的 secret（写了才读）→ 在终端上提示输入（不回显，1 分钟没输入就报错）。提示出现在 flow 开始之前。
- **Claude 的 Bash 工具没有终端**，所以 `otp key status` 显示 `no master key at hand` 时，不要运行用到 OTP 账号的 flow，也不要运行 `autoflow otp code` 等命令。
  - 这种情况下 autoflow 会在 flow 开始前以退出码 2 退出，报 `protected by a master key`，不发送任何东西。
- 拿不到密钥时：
  - 把命令给用户，让用户在自己的终端里运行（会提示输入密钥）。
  - **不要绕过**：不要自己去读钥匙串里的主密钥再塞进环境变量，不要让用户把密钥贴进对话，不要改用别的方式取种子。
  - 是否在配置里加 `otp_key`、或设置 `AUTOFLOW_OTP_KEY_FILE`，由用户决定：这两种做法都会让本机上的进程不经确认就能拿到验证码，属于降低保护的持久化配置，要先说明影响、等用户批准。
- **主密钥本身不经过对话**：
  - `autoflow otp key new` 会把新密钥打到 stdout。Claude 不要运行它，让用户自己在终端运行并存进密码管理器。
  - `otp key migrate`（启用保护并加密全部账号，可先 `--dry-run`）和 `otp key rotate`（换密钥）会改写密钥库、且要输入密钥：给用户完整命令，由用户在终端执行。迁移后没有恢复成明文的命令，密钥丢了所有账号都要重新绑定、所有保存的密码也读不出来，执行前要提醒。这两个命令和 `otp key status` 都覆盖密码条目。
  - 用户要把密钥放进系统密钥库时，给出命令让用户自己执行，不带值、由工具提示输入：macOS `security add-generic-password -s autoflow -a AUTOFLOW_OTP_KEY -w`（加 `-T ""` 后每次读取都要用户确认），Linux `secret-tool store --label 'autoflow OTP master key' service autoflow account AUTOFLOW_OTP_KEY`。再在配置里写 `secrets: {otp-master: {keychain: {service: autoflow, account: AUTOFLOW_OTP_KEY}}}` 和 `otp_key: otp-master`；也可以用 `command: "pass show ..."` 接密码管理器。
- 有了主密钥后，flow 里的写法不变（仍是 `secrets: {x: {otp: {name: <名字>}}}`）。

## 密码（autoflow pass）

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
  - 条目存在但没填模板要读的字段（例如没有网址却读 `.url`）：同样在第一个 step 之前以退出码 2 结束，报 `the entry has no url (set it with autoflow pass edit <名字> --url <value>)`。这个预检按 flow 进行：前面已经通过 `ensure` 执行过的 flow 不受影响。
  - 字段只有 `user` 和 `url`。写别的字段（包括 `.password`）lint 直接报 `a password entry has the fields user and url`。
  - 允许为空的字段用 `{{index .pass.<名字> "url"}}` 读取（名字里有 `.` 或 `-` 时写 `{{index (index .pass "my-login") "url"}}`）：没填时得到空字符串，不触发预检。只在确实可以为空时用，不要用它绕过预检。
- 模板见 autoflow 仓库的 `examples/skopeo.yaml`（两个私有镜像仓库的登录和镜像同步）。

## 存储文件（AUTOFLOW_STORE_FILE）

没有钥匙串、也没有 Secret Service 的机器（容器、无桌面的服务器）上，用 `AUTOFLOW_STORE_FILE=<文件>` 让 OTP 账号和密码存进一个文件，代替系统密钥库。

- 文件里只放密文：没有主密钥时拒绝写入（退出码 2，报 `a store file only holds encrypted entries`）；第一次带主密钥写入会记录这把密钥，之后每条命令都要它。在终端里对一个还没有密钥的新文件执行写入命令（`otp add` / `otp import`、`pass add` / `pass gen` / `pass import`）而没给主密钥时，会提示输入两次（`OTP master key for the new store file`）；Claude 的 Bash 没有终端，仍然是退出码 2 的那条报错（实测），这时把命令给用户自己运行。主密钥的来源和规则同「OTP 主密钥」，Claude 同样不读、不设、不让用户贴进对话。
- 只影响 `otp`、`pass` 两种来源和 `autoflow otp` / `autoflow pass` 命令；`keychain` 来源仍然读系统密钥库。不能和 `--keychain` 同时用。配置里给 `otp` / `pass` 条目写的 `keychain:` 也不会被用到，会提示 `the keychain <名字> named in the config is not used: AUTOFLOW_STORE_FILE is set`。
- `autoflow otp key status` 会显示当前用的是哪个文件，排查「账号怎么不见了」时先看这一行：变量没带上就会回到系统密钥库。
- 从钥匙串搬到文件：在有钥匙串的机器上 `autoflow pass export --out backup.json`（密文），再带同一把主密钥在目标机器上 `autoflow pass import backup.json`。导入会写入存储，先 `--dry-run` 给用户看。
- 文件权限是 0600，里面的名字、签发方、用户名、URL 是明文：按敏感文件对待，不要 cat 到对话里，也不要提交进 Git。

## 报错对照

| 现象 | 处理 |
|---|---|
| `the OTP accounts and passwords are protected by a master key` | 账号和密码已用主密钥加密，而当前环境拿不到密钥（Claude 的 Bash 没有终端可以提示）。让用户在自己的终端运行同一条命令；不要绕过，见「OTP 主密钥」。 |
| `the OTP master key does not match the stored accounts` | 给的密钥不是这批账号的那一把（消息里会说它来自环境变量、`otp_key` 还是终端）。让用户核对密码管理器里的密钥；`autoflow otp key status` 可以看两边的密钥标识 |
| `no master key was entered within 1m0s` / `did not provide the master key within 1m0s` | 终端提示或 `otp_key` 的密钥源 1 分钟内没有结果。让用户重新运行并及时输入 / 确认 |
| `passwords are only stored encrypted with a master key` | 密钥库还没启用主密钥，不能保存密码。让用户执行 `otp key new` 和 `otp key migrate`，见「密码」 |
| `template reads .pass.x, but no such password entry is stored` | 模板引用的条目不存在或名字写错：`autoflow pass list` 核对；缺的话让用户自己 `pass add` |
| `template reads .pass.x.url, but the entry has no url`（退出码 2） | 条目存在，但模板读的字段没填；flow 的 step 都还没执行。让用户按报错里给的 `autoflow pass edit <名字> --url <value>` 补上，或改模板 |
| lint 报 `a password entry has the fields user and url, not "x"` | 模板读了不存在的字段。密码不是字段，只能用 `send`；其余只有 `user` 和 `url` |
| `the export cannot be used: it is encrypted with master key ...` | 导出文件是用另一把主密钥加密的，或当前没有密钥。让用户用导出时的那把密钥导入，或改用明文导出再导入 |
| `secrets check` 报 cotp 输出不是纯数字 | issuer / label 匹配到了多个账号，或者一个都没匹配到；cotp 的 `extract` 是整串通配匹配 |
