---
name: remote-linux
description: 两套免费的远程 Linux（x86_64）环境，按需选用，不污染本机。Google Cloud Shell：需要原生 x86_64、一台完整干净的 Linux 机器（systemd、docker 本身、改系统配置）、跑来源不明的镜像 / 脚本、podman 的 amd64 模拟太慢或行为不一致时用，覆盖传文件、后台长任务、清理和「不创建任何付费 GCP 资源」的约束。OpenShift Dev Spaces（Eclipse Che，含红帽 Developer Sandbox）：连接和管理工作区时用，覆盖网页登录、在工作区里执行命令、传文件、转发端口、空闲 / 连续运行 / 账号有效期限制、调整 CPU / 内存 / 存储、启动停止、用 SSH 或 Remote Tunnels 接入本地 VS Code。凡是需要一台临时 Linux 机器，提到 Cloud Shell、gcloud cloud-shell、Dev Spaces、Eclipse Che、Developer Sandbox、oc login、DevWorkspace、devfile，或给出 devspaces.apps.*.openshiftapps.com 之类的工作区链接时都应使用。普通的构建镜像、试运行容器、在一次性容器里装包试验，用本机的 podman，见 container-image skill。
---

# 远程 Linux 环境

选好环境后，**先读对应的参考文件再动手**：登录、命令、限制和约束都在里面。

| | Google Cloud Shell（默认） | OpenShift Dev Spaces |
|---|---|---|
| 参考 | [references/cloud-shell.md](references/cloud-shell.md) | [references/devspaces.md](references/devspaces.md) |
| 是什么 | 一台 VM，有 root 和 docker | 集群里的一个 Pod，普通用户，不能装系统包 |
| 跑容器、构建镜像 | docker | 自带 podman 和 buildah（rootless），没有 docker |
| 怎么执行命令 | `${CLAUDE_SKILL_DIR}/scripts/cs.sh run '<命令>'` | `kubectl exec` |
| 规格 | 4 vCPU、16 GB 内存 | 默认 1 核、1280Mi，可以调大 |
| 持久存储 | `$HOME` 5 GB | `/home/user` 和 `/projects` 共 10Gi，可以扩 |
| 登录 | `gcloud auth login`，长期有效 | 网页授权，24 小时过期 |
| 会话限制 | 每周 50 小时；非交互会话 40 分钟 | IDE 里 30 分钟没有操作就停（`kubectl exec` 不算操作）；最多连续 12 小时；账号 30 天 |
| 修改类操作 | 测试操作可以直接执行 | 先批准 |

## 怎么选

- 默认用 Cloud Shell：要 docker 本身、整机 root、systemd，要改系统配置，或要跑来源不明的东西时，只能用它。
- 用户指定了 Dev Spaces、给了工作区链接，或要在 VS Code 里长期开发一个项目时，用 Dev Spaces。
- Cloud Shell 配额用完、连不上或太慢时，跑容器、构建镜像和普通命令都可以换到 Dev Spaces，换之前告诉用户。
- 把公开镜像同步到私有仓库不用自己写命令：用 `container-image` skill 的 `image-sync.sh`，`--via` 选环境。

## 共同约束

- 不存放凭据、token、公司内网地址或配置。任务确实要用、用户也同意时，只经标准输入或环境变量传入，不写持久磁盘、不进命令行参数。
- 不往外推送：未经用户同意，不 `docker push`、`git push`，也不发布任何东西。
- 不挖矿、不做网络扫描、不长期跑对外服务，也不伪造活动来绕过空闲限制。
