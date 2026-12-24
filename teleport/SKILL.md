---
name: teleport
description: 用 autoflow 自动完成 Teleport（tsh login）的 MFA 登录，并排查 kubectl 经 Teleport 访问集群的问题，底层通过 autoflow 的 teleport flow 执行。遇到这些情况都应使用：tsh 报 "Active profile expired" 或证书过期、kubectl / tsh ssh 因 Teleport 登录失效报错、要登录或重新登录 Teleport、kubectl 连不上经 Teleport 访问的集群、要添加、更换或核对 Teleport 的 OTP 账号、排查 Teleport 自动登录失败。JumpServer 的登录用 jumpserver skill。
---

# Teleport 自动 MFA 登录

登录过程由 [autoflow](https://github.com/fqix/autoflow) 执行，配置在 `~/.config/autoflow/10-mfa.yaml` 的 `teleport` flow：运行 `tsh login --mfa-mode=otp`，自动回答密码和 OTP。

## 流程

**登录后要执行命令**（`kubectl`、`tsh` 等）时一步完成：登录有效就直接执行，失效才先登录，不会重复登录。

```bash
autoflow exec teleport -- kubectl --kubeconfig <文件> get pods -n <ns>
```

`exec` 只负责登录，不会选集群，kubeconfig 仍按下面「kubectl 经 Teleport」一节指定；修改类命令照样先批准。

**只要登录，或只看状态**时：

1. **先检查**，不要直接登录：
   ```bash
   autoflow check teleport
   ```
   已满足就直接告诉用户，不要重复登录：重复登录会在 Teleport 审计日志里多一条记录，也会多消耗一次 OTP。check 配了 `expires`，输出里会带到期时间，汇报时引用。
   - 用户说「kubectl 连不上」，但 teleport 已满足：问题不在 MFA，而在 kubeconfig 选到了哪个集群。按下面「kubectl 经 Teleport」一节排查，不要重新登录。
2. **登录**（先按下面「秘密」确认读得到）：
   ```bash
   autoflow run teleport
   ```
3. **汇报**：说明结果和有效期，引用 autoflow 输出里的 `✅ check passed` 或 `✅ ... is satisfied` 行，以及 `tsh status` 的 `Valid until`。

没有后台自动续期：会话过期后用 `exec`，或按上面的流程 `check` → `run` 重新登录即可，不要为此另找后台方案。

## 秘密

秘密在 KeePass 数据库的 `teleport` 条目里：Password 是 Teleport 密码（配置里的 `teleport_pw`），`otp` 字段是 TOTP 种子（`teleport_otp`）。autoflow 只在应答那一刻取值并写进 pty，输出里屏蔽成 `******`。不要 echo 或打印这些值，不要读钥匙串里的数据库口令，也不要让用户把密码或种子贴进对话。

登录前确认秘密读得到（只显示长度）：`autoflow secrets check teleport_pw teleport_otp`。全部 ✅ 再登录；报错时什么都还没发送，按 `autoflow` skill 的 `references/keepass.md` 的报错对照处理，不要重试，也不要绕过。

更换密码或 OTP 种子也按那个文件的「更换登录的密码和 OTP 种子」做，会改写库里唯一的副本，要先给用户看命令、等批准。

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

## 排障

| 现象 | 原因 / 处理 |
|---|---|
| `autoflow` 退出码 3（提示重复）或 4（命中 fail） | 密码或 OTP 不对，被要求重输或被拒绝。**不要重试**，否则可能锁号。按 `autoflow` skill 的 `references/keepass.md` 的「登录被拒绝时怎么查」处理 |
| 退出码 124（超时） | 用 `curl -s https://<proxy>/webapi/ping` 检查 proxy 是否可达，不要用 `--insecure` 绕过证书校验 |
| `tsh ssh` / `kubectl` 还要 OTP | 集群开了每个会话都要 MFA（per-session MFA）。`teleport` flow 只处理 `tsh login` 这一步，需要为具体命令另写 flow |
