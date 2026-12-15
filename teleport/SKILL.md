---
name: teleport
description: 用 autoflow 自动完成 Teleport（tsh login）的 MFA 登录，并排查 kubectl 经 Teleport 访问集群的问题，底层通过 autoflow 的 teleport flow 执行。遇到这些情况都应使用：tsh 报 "Active profile expired" 或证书过期、kubectl / tsh ssh 因 Teleport 登录失效报错、要登录或重新登录 Teleport、kubectl 连不上经 Teleport 访问的集群、要添加、更换或核对 Teleport 的 OTP 账号、排查 Teleport 自动登录失败。JumpServer 的登录用 jumpserver skill。
---

# Teleport 自动 MFA 登录

登录过程由 [autoflow](https://github.com/fqix/autoflow) 执行，配置在 `~/.config/autoflow/10-mfa.yaml` 的 `teleport` flow：运行 `tsh login --mfa-mode=otp`，自动回答密码和 OTP。

秘密都不经过对话。它们在 KeePass 数据库里（autoflow v0.11.0 起，之前是 gopass 库，2026-12-15 已迁移；`~/.local/share/autoflow/secrets.kdbx`，`autoflow keepass ls` 只列条目路径）：条目 `teleport` 的 Password 是 Teleport 密码（配置 `teleport_pw: {keepass: {entry: teleport}}`），`otp` 字段是 TOTP 种子（`teleport_otp: {keepass: {entry: teleport, otp: true}}`）。数据库的口令由配置里的 `keepass.key` 从登录钥匙串（service `autoflow`，account `keepass`）读取；KeePassXC 用同一个口令也能打开这个文件。旧的 gopass 库（`~/.local/share/gopass/stores/root`）已不再使用；`~/.password-store` 是另一个 `pass`（gpg）库，和这里无关，不要往里写。autoflow 只在应答那一刻才取值，然后写进 pty，输出里会屏蔽成 `******`。执行时不要 echo、也不要打印这些值。autoflow 本身的用法见 `autoflow` skill。

## 流程

1. **先检查**，不要直接登录：
   ```bash
   autoflow check teleport
   ```
   已满足就直接告诉用户，不要重复登录：重复登录会在 Teleport 审计日志里多一条记录，也会多消耗一次 OTP。check 配了 `expires`，输出里会带到期时间，汇报时引用。
   - 用户说「kubectl 连不上」，但 teleport 已满足：问题不在 MFA，而在 kubeconfig 选到了哪个集群。按下面「kubectl 经 Teleport」一节排查，不要重新登录。
2. **登录**（先按下面「KeePass 口令」确认拿得到口令）：
   ```bash
   autoflow run teleport
   ```
3. **汇报**：说明结果和有效期，引用 autoflow 输出里的 `✅ check passed` 或 `✅ ... is satisfied` 行，以及 `tsh status` 的 `Valid until`。

没有后台自动续期：会话过期后按上面的流程 `check` → `run` 重新登录即可，不要为此另找后台方案。

## KeePass 口令

1. 先确认保存口令的钥匙串条目在（只看元数据，不读口令）：`security find-generic-password -s autoflow -a keepass >/dev/null && echo ok`。不在的话让用户检查钥匙串和 `~/.config/autoflow/04-keepass.yaml`。没有口令又没有终端时 autoflow 直接报错（`needs its passphrase`），不会弹窗，也不会发送任何东西。
2. 再确认秘密读得到（只显示长度）：`autoflow secrets check teleport_pw teleport_otp`。
   - 全部 ✅ 且来源是 `keepass`：直接登录。
   - 报 `wrong passphrase or key file`（退出码 2）：钥匙串里的口令和数据库不匹配。登录还没开始，什么都没发送。让用户核对钥匙串条目 `autoflow`/`keepass`，不要重试。
   - 报 `there is no KeePass database ... yet` 或 `has no entry ...`：数据库或条目不在，用 `autoflow keepass ls` 核对。
   - 报 `uses the Argon2id key derivation`：数据库在 KeePassXC 里被改成了 Argon2id，autoflow 打不开。让用户在 KeePassXC 的数据库安全设置里改回 Argon2d。
3. 不要读钥匙串里的口令，不要让用户把口令贴进对话。
4. 配置里的 `otp_key`（OTP 主密钥，放在 KeePass 条目 `autoflow/otp-key` 的 Password）只给 autoflow 自己的 otp / pass 存储用，teleport flow 现在用不到它。

## kubectl 经 Teleport

`tsh login` 只拿到 Teleport 证书，不会自动把 kubectl 指向 Teleport 集群。kubectl 能不能用，要看当前生效的 kubeconfig 和 context。按下面的顺序只读排查：

1. 先看 kubectl 现在用的是哪个集群：`echo $KUBECONFIG`、`kubectl config current-context`
   - 报 `current-context is not set`，或者连的是 `localhost:8080`，说明根本没选中集群。
2. `tsh kube ls`：列出用户在 Teleport 上能访问的集群，`Selected` 一列标记当前选中的。
3. 找现成的 Teleport kubeconfig：`ls ~/.kube/`，一般是 `teleport-*.yaml` 这类单独的文件。验证方法：
   ```bash
   kubectl --kubeconfig <文件> config get-contexts
   kubectl --kubeconfig <文件> version --request-timeout=15s
   ```
   能连上的话，优先建议用户临时用它：`export KUBECONFIG=<文件>`，或者给命令加 `--kubeconfig` 参数。这样不改任何文件。
4. 要让默认 kubectl 直接能用，就执行 `tsh kube login <cluster>`。它会写入 `$KUBECONFIG` 列表里的第一个文件（没设 `KUBECONFIG` 时写 `~/.kube/config`）（v16.5.18 源码 `lib/kube/kubeconfig/kubeconfig.go` `PathFromEnv`），新增 context 并设为当前 context。
   - 这会修改 kubeconfig，属于变更操作。执行前要列出完整命令和目标文件，等用户批准。
   - `--all` 会把所有集群都写进去，`--set-context-name` 可以自定义 context 名。
5. 如果 kubeconfig 里的集群地址是 `127.0.0.1:<端口>` 这类本地转发，又连不上，说明是隧道或端口转发没起来，和 Teleport / MFA 无关。直接告诉用户即可，不要尝试重新登录。

`tsh kube login` 之后再执行 `kubectl` 时又被要求输入 OTP，说明集群开了每个会话都要 MFA（per-session MFA），见下面排障表。

## 密码和 OTP 种子（KeePass）

- 只读：`autoflow keepass ls`（只列条目路径）、`autoflow secrets check teleport_pw teleport_otp`（只显示长度）。不要想办法读出种子或验证码。
- 换 Teleport 密码：让用户在自己的终端运行 `autoflow keepass set teleport --force`（不回显、输入两次），只改 Password，旧值进条目历史，`otp` 字段保留。也可以在 KeePassXC 里改。用 autoflow 写之前先让用户在 KeePassXC 里关掉数据库：autoflow 只在写入那一瞬间文件被保存时才拒绝（`changed by another program`），只是开着的话写入会成功，KeePassXC 之后再保存旧状态会把它盖掉。
- 换 OTP 种子（Teleport 重新绑定 MFA 后）会改写库里唯一的副本（旧值留在条目历史里），先把完整命令给用户、等批准，并先验证再覆盖：
  1. 用 autoflow 的 OTP 存储做一个临时账号来核对：用户在自己的终端运行 `autoflow otp add teleport-new`，粘贴新的 `otpauth://` 链接，把打印的验证码和手机上的核对一致。
  2. 一致后写进 KeePass：用户在自己的终端运行 `autoflow keepass set teleport --field otp --force`，粘贴同一个链接（值从终端或管道读，不走命令行参数）。
  3. 删除临时账号：`autoflow otp rm teleport-new --yes`；再跑一次 `autoflow secrets check teleport_otp`。
- 用户在对话里贴了 `otpauth://` 链接、密钥或密码：提醒这算一次暴露，介意的话可以在服务端重新设置。

## 排障

| 现象 | 原因 / 处理 |
|---|---|
| `autoflow` 退出码 3（提示重复）或 4（命中 fail） | 密码或 OTP 不对，被要求重输或被拒绝。**不要重试**，否则可能锁号。先 `autoflow secrets check`，再比对本机时间（macOS：`sntp -t 3 time.apple.com` 看偏差；Linux：`timedatectl` 看 `System clock synchronized`），然后按上面「密码和 OTP 种子」一节用临时账号核对种子，不一致就重写 KeePass 条目 |
| 退出码 124（超时） | 用 `curl -s https://<proxy>/webapi/ping` 检查 proxy 是否可达，不要用 `--insecure` 绕过证书校验 |
| `tsh ssh` / `kubectl` 还要 OTP | 集群开了每个会话都要 MFA（per-session MFA）。`teleport` flow 只处理 `tsh login` 这一步，需要为具体命令另写 flow |
| 报 `wrong passphrase or key file`（退出码 2） | KeePass 口令不对，登录没开始。按「KeePass 口令」处理，不要重试 |
| 报 `needs its passphrase` 或 `has no entry "teleport"` | 没拿到 KeePass 口令（`keepass.key` 或钥匙串条目不在），或条目不在（`autoflow keepass ls` 核对）。按「KeePass 口令」处理，不要绕过 |
