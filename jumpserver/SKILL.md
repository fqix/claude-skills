---
name: jumpserver
description: 用 autoflow 自动完成 JumpServer（SSH 2222 / koko）的 MFA 登录：建立 ControlMaster 主连接并自动回答 OTP，之后到同一别名的 ssh 都复用这条连接，底层通过 autoflow 的 jms flow 执行。遇到这些情况都应使用：需要 ssh 到 jumpserver 或 jms-* 主机、ssh 卡在 "[OTP Code]:" / "Please Enter MFA Code"、要在 JumpServer 后面的机器上执行命令、要添加、更换或核对 JumpServer 的 OTP 账号、排查 JumpServer 自动登录失败。Teleport 的登录用 teleport skill。
---

# JumpServer 自动 MFA 登录

登录过程由 [autoflow](https://github.com/fqix/autoflow) 执行，配置在 `~/.config/autoflow/10-mfa.yaml` 的 `jms` flow：运行 `ssh -fN` 建立 ControlMaster 主连接，自动回答 `[OTP Code]:`。之后到同一别名的 ssh 都复用这条连接，不再问 MFA。

## 流程

**要在目标机上执行命令**时一步完成：主连接还在就直接执行，断了才先登录，不会重复登录。

```bash
autoflow exec jms -p host=<别名> -- ssh <别名> <命令>
```

`exec` 只负责登录，远程的修改类命令照样先批准。

**只要登录，或只看状态**时：

1. **先检查**，不要直接登录：
   ```bash
   autoflow check jms -p host=<别名>     # 不带 -p 时用默认别名
   ```
   已满足（主连接还在）就直接用，不要重复登录：重复登录会多消耗一次 OTP。
2. **登录**（先按下面「秘密」确认读得到）：
   ```bash
   autoflow run jms -p host=<别名>
   ```
   - 别名必须在配置的 `params.host.allow` 白名单里；guard `ssh_direct` 会拒绝经过 ProxyJump / ProxyCommand 的目标。要新增一台 JumpServer，就把别名加进白名单。不要绕过白名单和 guard。
   - 登录后在目标机上执行命令用普通的 `ssh <别名> <命令>`，它会复用主连接。命令本身仍要遵守用户的审批规则：只读命令可以直接执行，修改类命令要先问用户。
   - 用户想要一个自动过完 OTP 的交互式 shell：如果配置里有带 `handoff: true` 的 flow（如 `jms-shell`），让用户在自己的终端里运行 `autoflow run jms-shell`。Claude 的 Bash 工具没有终端，handoff 跑不起来。
3. **汇报**：说明结果，引用 autoflow 输出里的 `✅ check passed` 或 `✅ ... is satisfied` 行，以及 `ssh -O check <别名>` 的 `Master running`。

没有后台自动续期：主连接断开后用 `exec`，或按上面的流程 `check` → `run` 重新登录即可，不要为此另找后台方案。

## 秘密

秘密在 KeePass 数据库的 `jumpserver` 条目里：只有 `otp` 字段，是 TOTP 种子（配置里的 `jms_otp`）。autoflow 只在应答那一刻取值并写进 pty，输出里屏蔽成 `******`。不要 echo 或打印这些值，不要读钥匙串里的数据库口令，也不要让用户把密码或种子贴进对话。

登录前确认秘密读得到（只显示长度）：`autoflow secrets check jms_otp`。全部 ✅ 再登录；报错时什么都还没发送，按 `autoflow` skill 的 `references/keepass.md` 的报错对照处理，不要重试，也不要绕过。

更换密码或 OTP 种子也按那个文件的「更换登录的密码和 OTP 种子」做，会改写库里唯一的副本，要先给用户看命令、等批准。

## 排障

| 现象 | 原因 / 处理 |
|---|---|
| `autoflow` 退出码 3（提示重复）或 4（命中 fail） | OTP 不对，被要求重输或被拒绝。**不要重试**，否则可能锁号。按 `autoflow` skill 的 `references/keepass.md` 的「登录被拒绝时怎么查」处理 |
| 退出码 124（超时） | 看 echo 出来的最后一个提示，是否有 flow 没覆盖的新提示 |
| 命中 fail `continue connecting` | 首次连接要确认 host key。让用户自己手动 ssh 一次，核对指纹后确认；不要自动回答 yes |
| 报参数不在允许列表 | 别名不在 `params.host.allow` 里。确认要连的确实是 JumpServer 后，再加进 `~/.config/autoflow/10-mfa.yaml` |
| guard `ssh_direct` 拒绝 | 该别名经过 ProxyJump / ProxyCommand。不要删掉 guard，先确认 ssh 配置是否符合预期 |
| 命中 fail `Select MFA Option` | 账号绑定了多种 MFA。先问用户用哪种，再把这条从 `fail` 移到 `answers`：`{expect: 'Select MFA Option', text: '<序号>'}`；或者让用户只保留 OTP |
| JumpServer 要求输入密码 | 用户公钥没在 JumpServer 上登记。可以登记公钥，也可以让用户在自己的终端运行 `autoflow keepass set jumpserver --force` 把密码写进条目的 Password（`otp` 字段保留），再在配置里加 `jms_pw: {keepass: {entry: jumpserver}}` 和一条 `password:` 应答 |
| 想确认确实走了 MFA，而不是复用了旧连接 | `ssh -O exit <别名>` 会断开主连接**及所有复用它的会话**，执行前先问用户；断开后再 `autoflow run jms`，输出里能看到 `[OTP Code]:` 和 `answered secret jms_otp` |
