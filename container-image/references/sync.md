# 同步公开镜像到私有仓库

把 Docker Hub、ghcr.io 等公开镜像搬到阿里云 ACR 这类私有仓库时，用本 skill 的 `scripts/image-sync.sh`（完整路径见 SKILL.md）：在远程环境里用 skopeo 拉取和推送，镜像数据不经过本机，也不受本机到 Docker Hub 的网络影响；每 10 秒打印一次上传、下载速度和进度。

```bash
image-sync.sh docker.io/library/ubuntu:26.04 registry.cn-beijing.aliyuncs.com/gh-mirror/ubuntu:26.04
```

用 `--via` 选在哪里执行（两套环境见 `remote-linux` skill）：

| `--via` | 送过去的凭据 | 什么时候用 |
|---|---|---|
| `cloudshell`（默认） | 用户名和密码，登录会自动续期 | 默认；目标可以是任何支持 `skopeo login` 的私有仓库 |
| `devspaces` | 只能读写目标仓库的临时令牌，**10 分钟过期** 🔍 | Cloud Shell 用不了、太慢，或用户指定时；只支持阿里云，适合 7 GB 以内的镜像。工作区要在运行，启动工作区要先批准 |

- 两边都写全名 `<仓库地址>/<路径>:<tag>`。用户的阿里云镜像命名空间是 `registry.cn-beijing.aliyuncs.com/gh-mirror/`，没说目标时用 `gh-mirror/<镜像名>:<同样的 tag>`；没说 tag 时先查 `latest` 对应哪个版本，用具体的版本号。
- 这是写镜像仓库：源、目标、tag 用户已经说清楚就直接执行，否则先确认。目标 tag 已存在时，内容相同会跳过复制并正常退出；内容不同会拒绝（退出码 1）并给出两边的 digest，告诉用户，同意覆盖后才加 `--overwrite`。
- ❗ 凭据不落地：用户名和密码取自本机 `autoflow pass` 里 URL 等于目标仓库地址的条目（阿里云是 `aliyun-cr`），经标准输入送过去，不写磁盘；登录文件放在内存盘 `/dev/shm`，退出时删除。令牌在复制期间会出现在工作区容器的进程参数里。不要改成在远程环境里手动 `skopeo login`，那样登录会留在那边；也不要在对话里执行 `autoflow pass show`，它会把密码打印出来。
- 换新的目标仓库、或脚本报没有对应的密码（退出码 2）时，让用户自己在终端运行 `autoflow pass add <名字> --user <用户名> --url <仓库地址>`。
- 源镜像用匿名拉取，所以只适合公开镜像。公司内网仓库、需要登录的源从远程环境访问不到，按 SKILL.md 的「在仓库之间复制」在本机复制。
- 复制全部平台（`--all --preserve-digests`），完成后核对 digest。缺 skopeo 时用 apt 自动安装（Cloud Shell 的 VM 回收后下次重装）。
- 源镜像带有新版 BuildKit 的构建证明时（清单的配置类型是 `application/vnd.oci.empty.v1+json`），阿里云会以 `unknown manifest class` 拒绝整个镜像。脚本会自动去掉证明、只留平台镜像：平台镜像的 digest 不变，索引的 digest 和源不同。
- 中途失败可以直接重跑，已传完的层会跳过。要几分钟以上的放后台运行，并把输出写进日志。
- 登录被拒绝时只试一次就停（退出码 4），不要反复重试，让用户核对 `autoflow pass` 里的密码。
- 实测 🔍（Docker Hub → 阿里云北京）：Dev Spaces 上 `pytorch/pytorch:2.16.0-cuda13.5-cudnn9-runtime` 共 3.53 GB，195 秒，平均上传 18 MB/s；多层并行时最高 45 MB/s，只剩一个 2.3 GB 的大层时稳定在 13 MB/s，总时间主要取决于最大的那一层。
- Cloud Shell 的速度不稳定，可能和分到哪个地区的机器有关：有一次在美国，上传到阿里云北京只有约 40 KB/s，9 MB 的镜像传了近 4 分钟 🔍；另一次 `ubuntu:26.04`（12 个清单）约 40 秒。开始后先看前几行速度，明显太慢就停下，7 GB 以内的改用 `--via devspaces`。
- 📝 未验证：10 GB 以上的镜像；Cloud Shell 非交互会话 40 分钟的上限会不会打断长时间复制。

## 本机拉不到镜像时，经它中转

本机拉公开镜像（`podman pull` / `podman build` 的 `FROM` / `skopeo copy`）遇到超时、连接被拒、TLS 握手失败、Docker Hub 限流（`toomanyrequests`），或慢到不可用时，优先考虑这个办法，不要反复重试，也不要去找来源不明的镜像站：

```bash
image-sync.sh docker.io/library/ubuntu:26.04 registry.cn-beijing.aliyuncs.com/gh-mirror/ubuntu:26.04
podman pull registry.cn-beijing.aliyuncs.com/gh-mirror/ubuntu:26.04
podman tag registry.cn-beijing.aliyuncs.com/gh-mirror/ubuntu:26.04 docker.io/library/ubuntu:26.04   # 可选：让 Dockerfile、清单里的原名直接可用
```

- 先看报错：`manifest unknown`、没有对应平台、`unauthorized` 是镜像名、架构或权限的问题，中转也解决不了，按 SKILL.md 的「排障」处理。
- 中转前先告诉用户一声：会在 `gh-mirror` 里新增哪个镜像和 tag。只新增、不覆盖；被拒绝说明已有同名但内容不同的 tag，按上面的规则问用户。
- `gh-mirror` 下只用一层名字。不同来源会重名时带上组织名，例如 `docker.io/bitnami/redis` 写成 `gh-mirror/bitnami-redis`。
- 重新打原名的 tag 前，先用 `podman images` 看本机有没有同名镜像，有就不要覆盖。
- 实测 `gh-mirror/ubuntu` 不登录就能拉（1.5 秒）。新建的仓库在阿里云上可能是私有的，拉取报 `unauthorized` 时，让用户在终端 `podman login registry.cn-beijing.aliyuncs.com`，或在阿里云控制台把它设为公开。
- 集群节点拉不到公开镜像时也可以这样中转，但改工作负载的 `image:` 是集群变更，按规则先批准。
