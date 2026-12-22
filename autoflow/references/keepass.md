# KeePass 来源与登录 skill 的秘密

目录：KeePass 来源 / 更换登录的密码和 OTP 种子 / 报错对照。

## KeePass 来源

KDBX 文件由 autoflow 在进程内读写，KeePassXC 和手机上的 KeePass 应用能打开同一个文件。

- 配置：顶层 `keepass: {file: ..., key: <secret>, key_file: ...}`，三项都可选。`file` 不写时用 `$AUTOFLOW_KEEPASS_FILE`，再不行用 `~/.local/share/autoflow/secrets.kdbx`；`key` 指向保存口令的 keychain / command / env 来源；`key_file` 是可选的 KeePass 密钥文件。
- 来源：`{keepass: {entry: work/vpn}}` 取条目的 Password，`field: UserName` 取别的字段（用 KeePass 的字段名，也可以是自定义字段），`otp: true` 用条目 `otp` 字段（KeePassXC 存种子的位置，或指定的 `field`）里的 `otpauth://` 链接或 base32 种子算 TOTP 验证码。条目用根分组下的路径指定，分组和标题之间用 `/`。`otp_key` 也可以指向 KeePass 条目。
- 命令：
  - `autoflow keepass init`：新建 KDBX 4 数据库（Argon2d、64 MiB，按本机约半秒调整；ChaCha20），口令取自 `keepass.key`，没有就在终端输入两次。已有文件时什么都不改。
  - `autoflow keepass set <条目> [--field UserName|URL|Notes|otp|...] [--force]`：值从终端（隐藏输入、输两次）或管道读，不走命令行参数；改已有条目要 `--force`，旧状态进条目历史，其他字段保留。
  - `autoflow keepass import --all [--prefix autoflow/]` 把 autoflow pass / otp 的条目复制过去（Password、UserName、URL，OTP 写进 `otp` 字段）；`--secret <secret>=<条目>[#<字段>]` 复制配置里 keychain / command / env 来源的值。已有条目默认跳过，要么全部写入要么都不写；先 `--dry-run` 给用户看（dry-run 也要解锁数据库）。
  - `autoflow keepass export [名字...] | --all [--prefix af/] [--out <文件>] [--plain]`：把条目写成 `autoflow pass export` 的 JSON 格式，`autoflow pass import` 能直接读（`import --prefix` 的反向）。Password / UserName / URL 成为密码条目，`otp` 字段成为同名 OTP 账号；备注、其他字段、附件和历史不导出（只在 stderr 列字段名）。秘密默认用 OTP 主密钥加密，只有同一把密钥能导入；`--plain` 是明文，按密码本身对待。条目名必须是 autoflow 能用的名字（字母开头，不含 `/`），否则什么都不写，用 `--prefix` 或逐个指定。导出会读出秘密，先说明再让用户执行。
  - `autoflow keepass ls` 列条目路径；KeePass 连条目名也加密，所以也要口令。
  - 🔒 init、set、import 都要输入口令或秘密，Claude 的 Bash 没有终端：没配置 `keepass.key` 时把命令给用户在自己的终端运行。`import` 会读出主密钥保护的明文（只在内存里），也要先说明再让用户执行。
- 解锁：flow 开始前用 `keepass.key` 读口令，没配置就在终端询问；数据库立即解密，口令或密钥文件不对时以退出码 2 结束（`wrong passphrase or key file`），什么都不发送。既没 `keepass.key` 也没终端时直接报错（`needs its passphrase`），没有 agent，也不会弹窗。每次运行解密一次（`autoflow proxy` 每条连接一次，约半秒），只保留配置里用到的条目。
- 兼容性：能打开 Argon2d 或 AES-KDF 的 KDBX 3.1 / 4 数据库；Argon2id 的打不开（报 `uses the Argon2id key derivation`），要在 KeePassXC 的数据库安全设置里改成 Argon2d。只写 KDBX 4；KDBX 3.1 的库只读。
- 写入时在数据库旁边加锁，原子替换；期间文件被别的程序改过（KeePassXC 保存了它）就什么都不写（`changed by another program`），让用户先在 KeePassXC 里关掉数据库再重试。只是开着不会被拒绝：autoflow 写完后 KeePassXC 再保存旧状态会盖掉改动，所以写入前都让用户先关掉。
- 验证用 `autoflow secrets check <名字>`（只显示长度）；`--dry-run` 不读库。容器里把数据库放在卷上：`-e AUTOFLOW_KEEPASS_FILE=/store/secrets.kdbx -v autoflow-store:/store`，口令用 `keepass.key`（如 env 来源）。
- 写法见 autoflow 仓库 README 的「KeePass」一节和 `examples/keepass.yaml`。

## 更换登录的密码和 OTP 种子

`teleport`、`jumpserver` skill 共用这一节。`<条目>` 是 `teleport` 或 `jumpserver`，`<otp secret>` 是 `teleport_otp` 或 `jms_otp`。

秘密在 `~/.local/share/autoflow/secrets.kdbx`：条目的 Password 是登录密码，`otp` 字段是 TOTP 种子。数据库口令由 `keepass.key` 从登录钥匙串（service `autoflow`，account `keepass`）读取。`~/.password-store` 是另一个 `pass`（gpg）库，和这里无关，不要往里写。

- 只读：`autoflow keepass ls`（只列条目路径）、`autoflow secrets check <secret>`（只显示长度）。不要读钥匙串里的口令，不要想办法读出种子或验证码，也不要让用户把口令贴进对话。
- 确认保存口令的钥匙串条目在（只看元数据，不读口令）：`security find-generic-password -s autoflow -a keepass >/dev/null && echo ok`。不在的话让用户检查钥匙串和 `~/.config/autoflow/04-keepass.yaml`。
- 写之前先让用户在 KeePassXC 里关掉数据库：只是开着的话写入会成功，但 KeePassXC 之后再保存旧状态会把它盖掉。
- **换密码**：用户在自己的终端运行 `autoflow keepass set <条目> --force`（不回显、输入两次），或在 KeePassXC 里改。只改 Password，旧值进条目历史，`otp` 字段保留。
- **换 OTP 种子**（服务端重新绑定 MFA 后）会改写库里唯一的副本，先把完整命令给用户、等批准，并先验证再覆盖：
  1. 用户在自己的终端运行 `autoflow otp add <条目>-new`，粘贴新的 `otpauth://` 链接，把打印的验证码和手机上的核对一致。
  2. 一致后，用户运行 `autoflow keepass set <条目> --field otp --force`，粘贴同一个链接（值从终端或管道读，不走命令行参数）。
  3. 删除临时账号 `autoflow otp rm <条目>-new --yes`，再跑一次 `autoflow secrets check <otp secret>`。
- 用户在对话里贴了 `otpauth://` 链接、密钥或密码：提醒这算一次暴露，介意的话可以在服务端重新设置。

**登录被拒绝时怎么查**（autoflow 退出码 3 或 4，密码或 OTP 不对）：❗ 不要重试，否则可能锁号。
1. `autoflow secrets check <secret>` 确认读得到。
2. 比对本机时间：macOS 用 `sntp -t 3 time.apple.com` 看偏差，Linux 用 `timedatectl` 看 `System clock synchronized`。
3. 按上面第 1 步用临时账号核对种子，不一致就重写条目。

## 报错对照

| 现象 | 处理 |
|---|---|
| 报 `the KeePass database ... needs its passphrase` | 没配置 `keepass.key` 又没有终端（Claude 的 Bash、IDE 里的 ProxyCommand、CI）：配置 `keepass.key`，或让用户在自己的终端运行 |
| 报 `wrong passphrase or key file`（退出码 2） | KeePass 口令或密钥文件不对，flow 还没开始。让用户核对 `keepass.key` 指向的条目；不要重试 |
| 报 `uses the Argon2id key derivation` | 数据库用了 Argon2id，autoflow 打不开。让用户在 KeePassXC 的数据库安全设置里改成 Argon2d |
| `keepass set` / `import` 报 `changed by another program` | KeePassXC 开着数据库并保存过。什么都没写，让用户在 KeePassXC 里关掉数据库再重试 |
| 报 `there is no KeePass database ... yet` 或 `has no entry ...` | 数据库或条目不在：用 `autoflow keepass ls` 核对，不要绕过 |
