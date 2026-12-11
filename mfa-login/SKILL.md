---
name: mfa-login
description: 用 autoflow otp 管理的 TOTP 自动完成 Teleport（tsh login）和 JumpServer（SSH 2222 / koko）的 MFA 登录，底层通过 autoflow 的 teleport / jms 两个 flow 执行。遇到这些情况都应使用：tsh 报 "Active profile expired" 或证书过期、kubectl / tsh ssh 因 Teleport 登录失效报错、需要 ssh 到 jumpserver 或 jms-* 主机、ssh 卡在 "[OTP Code]:" / "Please Enter MFA Code"、要添加、更换或核对 Teleport / JumpServer 的 OTP 账号、排查自动 MFA 登录失败。
---

# Teleport / JumpServer 自动 MFA 登录

登录过程由 [autoflow](https://github.com/fqix/autoflow) 执行，配置在 `~/.config/autoflow/10-mfa.yaml`：
- `teleport`：`tsh login --mfa-mode=otp`，自动回答密码和 OTP。
- `jms`：`ssh -fN` 建立 ControlMaster 主连接，自动回答 `[OTP Code]:`。之后到同一别名的 ssh 都复用这条连接，不再问 MFA。

秘密都不经过对话：Teleport 密码存在钥匙串 service `teleport`；TOTP 密钥由 `autoflow otp` 存在钥匙串 service `autoflow-otp` 里，账号名是 `teleport` 和 `jumpserver`，对应配置里的 `{otp: {name: ...}}`；启用了 OTP 主密钥时存的是密文（见下面「OTP 主密钥」）。autoflow 只在应答那一刻才取值，然后写进 pty，输出里会屏蔽成 `******`。执行时不要 echo、也不要打印这些值。autoflow 本身的用法和新增 flow 的写法见 `autoflow` skill。

## 流程

1. **先检查**，不要直接登录：
   ```bash
   autoflow check teleport
   autoflow check jms -p host=<别名>     # 不带 -p 时用默认别名
   ```
   已满足就直接告诉用户，不要重复登录：重复登录会在 Teleport 审计日志里多一条记录，也会多消耗一次 OTP。`teleport` 的 check 配了 `expires`，输出里会带到期时间，汇报时引用。
   - 用户说「kubectl 连不上」，但 teleport 已满足：问题不在 MFA，而在 kubeconfig 选到了哪个集群。按下面「kubectl 经 Teleport」一节排查，不要重新登录。
2. **登录**（需要登录时，先按下面「OTP 主密钥」确认拿得到密钥）：
   ```bash
   autoflow run teleport
   autoflow run jms -p host=<别名>
   ```
   - `jms` 的别名必须在配置的 `params.host.allow` 白名单里；guard `ssh_direct` 会拒绝经过 ProxyJump / ProxyCommand 的目标。要新增一台 JumpServer，就把别名加进白名单。不要绕过白名单和 guard。
   - 登录后在目标机上执行命令用普通的 `ssh <别名> <命令>`，它会复用主连接。命令本身仍要遵守用户的审批规则：只读命令可以直接执行，修改类命令要先问用户。
   - 用户想要一个自动过完 OTP 的交互式 shell：如果配置里有带 `handoff: true` 的 flow（如 `jms-shell`），让用户在自己的终端里运行 `autoflow run jms-shell`。Claude 的 Bash 工具没有终端，handoff 跑不起来。
3. **汇报**：
   - 说明结果和有效期，引用 autoflow 输出里的 `✅ check passed` 或 `✅ ... is satisfied` 行。
   - Teleport 还可以引用 `tsh status` 的 `Valid until`；JumpServer 可以引用 `ssh -O check <别名>` 的 `Master running`。

## OTP 主密钥

autoflow v0.5.0 起，OTP 账号可以用主密钥加密存放。启用后，`autoflow run teleport` / `autoflow run jms` 要先拿到主密钥才会开始登录。

1. 需要登录时先看 `autoflow otp key status`（只读，不需要密钥）：
   - `not protected by a master key`：没启用，直接登录。
   - `protected ...` 且 `... provides that key`：当前环境拿得到密钥（来自环境变量或配置里的 `otp_key`），直接登录。
   - `protected ...` 且 `no master key at hand`：Claude 的 Bash 工具没有终端，autoflow 没法提示输入。**不要运行 `autoflow run`**：跑了也登录不了。autoflow v0.5.1 起会在开始前以退出码 2 退出（`protected by a master key`），不发送任何东西；v0.5.0 则会先开始登录，发出密码后才在 OTP 一步失败（退出码 1），Teleport / JumpServer 会记一次失败的登录，所以本机如果还是 v0.5.0 要先升级。
2. 拿不到密钥时：把 `autoflow run teleport`（或 `autoflow run jms -p host=<别名>`）给用户，让用户在自己的终端里运行，autoflow 会提示输入主密钥（不回显，1 分钟内输入）。用户登录完后再继续后面的工作。
3. **不要绕过**：不要读钥匙串里的主密钥，不要让用户把密钥贴进对话，不要自己设置 `AUTOFLOW_OTP_KEY`。是否改成免输入（配置 `otp_key` 或 `AUTOFLOW_OTP_KEY_FILE`）由用户决定，细节见 `autoflow` skill 的「OTP 主密钥」一节。

## 没有后台保持登录

autoflow v0.5.0 移除了 `keep` / `status` / `service`，不再有后台自动续期：会话过期后，按上面的流程 `check` → `run` 重新登录即可。不要为此另找后台方案。配置里如果还留着 `keep:` 或 `notify:` 段，lint 会报错并指出来，见 `autoflow` skill 的「已移除：会话保持」。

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

## OTP 账号（autoflow otp）

账号名要和配置里 `{otp: {name: ...}}` 一致：Teleport 是 `teleport`，JumpServer 是 `jumpserver`。

- 只读操作可以直接做：`autoflow otp list`（只显示 issuer、位数等参数，不显示密钥）、`autoflow secrets check teleport_otp jms_otp`（只显示长度）。启用了主密钥而当前环境拿不到密钥时，这两条也会以退出码 2 失败，按「OTP 主密钥」处理；`autoflow otp key status` 始终可用。
- `autoflow otp code <名字>` 会把当前验证码打到 stdout。只在用户要求核对时使用，不要贴进对话；核对时让用户自己看手机，或者只比较是否一致。
- 添加或更换账号会改写钥匙串，先把完整命令给用户、等批准：
  - 密钥不能经过对话。让用户在自己的终端运行 `autoflow otp add <名字>`，按提示粘贴 `otpauth://` 链接或 Base32 密钥，输入不回显。Claude 的 Bash 工具没有终端，读不了这个提示。
  - ❗ 钥匙串里的条目是这台机器上唯一的副本（cotp 已卸载），`--force` 覆盖后旧密钥就没了。更换已有账号时先验证再覆盖：
    1. 用临时名字添加：`autoflow otp add teleport-new`，把打印的验证码和手机上的核对一致。
    2. 一致后再覆盖正式账号：`autoflow otp add teleport --force`（输入同样的链接或密钥）。
    3. 删除临时账号：`autoflow otp rm teleport-new --yes`。
  - 用户给出二维码截图的路径时，可以由 Claude 执行 `autoflow otp add <名字> --qr <图片路径> [--force]`。剪贴板（`--qr clipboard`）和拖选屏幕（`--qr screen`）需要用户在自己的电脑上操作。
  - 添加完会打印当前验证码，让用户和手机上的核对一致；再跑一次 `autoflow secrets check`。
- 删除账号 `autoflow otp rm <名字> --yes` 不可恢复，必须先问用户。
- 用户在对话里贴了 `otpauth://` 链接或密钥：提醒这算一次暴露，介意的话可以在服务端重新绑定 MFA。

## 排障

| 现象 | 原因 / 处理 |
|---|---|
| `autoflow` 报 `the OTP accounts are protected by a master key` | 账号已用主密钥加密，当前环境拿不到密钥。退出码 2 时登录没有开始，也没有消耗 OTP；如果报错出现在 flow 的某一步里（v0.5.0，退出码 1），密码已经发出过，算一次失败的登录，**不要重试**。两种情况都按「OTP 主密钥」让用户在自己的终端运行，不要绕过 |
| 退出码 2，报 `the OTP master key does not match the stored accounts` | 提供的主密钥不是这批账号的那一把。让用户核对密码管理器里的密钥，`autoflow otp key status` 可以看密钥标识 |
| `autoflow` 退出码 3（提示重复）或 4（命中 fail） | 密码或 OTP 不对，被要求重输或被拒绝。**不要重试**，否则可能锁号。先 `autoflow secrets check`，再比对本机时间（macOS：`sntp -t 3 time.apple.com` 看偏差；Linux：`timedatectl` 看 `System clock synchronized`），然后让用户用 `autoflow otp code <名字>` 和手机上的验证码核对；不一致就按上面「OTP 账号」一节重新添加 |
| 退出码 124（超时） | Teleport：用 `curl -s https://<proxy>/webapi/ping` 检查 proxy 是否可达，不要用 `--insecure` 绕过证书校验。JumpServer：看 echo 出来的最后一个提示，是否有 flow 没覆盖的新提示 |
| `jms` 命中 fail `continue connecting` | 首次连接要确认 host key。让用户自己手动 ssh 一次，核对指纹后确认；不要自动回答 yes |
| `jms` 报参数不在允许列表 | 别名不在 `params.host.allow` 里。确认要连的确实是 JumpServer 后，再加进 `~/.config/autoflow/10-mfa.yaml` |
| guard `ssh_direct` 拒绝 | 该别名经过 ProxyJump / ProxyCommand。不要删掉 guard，先确认 ssh 配置是否符合预期 |
| `jms` 命中 fail `Select MFA Option` | 账号绑定了多种 MFA。先问用户用哪种，再把这条从 `fail` 移到 `answers`：`{expect: 'Select MFA Option', text: '<序号>'}`；或者让用户只保留 OTP |
| JumpServer 要求输入密码 | 用户公钥没在 JumpServer 上登记。可以登记公钥，也可以把密码存进钥匙串，再在 flow 里加一条 `password:` 应答 |
| 想确认确实走了 MFA，而不是复用了旧连接 | `ssh -O exit <别名>` 会断开主连接**及所有复用它的会话**，执行前先问用户；断开后再 `autoflow run jms`，输出里能看到 `[OTP Code]:` 和 `answered secret jms_otp` |
| `tsh ssh` / `kubectl` 还要 OTP | 集群开了每个会话都要 MFA（per-session MFA）。`teleport` flow 只处理 `tsh login` 这一步，需要为具体命令另写 flow |
