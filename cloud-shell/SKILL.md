---
name: cloud-shell
description: 把需要原生 x86_64、一台完整干净的 Linux 机器（systemd、docker 本身、改系统配置）或要跑来源不明的镜像 / 脚本的测试放到免费的 Google Cloud Shell（Ubuntu amd64，自带 docker）里执行，不污染本机。凡是 podman 的 amd64 模拟太慢或行为不一致、要在干净 Linux（amd64）上复现问题、验证会改系统的安装脚本、需要一台临时 Linux 机器，或用户提到 Cloud Shell / gcloud cloud-shell 时都应使用。也覆盖往 Cloud Shell 传文件、后台长任务、清理，以及「不创建任何付费 GCP 资源」的约束。普通的构建镜像、试运行容器、在一次性容器里装包试验，用本机的 podman，见 container-image skill。
---

# Google Cloud Shell 测试环境

Cloud Shell 是 Google 免费提供的临时 Linux VM（实测 Ubuntu 24.04，x86_64）。实测规格是 4 vCPU、16 GB 内存，自带 docker、tmux、git、go、python3、kubectl、helm，没有 kind。适合跑一次性测试，跑完即丢。

脚本：`~/.claude/skills/cloud-shell/scripts/cs.sh`（下文简称 `cs.sh`），`cs.sh help` 查看用法。

| 子命令 | 作用 |
|---|---|
| `check` | 自检：本机 gcloud、远端规格、`$HOME` 用量、docker、工具、后台任务数 |
| `run '<命令>'` | 前台执行，实时输出，**退出码与远端一致**。远端 stderr 合并进 stdout；没有 TTY，stdin 为空，不能用 `-it` 或交互提示；不要在里面 `&` 留后台进程（ssh 会一直等它退出），要后台跑就用 `bg` |
| `run --env A,B '<命令>'` | 同上，并把本机环境变量 A、B 带过去：走 ssh 的标准输入，不进命令行、不写磁盘。必须带凭据时只用这种方式 |
| `push <本地> [远端目录]` / `pull <远端> [本地目录]` | 传文件或目录（递归），结果总是 `<目录>/<名字>`，目录不存在会自动创建；远端相对路径以 `~` 为根，不能含空白或引号 |
| `bg <名字> '<命令>'` | tmux 后台执行，日志 `~/.cs-jobs/<名字>.log`；名字只能用字母、数字、`_`、`-` |
| `status [名字]` / `logs <名字> [行数]` / `stop <名字>` | 查看后台任务状态、日志尾部，结束任务；`stop` 不会停掉任务启动的容器，会列出仍在运行的容器，按需 `docker stop` |
| `clean` | 删除**整台 VM** 上已停止的容器和悬空镜像，以及已结束任务的记录 |

不要直接调用 `gcloud cloud-shell ssh`，原因有两个：
- 它不传递远端退出码，总是返回 0。
- 非交互执行时不加载 login profile，`go` 等工具不在 PATH 里。

`cs.sh` 处理了这两点，还会过滤隧道噪音行。

## 流程

1. **自检**：先执行 `cs.sh check`。如果提示 gcloud 未登录，或者本机还没有 `~/.ssh/google_compute_engine`（首次连接会生成密钥并写 known_hosts），停下来告诉用户，不要自己处理。
2. **传代码**：
   - 小文件直接 `cs.sh push`。
   - Git 仓库建议先在本机打包，再 push 到远端解包，避免把 `.git`、`node_modules`、构建产物整个传过去：`git archive --format=tar.gz -o <scratchpad>/src.tgz HEAD`。
   - 不要传 `.env`、kubeconfig、密钥等凭据文件。
3. **执行**：
   - 预计 2 分钟内结束的用 `cs.sh run`。每次调用要建一次隧道，大约 5～10 秒，所以相关命令尽量合并成一次 `run`。
   - 更长的用 `cs.sh bg`，再定期 `cs.sh status` 和 `cs.sh logs` 汇报进度。
   - 命令本身要持续输出进度，例如 `docker build --progress=plain`，并遵守全局 CLAUDE.md 的进度输出约定。
4. **取结果**：用 `cs.sh pull` 把日志或产物取回本机 scratchpad。
5. **清理**：
   - 执行 `cs.sh clean`。
   - 自己建的测试目录（如 `~/cs-test`）用完删掉。
   - 不要动 `$HOME` 下与本次测试无关的文件。

Cloud Shell 里的测试操作可以直接执行，不需要按「SSH 与远程主机」的规则申请批准，例如 docker、写临时文件、在 `$HOME` 下安装工具。它是用户专门指定的一次性测试机。

## 硬性约束

- **不创建任何付费资源**：
  - 不执行任何 `gcloud ... create|deploy|enable`，例如 compute、container（GKE）、run、functions、sql、`services enable`。
  - 不建 GCS bucket 或 Artifact Registry 仓库，不往 GCR / AR 推镜像。
  - 不创建项目，不动 billing。
  - 确实需要时，先说明用途和可能的费用，等用户批准。
- **不加 `--authorize-session`**：不把本机的 gcloud 凭据带进 Cloud Shell，这样里面的 gcloud 本来就无权操作项目。`cs.sh` 从不传这个参数。
- **不往外推送**：未经用户同意，不 `docker push`、`git push`，也不发布任何东西。
- **不违反 Cloud Shell 条款**：不挖矿，不做网络扫描（违反会导致账号的 Cloud Shell 被禁用），不长期跑对外服务。
- **不存放凭据**：不往 Cloud Shell 放凭据、token、公司内网地址或配置。`$HOME` 会持久保存。
  - 任务确实要用凭据、用户也同意时，用 `cs.sh run --env` 以环境变量传入，不写磁盘；工具自己要写登录文件的，指到内存盘 `/dev/shm`，并用 `trap` 在退出时删除。同步镜像到私有仓库已经按这个做好了，见 `container-image` skill 的 `image-sync.sh`。

## 限制（据官方 quotas-limits / how-cloud-shell-works 文档）

| 项 | 说明 |
|---|---|
| 周配额 | 默认每周 50 小时，用完就退出，不长时间挂着 |
| 非交互会话 | 40 分钟后自动结束，单次会话最长 12 小时；VM 空闲后会被回收 |
| 持久化 | 只有 `$HOME`（5 GB）持久，`$HOME` 以外的改动（apt 装的包、docker 镜像等）在 VM 回收后丢失；120 天不用会删除 `$HOME` |
| 架构 | x86_64；需要 arm64 镜像时先确认 buildx / binfmt 是否可用，不确定就告诉用户 |

📝 未验证：VM 被回收时 tmux 后台任务是否还在跑。如果 `status` 显示 `❓ 已不在运行且无退出码`，说明 VM 被回收过，任务要重跑。后台任务尽量控制在 30 分钟内。

## 排障

| 现象 | 处理 |
|---|---|
| `cs.sh` 返回 255 并提示 ssh 失败 | 网络问题、`gcloud auth login` 过期或周配额用完；先 `cs.sh check`，登录类问题让用户处理 |
| 命令找不到 | 先 `cs.sh run 'command -v <工具>'`；缺的工具装到 `$HOME`（如 `go install`、`pip install --user`），不要用 sudo apt（VM 回收后丢失） |
| `$HOME` 空间不足 | `cs.sh run 'du -sh ~/* ~/.cache 2>/dev/null \| sort -h \| tail'`，清理本次测试产物；不要删与测试无关的文件 |
| docker 拉镜像慢或失败 | 先确认镜像名和 tag 是否存在；Cloud Shell 出口在海外，通常不需要镜像加速 |
