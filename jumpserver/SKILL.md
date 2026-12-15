---
name: jumpserver
description: 用 autoflow 自动完成 JumpServer（SSH 2222 / koko）的 MFA 登录：建立 ControlMaster 主连接并自动回答 OTP，之后到同一别名的 ssh 都复用这条连接，底层通过 autoflow 的 jms flow 执行。遇到这些情况都应使用：需要 ssh 到 jumpserver 或 jms-* 主机、ssh 卡在 "[OTP Code]:" / "Please Enter MFA Code"、要在 JumpServer 后面的机器上执行命令、要添加、更换或核对 JumpServer 的 OTP 账号、排查 JumpServer 自动登录失败。Teleport 的登录用 teleport skill。
---

# JumpServer 自动 MFA 登录

登录过程由 [autoflow](https://github.com/fqix/autoflow) 执行，配置在 `~/.config/autoflow/10-mfa.yaml` 的 `jms` flow：运行 `ssh -fN` 建立 ControlMaster 主连接，自动回答 `[OTP Code]:`。之后到同一别名的 ssh 都复用这条连接，不再问 MFA。

秘密都不经过对话。它们在 KeePass 数据库里（autoflow v0.11.0 起，之前是 gopass 库，2026-12-15 已迁移；`~/.local/share/autoflow/secrets.kdbx`，`autoflow keepass ls` 只列条目路径）：条目 `jumpserver` 只有 `otp` 字段，是 TOTP 种子（配置 `jms_otp: {keepass: {entry: jumpserver, otp: true}}`）。数据库的口令由配置里的 `keepass.key` 从登录钥匙串（service `autoflow`，account `keepass`）读取；KeePassXC 用同一个口令也能打开这个文件。旧的 gopass 库（`~/.local/share/gopass/stores/root`）已不再使用；`~/.password-store` 是另一个 `pass`（gpg）库，和这里无关，不要往里写。autoflow 只在应答那一刻才取值，然后写进 pty，输出里会屏蔽成 `******`。执行时不要 echo、也不要打印这些值。autoflow 本身的用法见 `autoflow` skill。

## 流程

1. **先检查**，不要直接登录：
   ```bash
   autoflow check jms -p host=<别名>     # 不带 -p 时用默认别名
   ```
   已满足（主连接还在）就直接用，不要重复登录：重复登录会多消耗一次 OTP。
2. **登录**（先按下面「KeePass 口令」确认拿得到口令）：
   ```bash
   autoflow run jms -p host=<别名>
   ```
   - 别名必须在配置的 `params.host.allow` 白名单里；guard `ssh_direct` 会拒绝经过 ProxyJump / ProxyCommand 的目标。要新增一台 JumpServer，就把别名加进白名单。不要绕过白名单和 guard。
   - 登录后在目标机上执行命令用普通的 `ssh <别名> <命令>`，它会复用主连接。命令本身仍要遵守用户的审批规则：只读命令可以直接执行，修改类命令要先问用户。
   - 用户想要一个自动过完 OTP 的交互式 shell：如果配置里有带 `handoff: true` 的 flow（如 `jms-shell`），让用户在自己的终端里运行 `autoflow run jms-shell`。Claude 的 Bash 工具没有终端，handoff 跑不起来。
3. **汇报**：说明结果，引用 autoflow 输出里的 `✅ check passed` 或 `✅ ... is satisfied` 行，以及 `ssh -O check <别名>` 的 `Master running`。

没有后台自动续期：主连接断开后按上面的流程 `check` → `run` 重新登录即可，不要为此另找后台方案。

## KeePass 口令

1. 先确认保存口令的钥匙串条目在（只看元数据，不读口令）：`security find-generic-password -s autoflow -a keepass >/dev/null && echo ok`。不在的话让用户检查钥匙串和 `~/.config/autoflow/04-keepass.yaml`。没有口令又没有终端时 autoflow 直接报错（`needs its passphrase`），不会弹窗，也不会发送任何东西。
2. 再确认秘密读得到（只显示长度）：`autoflow secrets check jms_otp`。
   - 全部 ✅ 且来源是 `keepass`：直接登录。
   - 报 `wrong passphrase or key file`（退出码 2）：钥匙串里的口令和数据库不匹配。登录还没开始，什么都没发送。让用户核对钥匙串条目 `autoflow`/`keepass`，不要重试。
   - 报 `there is no KeePass database ... yet` 或 `has no entry ...`：数据库或条目不在，用 `autoflow keepass ls` 核对。
   - 报 `uses the Argon2id key derivation`：数据库在 KeePassXC 里被改成了 Argon2id，autoflow 打不开。让用户在 KeePassXC 的数据库安全设置里改回 Argon2d。
3. 不要读钥匙串里的口令，不要让用户把口令贴进对话。
4. 配置里的 `otp_key`（OTP 主密钥，放在 KeePass 条目 `autoflow/otp-key` 的 Password）只给 autoflow 自己的 otp / pass 存储用，jms flow 现在用不到它。

## 密码和 OTP 种子（KeePass）

- 只读：`autoflow keepass ls`（只列条目路径）、`autoflow secrets check jms_otp`（只显示长度）。不要想办法读出种子或验证码。
- 换 OTP 种子（JumpServer 重新绑定 MFA 后）会改写库里唯一的副本（旧值留在条目历史里），先把完整命令给用户、等批准，并先验证再覆盖：
  1. 用 autoflow 的 OTP 存储做一个临时账号来核对：用户在自己的终端运行 `autoflow otp add jumpserver-new`，粘贴新的 `otpauth://` 链接，把打印的验证码和手机上的核对一致。
  2. 一致后写进 KeePass：用户在自己的终端运行 `autoflow keepass set jumpserver --field otp --force`，粘贴同一个链接（值从终端或管道读，不走命令行参数）。写之前先让用户在 KeePassXC 里关掉数据库：只是开着的话写入会成功，KeePassXC 之后再保存旧状态会把它盖掉。
  3. 删除临时账号：`autoflow otp rm jumpserver-new --yes`；再跑一次 `autoflow secrets check jms_otp`。
- 用户在对话里贴了 `otpauth://` 链接、密钥或密码：提醒这算一次暴露，介意的话可以在服务端重新设置。

## 排障

| 现象 | 原因 / 处理 |
|---|---|
| `autoflow` 退出码 3（提示重复）或 4（命中 fail） | OTP 不对，被要求重输或被拒绝。**不要重试**，否则可能锁号。先 `autoflow secrets check`，再比对本机时间（macOS：`sntp -t 3 time.apple.com` 看偏差；Linux：`timedatectl` 看 `System clock synchronized`），然后按上面「密码和 OTP 种子」一节用临时账号核对种子，不一致就重写 KeePass 条目 |
| 退出码 124（超时） | 看 echo 出来的最后一个提示，是否有 flow 没覆盖的新提示 |
| 命中 fail `continue connecting` | 首次连接要确认 host key。让用户自己手动 ssh 一次，核对指纹后确认；不要自动回答 yes |
| 报参数不在允许列表 | 别名不在 `params.host.allow` 里。确认要连的确实是 JumpServer 后，再加进 `~/.config/autoflow/10-mfa.yaml` |
| guard `ssh_direct` 拒绝 | 该别名经过 ProxyJump / ProxyCommand。不要删掉 guard，先确认 ssh 配置是否符合预期 |
| 命中 fail `Select MFA Option` | 账号绑定了多种 MFA。先问用户用哪种，再把这条从 `fail` 移到 `answers`：`{expect: 'Select MFA Option', text: '<序号>'}`；或者让用户只保留 OTP |
| JumpServer 要求输入密码 | 用户公钥没在 JumpServer 上登记。可以登记公钥，也可以让用户在自己的终端运行 `autoflow keepass set jumpserver --force` 把密码写进条目的 Password（`otp` 字段保留），再在配置里加 `jms_pw: {keepass: {entry: jumpserver}}` 和一条 `password:` 应答 |
| 想确认确实走了 MFA，而不是复用了旧连接 | `ssh -O exit <别名>` 会断开主连接**及所有复用它的会话**，执行前先问用户；断开后再 `autoflow run jms`，输出里能看到 `[OTP Code]:` 和 `answered secret jms_otp` |
| 报 `wrong passphrase or key file`（退出码 2） | KeePass 口令不对，登录没开始。按「KeePass 口令」处理，不要重试 |
| 报 `needs its passphrase` 或 `has no entry "jumpserver"` | 没拿到 KeePass 口令（`keepass.key` 或钥匙串条目不在），或条目不在（`autoflow keepass ls` 核对）。按「KeePass 口令」处理，不要绕过 |
