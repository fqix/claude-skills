---
name: mfa-login
description: 用 cotp 里的 TOTP 自动完成 Teleport（tsh login）和 JumpServer（SSH 2222 / koko）的 MFA 登录，底层通过 autoflow 的 teleport / jms 两个 flow 执行。遇到这些情况都应使用：tsh 报 "Active profile expired" 或证书过期、kubectl / tsh ssh 因 Teleport 登录失效报错、需要 ssh 到 jumpserver 或 jms-* 主机、ssh 卡在 "[OTP Code]:" / "Please Enter MFA Code"、要往 cotp 添加或核对 Teleport / JumpServer 的 OTP 账号、排查自动 MFA 登录失败。
---

# Teleport / JumpServer 自动 MFA 登录

登录过程由 [autoflow](https://github.com/fqix/autoflow) 执行，配置在 `~/.config/autoflow/10-mfa.yaml`：
- `teleport`：`tsh login --mfa-mode=otp`，自动回答密码和 OTP。
- `jms`：`ssh -fN` 建立 ControlMaster 主连接，自动回答 `[OTP Code]:`。之后到同一别名的 ssh 都复用这条连接，不再问 MFA。

秘密都不经过对话：Teleport 密码存在钥匙串 service `teleport`，cotp 主密码存在钥匙串 `cotp-master`，TOTP 密钥存在 cotp 加密库里。autoflow 只在应答那一刻才取值，然后写进 pty，输出里会屏蔽成 `******`。执行时不要 echo、也不要打印这些值。autoflow 本身的用法和新增 flow 的写法见 `autoflow` skill。

## 流程

1. **先检查**，不要直接登录：
   ```bash
   autoflow check teleport
   autoflow check jms -p host=<别名>     # 不带 -p 时用默认别名
   ```
   已满足就直接告诉用户，不要重复登录：重复登录会在 Teleport 审计日志里多一条记录，也会多消耗一次 OTP。
   - 用户说「kubectl 连不上」，但 teleport 已满足：问题不在 MFA，而在 kubeconfig 选到了哪个集群。按下面「kubectl 经 Teleport」一节排查，不要重新登录。
2. **登录**：
   ```bash
   autoflow run teleport
   autoflow run jms -p host=<别名>
   ```
   - `jms` 的别名必须在配置的 `params.host.allow` 白名单里；guard `ssh_direct` 会拒绝经过 ProxyJump / ProxyCommand 的目标。要新增一台 JumpServer，就把别名加进白名单。不要绕过白名单和 guard。
   - 登录后在目标机上执行命令用普通的 `ssh <别名> <命令>`，它会复用主连接。命令本身仍要遵守用户的审批规则：只读命令可以直接执行，修改类命令要先问用户。
   - 用户想要一个自动过完 OTP 的交互式 shell：如果配置里有带 `handoff: true` 的 flow（如 `jms-shell`），让用户在自己的终端里运行 `autoflow run jms-shell`。Claude 的 Bash 工具没有终端，handoff 跑不起来。
3. **汇报**：
   - 说明结果和有效期，引用 autoflow 输出里的 `✅ check 通过` 行。
   - Teleport 还可以引用 `tsh status` 的 `Valid until`；JumpServer 可以引用 `ssh -O check <别名>` 的 `Master running`。

## 后台保持登录

想让 Teleport 或 JumpServer 的登录自动续期，不用每次手动登录，可以用 autoflow 的 keep（见 `autoflow` skill 的「会话保持」一节）。
- 先用 `autoflow status` 看是否已经在运行。
- 新增 keep 条目或安装 launchd，要先征得用户同意。
- Teleport 的 profile 还有效时，`tsh login` 不会重新认证（不问密码和 OTP），到期时间也不变，所以提前续期无效。keep 条目只配 `interval`（例如 `{flow: teleport, interval: 5m}`），会话过期、check 失败后再登录，最长中断约一个 `interval`。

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

## 用 autoflow otp 代替 cotp（可选）

autoflow 自带 OTP 账号管理（见 `autoflow` skill 的「OTP 账号」一节）。迁移方式：
1. `autoflow otp import-cotp --dry-run`：看会导入哪些账号、生成什么名字。
2. 用户批准后，执行 `autoflow otp import-cotp`。
3. 把 `~/.config/autoflow/10-mfa.yaml` 里的 `{cotp: {issuer: X}}` 改成 `{otp: {name: <名字>}}`，然后用 `autoflow secrets check` 和一次真实登录验证。

迁移后这一节下面的 cotp 操作就用不到了；cotp 库先保留，作为备份。

## 添加或更新 cotp 账号

只要会修改 cotp 库，都先把库备份到 scratchpad，并告诉用户备份路径。库文件是 `~/Library/Application Support/cotp/db.cotp`。

```bash
printf '%s\n%s\n' "$(security find-generic-password -s cotp-master -w)" '<BASE32 secret>' \
  | cotp --password-stdin add --issuer <Teleport 或 JumpServer> --label <用户名> --algorithm sha1 --digits 6 --period 30 --secret-stdin
```

- `--algorithm` 只接受小写：`sha1`、`sha256`、`sha512`、`md5`。写成 `SHA1` 会参数报错，退出码 2，库不会被修改。
- 用户如果给的是 `otpauth://` 链接，从里面取出 `secret`、`algorithm`、`digits`、`period` 作为参数。issuer 要和 autoflow 配置里 `cotp.issuer` 一致（目前是 `Teleport`、`JumpServer`），不用链接里的域名，否则按 issuer 找不到账号。
- 添加前先用 `extract` 确认账号不存在，避免重复添加。添加后执行 `autoflow secrets check teleport_otp jms_otp`，确认能取到 6 位验证码。
- 添加后要独立核对验证码：用 Python 标准库按 RFC 6238 算一次（HMAC-SHA1 + 动态截断），和 `cotp extract` 的结果比对。如果刚好跨过 30 秒边界导致不一致，重跑一次即可。
- Secret 出现在对话里，本身就是一次暴露。要提醒用户：介意的话可以在服务端重新绑定 MFA。

## cotp 行为要点（v1.11.1 源码核实）

- 主密码最少 8 位，不能取消。也没有环境变量或钥匙串集成，只能用全局参数 `--password-stdin`，而且要写在子命令前面。
- 首次初始化库时只能在终端里交互输入主密码，stdin 管道不起作用。遇到库不存在的情况，让用户自己在终端运行一次 `cotp`。
- `extract --issuer/--label` 是通配符匹配，不区分大小写，要整串对上：`Teleport` 匹配不到 `teleport.example.com`，要写 `teleport*`。返回第一个匹配到的账号，验证码打印到 stdout。

## 排障

| 现象 | 原因 / 处理 |
|---|---|
| `autoflow` 退出码 3（提示重复）或 4（命中 fail） | 密码或 OTP 不对，被要求重输或被拒绝。**不要重试**，否则可能锁号。先 `autoflow secrets check`，再比对本机时间，然后用上面的 RFC 6238 方法核对 cotp 里的 Secret |
| 退出码 124（超时） | Teleport：用 `curl -s https://<proxy>/webapi/ping` 检查 proxy 是否可达，不要用 `--insecure` 绕过证书校验。JumpServer：看 echo 出来的最后一个提示，是否有 flow 没覆盖的新提示 |
| `jms` 命中 fail `continue connecting` | 首次连接要确认 host key。让用户自己手动 ssh 一次，核对指纹后确认；不要自动回答 yes |
| `jms` 报参数不在允许列表 | 别名不在 `params.host.allow` 里。确认要连的确实是 JumpServer 后，再加进 `~/.config/autoflow/10-mfa.yaml` |
| guard `ssh_direct` 拒绝 | 该别名经过 ProxyJump / ProxyCommand。不要删掉 guard，先确认 ssh 配置是否符合预期 |
| `jms` 命中 fail `Select MFA Option` | 账号绑定了多种 MFA。先问用户用哪种，再把这条从 `fail` 移到 `answers`：`{expect: 'Select MFA Option', text: '<序号>'}`；或者让用户只保留 OTP |
| JumpServer 要求输入密码 | 用户公钥没在 JumpServer 上登记。可以登记公钥，也可以把密码存进钥匙串，再在 flow 里加一条 `password:` 应答 |
| 想确认确实走了 MFA，而不是复用了旧连接 | `ssh -O exit <别名>` 会断开主连接**及所有复用它的会话**，执行前先问用户；断开后再 `autoflow run jms`，输出里能看到 `[OTP Code]:` 和 `应答 secret jms_otp` |
| `tsh ssh` / `kubectl` 还要 OTP | 集群开了每个会话都要 MFA（per-session MFA）。`teleport` flow 只处理 `tsh login` 这一步，需要为具体命令另写 flow |
