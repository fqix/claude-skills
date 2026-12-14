---
name: teleport
description: 用 autoflow 自动完成 Teleport（tsh login）的 MFA 登录，并排查 kubectl 经 Teleport 访问集群的问题，底层通过 autoflow 的 teleport flow 执行。遇到这些情况都应使用：tsh 报 "Active profile expired" 或证书过期、kubectl / tsh ssh 因 Teleport 登录失效报错、要登录或重新登录 Teleport、kubectl 连不上经 Teleport 访问的集群、要添加、更换或核对 Teleport 的 OTP 账号、排查 Teleport 自动登录失败。JumpServer 的登录用 jumpserver skill。
---

# Teleport 自动 MFA 登录

登录过程由 [autoflow](https://github.com/fqix/autoflow) 执行，配置在 `~/.config/autoflow/10-mfa.yaml` 的 `teleport` flow：运行 `tsh login --mfa-mode=otp`，自动回答密码和 OTP。

秘密都不经过对话。2026-12-14 起（autoflow v0.9.0）它们在 gopass 的 age 库里（`~/.local/share/gopass/stores/root`，`autoflow gopass ls` 只列名字）：条目 `teleport` 第一行是 Teleport 密码（配置 `teleport_pw: {gopass: {name: teleport}}`），`otpauth:` 一行是 TOTP 种子（`teleport_otp: {gopass: {name: teleport, otp: true}}`）。gopass 的口令由配置顶层的 `gopass_key` 从登录钥匙串（service `autoflow`，account `gopass-age`）读取，交给 autoflow 内嵌的 gopass，不需要 `gopass` 命令、agent 或 pinentry。`~/.password-store` 是另一个 `pass`（gpg）库，和这里无关，不要往里写。autoflow 只在应答那一刻才取值，然后写进 pty，输出里会屏蔽成 `******`。执行时不要 echo、也不要打印这些值。`autoflow secrets check` 的输出里来源一列是 `gopass` 就是现在的方式；如果某台机器上还是 `keychain` / `otp`（旧方式），按文末「旧方式：autoflow otp 和钥匙串」处理。autoflow 本身的用法见 `autoflow` skill。

## 流程

1. **先检查**，不要直接登录：
   ```bash
   autoflow check teleport
   ```
   已满足就直接告诉用户，不要重复登录：重复登录会在 Teleport 审计日志里多一条记录，也会多消耗一次 OTP。check 配了 `expires`，输出里会带到期时间，汇报时引用。
   - 用户说「kubectl 连不上」，但 teleport 已满足：问题不在 MFA，而在 kubeconfig 选到了哪个集群。按下面「kubectl 经 Teleport」一节排查，不要重新登录。
2. **登录**（先按下面「gopass 口令」确认拿得到口令）：
   ```bash
   autoflow run teleport
   ```
3. **汇报**：说明结果和有效期，引用 autoflow 输出里的 `✅ check passed` 或 `✅ ... is satisfied` 行，以及 `tsh status` 的 `Valid until`。

没有后台自动续期（autoflow v0.5.0 移除了 `keep` / `status` / `service`）：会话过期后按上面的流程 `check` → `run` 重新登录即可，不要为此另找后台方案。

## gopass 口令

1. 先确认保存口令的钥匙串条目在（只看元数据，不读口令）：`security find-generic-password -s autoflow -a gopass-age >/dev/null && echo ok`。不在的话**不要**接着读 gopass：没有口令时 gopass 会弹 pinentry-mac 的图形窗口。让用户检查钥匙串和 `~/.config/autoflow/04-gopass.yaml`。
2. 再确认秘密读得到（只显示长度）：`autoflow secrets check teleport_pw teleport_otp`。
   - 全部 ✅ 且来源是 `gopass`：直接登录。
   - 报 `the passphrase does not open the age identities in ...`（退出码 2）：钥匙串里的口令和库不匹配。登录还没开始，什么都没发送。让用户核对钥匙串条目 `autoflow`/`gopass-age`，不要重试。
   - 报 `decrypt gopass entry ...: failed to decrypt`：没拿到口令（配置里没有 `gopass_key`，或钥匙串条目不在）。不要在 Claude 的 Bash 里反复触发：没有 `gopass_key` 时 gopass 会弹 pinentry-mac 的图形窗口。让用户检查 `~/.config/autoflow/04-gopass.yaml` 和钥匙串条目。
3. 不要读钥匙串里的口令，不要让用户把口令贴进对话。
4. 配置里的 `otp_key`（OTP 主密钥，放在 gopass 条目 `autoflow/otp-key`）只给 autoflow 自己的 otp / pass 存储用，teleport flow 现在用不到它。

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

## 密码和 OTP 种子（gopass）

- 只读：`autoflow gopass ls`（只列名字）、`autoflow secrets check teleport_pw teleport_otp`（只显示长度）。gopass 条目没有打印验证码的命令，不要想办法读出种子。
- 换 Teleport 密码：让用户在自己的终端运行 `autoflow gopass set teleport --force`（不回显、输入两次），只改第一行，`otpauth` 行保留。
- 换 OTP 种子（Teleport 重新绑定 MFA 后）会改写库里唯一的副本，先把完整命令给用户、等批准，并先验证再覆盖：
  1. 用 autoflow 的 OTP 存储做一个临时账号来核对：用户在自己的终端运行 `autoflow otp add teleport-new`，粘贴新的 `otpauth://` 链接，把打印的验证码和手机上的核对一致。
  2. 一致后写进 gopass：用户在自己的终端运行 `autoflow gopass set teleport --field otpauth --force`，粘贴同一个链接（值从终端或管道读，不走命令行参数）。
  3. 删除临时账号：`autoflow otp rm teleport-new --yes`；再跑一次 `autoflow secrets check teleport_otp`。
- 用户在对话里贴了 `otpauth://` 链接、密钥或密码：提醒这算一次暴露，介意的话可以在服务端重新设置。
- 迁移前的副本（钥匙串条目、autoflow otp 账号 `teleport`）在用户确认删除前还保留着；它们已经不被 flow 使用。删除不可恢复，必须先问用户。

## 排障

| 现象 | 原因 / 处理 |
|---|---|
| （旧方式）`autoflow` 报 `... protected by a master key`（v0.6.0 起全文是 `the OTP accounts and passwords are protected by a master key`） | 账号已用主密钥加密，当前环境拿不到密钥。退出码 2 时登录没有开始，也没有消耗 OTP；如果报错出现在 flow 的某一步里（v0.5.0，退出码 1），密码已经发出过，算一次失败的登录，**不要重试**。两种情况都按「OTP 主密钥」让用户在自己的终端运行，不要绕过 |
| （旧方式）退出码 2，报 `the OTP master key does not match the stored accounts` | 提供的主密钥不是这批账号的那一把。让用户核对密码管理器里的密钥，`autoflow otp key status` 可以看密钥标识 |
| `autoflow` 退出码 3（提示重复）或 4（命中 fail） | 密码或 OTP 不对，被要求重输或被拒绝。**不要重试**，否则可能锁号。先 `autoflow secrets check`，再比对本机时间（macOS：`sntp -t 3 time.apple.com` 看偏差；Linux：`timedatectl` 看 `System clock synchronized`），然后按上面「密码和 OTP 种子」一节用临时账号核对种子，不一致就重写 gopass 条目 |
| 退出码 124（超时） | 用 `curl -s https://<proxy>/webapi/ping` 检查 proxy 是否可达，不要用 `--insecure` 绕过证书校验 |
| `tsh ssh` / `kubectl` 还要 OTP | 集群开了每个会话都要 MFA（per-session MFA）。`teleport` flow 只处理 `tsh login` 这一步，需要为具体命令另写 flow |
| 报 `the passphrase does not open the age identities in ...`（退出码 2） | gopass 口令不对，登录没开始。按「gopass 口令」处理，不要重试 |
| 报 `decrypt gopass entry "teleport": failed to decrypt` 或 `gopass has no entry "teleport"` | 没拿到 gopass 口令，或条目不在（`autoflow gopass ls` 核对）。按「gopass 口令」处理，不要绕过 |

## 旧方式：autoflow otp 和钥匙串

仅当 `autoflow secrets check` 显示来源还是 `keychain` / `otp`（迁移前，或别的机器）时适用。

### OTP 主密钥（旧方式）

autoflow v0.5.0 起，OTP 账号可以用主密钥加密存放。启用后，`autoflow run teleport` 要先拿到主密钥才会开始登录。

1. 需要登录时先看 `autoflow otp key status`（只读，不需要密钥）：
   - `not protected by a master key`：没启用，直接登录。
   - `protected ...` 且 `... provides that key`：当前环境拿得到密钥（来自环境变量或配置里的 `otp_key`），直接登录。
   - `protected ...` 且 `no master key at hand`：Claude 的 Bash 工具没有终端，autoflow 没法提示输入。**不要运行 `autoflow run`**：跑了也登录不了。autoflow v0.5.1 起会在开始前以退出码 2 退出（`protected by a master key`），不发送任何东西；v0.5.0 则会先开始登录，发出密码后才在 OTP 一步失败（退出码 1），Teleport 会记一次失败的登录，所以本机如果还是 v0.5.0 要先升级。
2. 拿不到密钥时：把 `autoflow run teleport` 给用户，让用户在自己的终端里运行，autoflow 会提示输入主密钥（不回显，1 分钟内输入）。用户登录完后再继续后面的工作。
3. **不要绕过**：不要读钥匙串里的主密钥，不要让用户把密钥贴进对话，不要自己设置 `AUTOFLOW_OTP_KEY`。是否改成免输入（配置 `otp_key` 或 `AUTOFLOW_OTP_KEY_FILE`）由用户决定，细节见 `autoflow` skill 的「OTP 主密钥」一节。

### OTP 账号（旧方式，autoflow otp）

账号名要和配置里 `{otp: {name: ...}}` 一致：Teleport 是 `teleport`。

- 只读操作可以直接做：`autoflow otp list`（只显示 issuer、位数等参数，不显示密钥）、`autoflow secrets check teleport_otp`（只显示长度）。启用了主密钥而当前环境拿不到密钥时，这两条也会以退出码 2 失败，按「OTP 主密钥」处理；`autoflow otp key status` 始终可用。
- `autoflow otp code teleport` 会把当前验证码打到 stdout。只在用户要求核对时使用，不要贴进对话；核对时让用户自己看手机，或者只比较是否一致。
- 添加或更换账号会改写钥匙串，先把完整命令给用户、等批准：
  - 密钥不能经过对话。让用户在自己的终端运行 `autoflow otp add teleport`，按提示粘贴 `otpauth://` 链接或 Base32 密钥，输入不回显。Claude 的 Bash 工具没有终端，读不了这个提示。
  - ❗ 钥匙串里的条目是这台机器上唯一的副本，`--force` 覆盖后旧密钥就没了。更换已有账号时先验证再覆盖：
    1. 用临时名字添加：`autoflow otp add teleport-new`，把打印的验证码和手机上的核对一致。
    2. 一致后再覆盖正式账号：`autoflow otp add teleport --force`（输入同样的链接或密钥）。
    3. 删除临时账号：`autoflow otp rm teleport-new --yes`。
  - 用户给出二维码截图的路径时，可以由 Claude 执行 `autoflow otp add teleport --qr <图片路径> [--force]`。剪贴板（`--qr clipboard`）和拖选屏幕（`--qr screen`）需要用户在自己的电脑上操作。
  - 添加完会打印当前验证码，让用户和手机上的核对一致；再跑一次 `autoflow secrets check`。
- 删除账号 `autoflow otp rm teleport --yes` 不可恢复，必须先问用户。
- 用户在对话里贴了 `otpauth://` 链接或密钥：提醒这算一次暴露，介意的话可以在服务端重新绑定 MFA。
