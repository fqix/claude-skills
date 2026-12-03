---
name: mfa-login
description: 用 cotp 里的 TOTP 自动完成 Teleport（tsh login）和 JumpServer（SSH 2222 / koko）的 MFA 登录。遇到这些情况都应使用：tsh 报 "Active profile expired" 或证书过期、kubectl / tsh ssh 因 Teleport 登录失效报错、需要 ssh 到 jumpserver 或 jms-* 主机、ssh 卡在 "[OTP Code]:" / "Please Enter MFA Code"、要往 cotp 添加或核对 Teleport / JumpServer 的 OTP 账号、排查自动 MFA 登录失败。
---

# Teleport / JumpServer 的 cotp 自动 MFA 登录

这几项秘密都不经过对话和命令行参数：
- cotp 主密码：存在钥匙串，service 名是 `COTP_KEYCHAIN`（默认 `cotp-master`）
- Teleport 密码：存在钥匙串，service 名是 `TSH_KEYCHAIN`（默认 `teleport`）
- TOTP 密钥：存在 cotp 加密库

脚本在用到时才从钥匙串读取，再通过 stdin、expect 或 askpass 交给目标程序。这样做是为了让密码、验证码和 Secret 不进入 shell 历史、`ps` 输出和对话记录。所以执行时也不要 echo 或打印这些值。

脚本目录：`~/.claude/skills/mfa-login/scripts/`（下文简称 `scripts/`）

| 脚本 | 作用 |
|---|---|
| `check.sh [ssh别名...]` | 只读自检：配置、依赖、钥匙串条目、cotp 账号、tsh 有效期、ControlMaster 是否存活；不带参数时检查 `JMS_HOSTS` |
| `tsh-login.sh [tsh login 参数]` | 按配置里的 proxy / user 调用 `tsh-login.exp` |
| `tsh-login.exp [tsh login 参数]` | expect 驱动 `tsh login --mfa-mode=otp`，自动填密码和 OTP |
| `jms-ssh.sh <ssh 参数>` | 设置 `SSH_ASKPASS` 后执行 ssh，MFA 由 `jms-askpass.sh` 回答。只接受 `JMS_HOSTS` 对应的 JumpServer 地址，经过 ProxyJump / ProxyCommand 的连接直接拒绝（退出码 2），防止凭据被交给其他主机 |
| `jms-askpass.sh` | askpass 程序，只能经 `jms-ssh.sh` 使用：`[xxx Code]:` 返回 cotp 验证码，发往 JumpServer 的 `user@host's password:` 返回 `JMS_KEYCHAIN` 里的密码，其他提示一律拒绝回答 |

## 配置

本机的环境相关值都在 skill 目录下的 `config.env`。这个文件不进 Git，字段说明见 `config.example.env`。它只包含地址、用户名、别名和钥匙串 service 名，不包含秘密，可以直接 `cat` 查看。

开始前先读一遍 `config.env`，取出这几个值：
- `TSH_PROXY` / `TSH_USER`：Teleport proxy 地址和用户名
- `JMS_HOSTS`：`~/.ssh/config` 里指向 JumpServer 的 Host 别名，通常已开启 ControlMaster
- `TELEPORT_KUBECONFIG`：现成的 Teleport kubeconfig 路径，可选
- `*_OTP_ISSUER`：cotp 里账号的 issuer
- `*_KEYCHAIN`：钥匙串 service 名

脚本会自己加载这个文件，环境变量里已有的值优先。如果文件不存在，`check.sh` 会提示，这时让用户从 `config.example.env` 复制一份再修改。

## 流程

1. **先自检**：执行 `scripts/check.sh`。如果 tsh 还在有效期内或 ControlMaster 还活着，就不需要重新登录，直接告诉用户即可。重复登录会在 Teleport 审计日志里多出记录，也会多消耗一次 OTP。
   - 用户说「kubectl 连不上」，但 tsh 还有效：问题不在 MFA，而在 kubeconfig 选到了哪个集群。按下面「kubectl 经 Teleport」一节排查，不要重新登录。
2. **Teleport**：
   ```bash
   ~/.claude/skills/mfa-login/scripts/tsh-login.sh
   ```
   用 `tsh status` 确认 `Valid until` 已更新。输出开头的 `]11;?\[6n` 是 tsh 向终端查询颜色和光标位置的控制字符，可以忽略。
3. **JumpServer**：
   ```bash
   ~/.claude/skills/mfa-login/scripts/jms-ssh.sh <别名> <只读命令>
   ```
   只想建立主连接、供 VS Code Remote-SSH 或后续 ssh 复用时，执行 `jms-ssh.sh -fN <别名>`。在目标机上执行的命令同样要遵守用户的审批规则：只读命令可以直接执行，修改类命令要先问用户。
4. **汇报**：说明登录结果和有效期，并引用 `tsh status` 或 `ssh -v` 里的 `Authenticated to ... using "keyboard-interactive"` 作为依据。

## kubectl 经 Teleport

`tsh login` 只拿到 Teleport 证书，不会自动把 kubectl 指向 Teleport 集群。kubectl 能不能用，要看当前生效的 kubeconfig 和 context。按下面的顺序只读排查：

1. 先看 kubectl 现在用的是哪个集群：`echo $KUBECONFIG`、`kubectl config current-context`
   - 报 `current-context is not set`，或者连的是 `localhost:8080`，说明根本没选中集群。
2. `tsh kube ls`：列出用户在 Teleport 上能访问的集群，`Selected` 一列标记当前选中的。
3. 找现成的 Teleport kubeconfig：先看配置里的 `TELEPORT_KUBECONFIG`；没配的话 `ls ~/.kube/` 找。验证方法：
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

## 添加或更新 cotp 账号

只要会修改 cotp 库，都先把库备份到 scratchpad，并告诉用户备份路径。库文件是 `~/Library/Application Support/cotp/db.cotp`。

```bash
printf '%s\n%s\n' "$(security find-generic-password -s <COTP_KEYCHAIN> -w)" '<BASE32 secret>' \
  | cotp --password-stdin add --issuer <TSH_OTP_ISSUER 或 JMS_OTP_ISSUER> --label <用户名> --algorithm sha1 --digits 6 --period 30 --secret-stdin
```

- `--algorithm` 只接受小写：`sha1`、`sha256`、`sha512`、`md5`。写成 `SHA1` 会参数报错，退出码 2，库不会被修改。
- 用户如果给的是 `otpauth://` 链接，从里面取出 `secret`、`algorithm`、`digits`、`period` 作为参数。issuer 统一用配置里的 `*_OTP_ISSUER`，不用链接里的域名，否则脚本按 issuer 找不到账号。
- 添加前先用 `extract` 确认账号不存在，避免重复添加。
- 添加后要独立核对验证码：用 Python 标准库按 RFC 6238 算一次（HMAC-SHA1 + 动态截断），和 `cotp extract` 的结果比对。如果刚好跨过 30 秒边界导致不一致，重跑一次即可。
- Secret 出现在对话里，本身就是一次暴露。要提醒用户：介意的话可以在服务端重新绑定 MFA。

## cotp 行为要点（v1.11.1 源码核实）

- 主密码最少 8 位，不能取消。也没有环境变量或钥匙串集成，只能用全局参数 `--password-stdin`，而且要写在子命令前面。
- 首次初始化库时只能在终端里交互输入主密码，stdin 管道不起作用。遇到库不存在的情况，让用户自己在终端运行一次 `cotp`。
- `extract --issuer/--label` 是通配符匹配，不区分大小写，要整串对上：`Teleport` 匹配不到 `teleport.example.com`，要写 `teleport*`。返回第一个匹配到的账号，验证码打印到 stdout。

## 排障

| 现象 | 原因 / 处理 |
|---|---|
| askpass 打印 `未处理的提示: Are you sure you want to continue connecting` | 首次连接，需要确认 host key。让用户手动 ssh 一次确认后再用 |
| `jms-ssh: 拒绝自动应答` | 目标不在 `JMS_HOSTS` 中，或者连接经过跳板。确认要连的确实是 JumpServer 后，把别名加进 `config.env` 的 `JMS_HOSTS`；不要绕过这个检查 |
| askpass 遇到 `Please Select MFA Option` | JumpServer 账号绑定了多种 MFA，脚本没有处理选择这一步。告诉用户：要么只保留 OTP，要么扩展 `jms-askpass.sh` 来回答选项序号 |
| JumpServer 要求输密码，但钥匙串里没有 `JMS_KEYCHAIN` 条目 | 用户公钥没在 JumpServer 上登记。可以登记公钥，也可以让用户自己执行 `security add-generic-password -s <JMS_KEYCHAIN> -a <user> -w` |
| 想确认确实走了 MFA，而不是复用了旧连接 | `jms-ssh.sh -v -o ControlMaster=no -o ControlPath=none <别名> hostname`，在输出里看 `keyboard-interactive` |
| tsh 报 OTP 无效 | 先比对本机时间和服务端时间，再用上面的 RFC 6238 方法核对 cotp 里的 Secret |
| `tsh ssh` / `kubectl` 还要 OTP | 集群开了每个会话都要 MFA（per-session MFA），`tsh-login.exp` 只处理 `tsh login` 这一步，需要另外处理 |
| expect 退出码 124 | 等提示超时（60s）。用 `curl -s https://<proxy>/webapi/ping` 检查 proxy 是否可达；不要用 `--insecure` 绕过证书校验 |
