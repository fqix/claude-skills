# Alfred workflow（macOS）

- 仓库的 `contrib/alfred` 是一个 Alfred workflow（需要 Powerpack）。每个 Release 都带 `autoflow.alfredworkflow`（`https://github.com/fqix/autoflow/releases/latest/download/autoflow.alfredworkflow`，校验和在 `checksums.txt`）；也可以在 macOS 上的仓库克隆里 `contrib/alfred/build.sh [版本]` 生成 `dist/autoflow.alfredworkflow`。`open` 它，用户在 Alfred 的导入窗口里点 Import。同一个 bundle id 重新导入就是更新。
- 关键字：`af <flow>` 执行 flow（带 check 的：⌘ 只跑 check，⌥ 加 `--force`）；`otp <名字>` 复制验证码（剩余不足 5 秒时等下一个），⌃ 删除，`otp add <名字>` 从屏幕 / 剪贴板二维码或对话框里的 seed 添加；`pw <名字>` 复制 `autoflow pass` 的密码，⌃ 删除，⇧ 复制用户名，⌘ 打开 URL（只认 http(s)），⌥ 换成新生成的密码（先确认，保留用户名和 URL）。`pw add <名字> [user] [URL]` 输入或生成，也能取剪贴板上的密码（一行，存好后清空剪贴板）。KeePass 里的密码不在 `pw` 里列出。
- 复制的验证码和密码标记为 concealed / transient（剪贴板历史跳过），30 秒后清空；对话框输入的秘密经 stdin 交给 autoflow。结果由脚本用 osascript 发通知，macOS 里显示为「脚本编辑器」：Alfred 自己的 Post Notification 在本机（macOS 27）执行了却到不了通知中心。flow 输出在 `~/Library/Logs/autoflow-alfred.log`。
- Alfred 里没有终端也不读 shell 配置：`autoflow` 在 `~/.local/bin`、`~/go/bin`、Homebrew 目录里找；`AUTOFLOW_*` 变量要设成 workflow 的环境变量；主密钥和 KeePass 口令必须来自 `otp_key` / `keepass.key`；带 `handoff` 或参数没有默认值的 flow 只能在终端跑。
- 编辑器里的结构：每个动作是一个 Arg and Vars 对象（设 `af_action`），修饰键标在通往它的连线上；`otp add` / `pw add` 是单独的关键字，后接按 `af_method` 分支的 Conditional；每组只有一个 Run Script：`./af.sh "$af_action" "$1"`。要改某个键，改连线上的修饰键。
- 用户说 Alfred 里某个操作没反应时：先看 Alfred workflow 调试器（虫子图标）里 Run Script 的输出，再看上面的日志；通知不出现先查系统设置里「脚本编辑器」的通知开关。
