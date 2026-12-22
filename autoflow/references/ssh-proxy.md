# ssh ProxyCommand（autoflow proxy）

- 用途：让 ssh / scp / rsync / git / VS Code Remote-SSH 经过需要密码 + OTP 的堡垒机时自动完成登录。`~/.ssh/config` 里写 `ProxyCommand autoflow proxy <flow> -p target=%h:%p`，flow 的最后一步是 `interact: {run: [ssh, <堡垒机>, -W, "{{.params.target}}"], proxy: true, echo: false}`。模板见 autoflow 仓库的 `examples/ssh-proxycommand.yaml`。
- 堡垒机必须支持 `-W`（direct-tcpip 转发）。先让用户手动执行 `ssh <堡垒机> -W <目标>:22` 确认：能看到 `SSH-2.0-...` banner 就说明支持。不支持的堡垒机（只给交互菜单的那种）用不了 proxy，改用 handoff。
- flow 里加 `guards: [{ssh_direct: <堡垒机>}]`：确保密码只发给直连的堡垒机，也能防止 `Host` 通配同时匹配到堡垒机、导致 ssh 递归调用 autoflow。
- 建议在堡垒机的 Host 段加 `ControlMaster auto` / `ControlPath` / `ControlPersist 10m`，后续连接复用登录，不再消耗 OTP。
- 调试：`autoflow proxy <flow> -p target=x:22 --dry-run` 看计划；`ssh -o ProxyCommand='autoflow proxy <flow> -v -p target=%h:%p' <host>` 在 stderr 看实时日志。不加 `-v` 时只有失败才输出。
- 修改 `~/.ssh/config` 属于本地 SSH 配置变更：先把要加的 Host 段完整给用户看，等用户批准后再写入。
- 并发连接会按 flow 逐个登录；跨进程 OTP 账本（状态目录 `~/.local/state/autoflow` 里的 `otp-ledger.json`，目录可用 `--state-dir` 指定）保证不会重复发送同一个验证码，第二个连接可能要等下一个验证码周期（最多约 30 秒）。
- OTP 账号启用了主密钥时，proxy 会在登录前取密钥；ssh 是从终端启动的话会在终端上提示输入。没有终端的场合（VS Code Remote-SSH）需要用户配置 `AUTOFLOW_OTP_KEY_FILE` 或 `otp_key`，见 [secrets.md](secrets.md) 的「OTP 主密钥」。
