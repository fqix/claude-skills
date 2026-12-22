---
name: container-image
description: 查看、复制、同步、离线搬运和构建容器镜像（Docker / OCI），以及把镜像送进 containerd、kind 或 Kubernetes 节点：用 skopeo 不拉取就查看镜像（有哪些 tag、digest、支持哪些平台、多大、入口和用户）、在仓库之间复制或批量同步（skopeo copy / sync，多架构、保持 digest）、把公开镜像经 Google Cloud Shell 同步到阿里云 ACR 等私有仓库、本机拉不动镜像时经它中转、导出成 tar 带进离线环境、登录私有仓库；用 podman 构建（多架构清单列表）、在本机试运行容器和 Dockerfile 写法；用 ctr / crictl / nerdctl / kind load 导入镜像；排查 ImagePullBackOff、manifest unknown、no matching manifest、exec format error、unauthorized、x509、toomanyrequests。凡是提到镜像、image、tag、digest、manifest、多架构、镜像仓库（Harbor、ghcr、registry）、skopeo、crane、podman、docker pull / push / save / load / build / run、镜像同步 / 迁移 / 离线包、Pod 拉不到镜像、要在本机跑一个容器试试，或想确认某个镜像有没有 arm64、有多大、是不是同一个版本，都应使用，即使用户没有说出具体工具。
---

# 容器镜像

本机（macOS arm64）实测装了 `skopeo`、`kind` 和 `podman`，没有 docker、crane、ctr、crictl、nerdctl。所以：

- 查看、复制、同步、导出镜像用 skopeo，它不需要守护进程，也不需要先把镜像拉到本地。
- 构建镜像、在本机跑容器用 podman（见「构建和试运行」），不在本机装 docker。别人给的 `docker build / run / push / save` 命令换成同名的 `podman` 子命令，参数基本相同；`podman build` 没有 `--progress`，照搬时去掉。
- 用某个工具前先 `command -v <工具>` 确认它在不在；机器上的工具可能已经和这里写的不一样。
- 别人给的命令用的是 crane 时不用为此装它，换成 skopeo 的等价写法：`crane ls` → `skopeo list-tags`，`crane manifest` → `skopeo inspect --raw`，`crane digest` → `skopeo inspect --raw … | skopeo manifest-digest /dev/stdin`，`crane config` → `skopeo inspect --config`，`crane copy` → `skopeo copy --all --preserve-digests`。
- 下面 skopeo 的命令在 skopeo 1.25.2 上、podman 的命令在 podman 6.2.1 上实测过，kind 0.33.0 实测过 `kind create cluster` 和不带 `--name` 的 `kind load image-archive`；ctr、crictl、nerdctl 的命令和 kind 的其他选项在本机没有实测，执行前先看 `<工具> <子命令> --help` 核对参数。

## 先分清是读还是写

| 类型 | 例子 | 怎么做 |
|---|---|---|
| 只读 | `skopeo inspect` / `list-tags` / `manifest-digest`、`crictl images`、`kubectl describe pod` | 直接执行 |
| 下载到本机 | `skopeo copy docker://… docker-archive:…`、`podman pull` | 先算出大小（见「查看镜像」），告诉用户大小和存放位置；推理 / 训练镜像常常十几 GB，先问再下 |
| 本机构建、试运行 | `podman build`、`podman run --rm` | 直接执行，规则见「构建和试运行」 |
| 写镜像仓库 | `skopeo copy` / `sync` 的目标是 `docker://…`、`podman push` / `podman manifest push`、给已有 tag 重新指向 | 先给用户看完整命令、源和目标，等批准。例外：用 `image-sync.sh` 往 `gh-mirror` 新增公开镜像，说一声就可以执行（见「经 Cloud Shell 同步公开镜像到私有仓库」）。覆盖已有 tag 会改变所有引用它的部署，要特别说明 |
| 删除 | `skopeo delete docker://…`、在仓库里删 tag / 版本 | 必须先问；说明删的是哪个 digest、哪些 tag 指向它、能不能恢复 |
| 改节点或集群 | 在节点上 `ctr images import`、建 `imagePullSecrets` | kind 集群可以直接做；其他集群和通过 ssh 改远程节点，按全局规则先批准 |

凭据不经过对话，也不写进命令行参数：见「登录私有仓库」。

## 镜像名、tag 和 digest

- 完整名字是 `<仓库地址>/<路径>:<tag>` 或 `<仓库地址>/<路径>@sha256:<digest>`。`nginx` 是 `docker.io/library/nginx:latest` 的简写；skopeo 的 `docker://` 和 containerd（`ctr`、`crictl`）都要写全名。
- tag 可以被重新指向，digest 不会变。要确认「是不是同一个镜像」比的是 digest，不是 tag；部署清单里要可复现就写 `@sha256:…`。
- 多架构镜像的 tag 指向一个清单列表（manifest list / OCI index），列表里每个平台各有一个自己的清单和 digest。所以同一个 tag 有两层 digest：列表的，和某个平台的。比较时要比同一层。

## 查看镜像（不拉取）

```bash
skopeo list-tags docker://registry.k8s.io/pause                      # 有哪些 tag
skopeo inspect --raw docker://<镜像> | skopeo manifest-digest /dev/stdin   # tag 当前指向的 digest（列表那一层）
skopeo inspect --raw docker://<镜像> \
  | jq -r '.manifests[]? | "\(.platform.os)/\(.platform.architecture)\(if .platform.variant then "/"+.platform.variant else "" end)  \(.digest)"'   # 支持哪些平台；没有输出说明是单架构镜像
skopeo inspect --override-os linux --override-arch amd64 docker://<镜像> \
  | jq -r '"created=\(.Created) arch=\(.Architecture) 压缩后大小=\([.LayersData[].Size] | add) 字节"'
skopeo inspect --override-os linux --override-arch amd64 --config docker://<镜像> \
  | jq '.config | {User, Entrypoint, Cmd, Env, ExposedPorts, Labels}'   # 以什么用户、什么入口运行
```

- ❗ 在 macOS 上，`skopeo inspect`（不带 `--raw`）和 `skopeo copy`（不带 `--all`）会先在清单列表里找本机平台 `darwin/arm64`，绝大多数镜像没有，于是报 `no image found in manifest list for architecture "arm64", variant "v8", OS "darwin"`。这不代表镜像有问题：加 `--override-os linux --override-arch <amd64|arm64>` 指定要看的平台，或者用 `--raw` 直接读清单。
- `skopeo inspect --format '{{.Digest}}'` 给出的是 tag 指向的那一层（多架构时是列表的 digest），加了 `--override-arch` 也一样。要某个平台自己的 digest，从上面列平台的输出里取。
- 大小是各层压缩后的总和，也就是要下载的量；解压后占的磁盘通常是它的 2～3 倍，给节点预留空间时按解压后估。
- 想知道镜像里装了什么版本（CUDA、Python、框架），先看 `Labels` 和 `Env`，很多镜像把版本写在这里；这些都没有时才需要真的拉下来运行查看。

## 在仓库之间复制

```bash
skopeo copy --all --preserve-digests --retry-times 3 docker://<源>/<路径>:<tag> docker://<目标>/<路径>:<tag>
```

- `--all` 复制清单列表和它的全部平台。不加时只复制「当前平台」那一个：在 amd64 机器上，目标仓库的 tag 会变成只有 amd64 的单架构镜像，arm64 节点之后就拉不到；在 macOS 上则直接报上面那个 darwin 的错。只想要部分平台时用 `--multi-arch linux/amd64,linux/arm64`（还可以取 `system`、`all`、`index-only`），或用 `--override-os` / `--override-arch` 只取一个。
- `--preserve-digests` 保证清单原样到达，不能原样时报错而不是悄悄改写。有了它，复制后两边的 digest 应该相同，可以用来验证：
  ```bash
  for ref in <源>/<路径>:<tag> <目标>/<路径>:<tag>; do skopeo inspect --raw "docker://$ref" | skopeo manifest-digest /dev/stdin; done
  ```
- 两边的登录不在同一个凭据文件里时，用 `--src-authfile` 和 `--dest-authfile` 分别指定（`skopeo sync` 也有这两个选项）。
- 写目标仓库前要用户批准（见上表）。目标 tag 已存在时，先把它现在的 digest 记下来告诉用户，这样覆盖后还能说清原来是什么。
- 证书报错时不要顺手加 `--src-tls-verify=false` / `--dest-tls-verify=false`。只有用户确认那是自己内网、本来就没有可信证书的仓库时才用；有私有 CA 的话用 `--src-cert-dir` / `--dest-cert-dir`。

批量同步一个仓库路径下的全部 tag，或一份清单：

```bash
skopeo sync --src docker --dest docker --all --preserve-digests --dry-run <源>/<路径> <目标>/<命名空间>   # 先看会复制什么
```

- 目标是「源路径的最后一段」拼在 `<目标>/<命名空间>` 后面；加 `--scoped` 则把完整源路径作为前缀，避免不同来源的同名镜像互相覆盖。
- 只要一部分 tag 时用 `--src yaml`，文件里可以按列表、正则（`images-by-tag-regex`）或语义化版本（`images-by-semver`）选，格式见 `man skopeo-sync` 的「YAML file content」。手册的例子把用户名密码写在 YAML 里，不要照做：凭据走 `skopeo login`。
- 同步是批量写仓库：`--dry-run` 的输出连同目标一起给用户确认后再去掉 `--dry-run`。要对一组镜像并发复制并逐个核对 digest，可以用 autoflow 仓库的 `examples/skopeo.yaml`（见 `autoflow` skill）。

## 经 Cloud Shell 同步公开镜像到私有仓库

把 Docker Hub、ghcr.io 等公开镜像搬到阿里云 ACR 这类私有仓库时，用 `~/.claude/skills/container-image/scripts/image-sync.sh`：由 Cloud Shell 里的 autoflow 驱动 skopeo 拉取和推送，镜像数据不经过本机，也不受本机到 Docker Hub 的网络影响。

```bash
image-sync.sh docker.io/library/ubuntu:26.04 registry.cn-beijing.aliyuncs.com/gh-mirror/ubuntu:26.04
```

- 两边都写全名 `<仓库地址>/<路径>:<tag>`。用户的阿里云镜像命名空间是 `registry.cn-beijing.aliyuncs.com/gh-mirror/`，没说目标时用 `gh-mirror/<镜像名>:<同样的 tag>`；没说 tag 时先查 `latest` 对应哪个版本，用具体的版本号。
- 这是写镜像仓库：源、目标、tag 用户已经说清楚就直接执行，否则先确认。目标 tag 已存在时，内容相同会跳过复制并正常退出；内容不同会拒绝（退出码 1）并给出两边的 digest，告诉用户，同意覆盖后才加 `--overwrite`。
- ❗ 凭据不落地：用户名和密码取自本机 `autoflow pass` 里 URL 等于目标仓库地址的条目（阿里云是 `aliyun-cr`），经 `cs.sh run --env` 作为环境变量送进 Cloud Shell，不写磁盘、不进命令行参数；skopeo 的登录文件放在内存盘 `/dev/shm`，退出时删除。不要改成在 Cloud Shell 里手动 `skopeo login`，那样登录会留在那边；也不要在对话里执行 `autoflow pass show`，它会把密码打印出来。
- 换新的目标仓库、或脚本报没有对应的密码（退出码 2）时，让用户自己在终端运行 `autoflow pass add <名字> --user <用户名> --url <仓库地址>`。
- 源镜像用匿名拉取，所以只适合公开镜像。公司内网仓库、需要登录的源从 Cloud Shell 访问不到，按上一节在本机复制。
- flow 在 `scripts/image-sync.yaml`：登录、检查目标 tag、复制全部平台（`--all --preserve-digests`）、核对 digest。缺 autoflow 或 skopeo 时会自动安装：autoflow 装在 `$HOME`，会保留；skopeo 用 apt 装，VM 回收后下次重装。
- 登录被拒绝时只试一次就停（退出码 4），不要反复重试，让用户核对 `autoflow pass` 里的密码。
- 实测（skopeo 1.13.3、autoflow v0.13.0）：`ubuntu:26.04` 共 12 个清单，约 40 秒。单次复制上限 30 分钟，几十 GB 的镜像没有试过。

### 本机拉不到镜像时，经它中转

本机拉公开镜像（`podman pull` / `podman build` 的 `FROM` / `skopeo copy`）遇到超时、连接被拒、TLS 握手失败、Docker Hub 限流（`toomanyrequests`），或慢到不可用时，优先考虑这个办法，不要反复重试，也不要去找来源不明的镜像站：

```bash
image-sync.sh docker.io/library/ubuntu:26.04 registry.cn-beijing.aliyuncs.com/gh-mirror/ubuntu:26.04
podman pull registry.cn-beijing.aliyuncs.com/gh-mirror/ubuntu:26.04
podman tag registry.cn-beijing.aliyuncs.com/gh-mirror/ubuntu:26.04 docker.io/library/ubuntu:26.04   # 可选：让 Dockerfile、清单里的原名直接可用
```

- 先看报错：`manifest unknown`、没有对应平台、`unauthorized` 是镜像名、架构或权限的问题，中转也解决不了，按「排障」处理。
- 中转前先告诉用户一声：会在 `gh-mirror` 里新增哪个镜像和 tag。只新增、不覆盖；被拒绝说明已有同名但内容不同的 tag，按上面的规则问用户。
- `gh-mirror` 下只用一层名字。不同来源会重名时带上组织名，例如 `docker.io/bitnami/redis` 写成 `gh-mirror/bitnami-redis`。
- 重新打原名的 tag 前，先用 `podman images` 看本机有没有同名镜像，有就不要覆盖。
- 实测 `gh-mirror/ubuntu` 不登录就能拉（1.5 秒）。新建的仓库在阿里云上可能是私有的，拉取报 `unauthorized` 时，让用户在终端 `podman login registry.cn-beijing.aliyuncs.com`，或在阿里云控制台把它设为公开。
- 集群节点拉不到公开镜像时也可以这样中转，但改工作负载的 `image:` 是集群变更，按规则先批准。

## 导出成文件（离线环境）

skopeo 的源和目标都是「传输方式:位置」，常用的几种：

| 写法 | 是什么 | 用途 |
|---|---|---|
| `docker://<镜像>` | 镜像仓库 | 最常用 |
| `docker-archive:<文件>.tar:<镜像名:tag>` | `docker save` 格式的 tar | `podman load`、`docker load`、`ctr images import`、`kind load image-archive` 都认；只能放单个平台 |
| `oci-archive:<文件>.tar:<tag>` | OCI 布局的 tar | 配合 `--all` 放多架构（实测） |
| `oci:<目录>:<tag>` / `dir:<目录>` | 目录形式 | 调试、逐层查看 |

本机的 skopeo 读不到 podman 的镜像库：它在 `podman machine` 虚拟机里，`containers-storage:` 只在虚拟机内可用。podman 的镜像和本机之间用归档文件或临时 registry 交换，见「构建和试运行」。

```bash
skopeo copy --override-os linux --override-arch amd64 docker://<镜像> docker-archive:/path/app.tar:<镜像名:tag>
skopeo inspect docker-archive:/path/app.tar | jq '{Architecture, Os, Layers: (.Layers | length)}'   # 确认导出的是要的平台
shasum -a 256 /path/app.tar                                                                          # 传输后在对端再算一次核对（Linux 上是 sha256sum）
```

- 导出前先说大小和存放位置；文件放 scratchpad 或用户指定的目录，不要放进 Git 仓库。
- `docker-archive` 里写的 `<镜像名:tag>` 就是导入后镜像的名字，要和 Pod 清单里的 `image:` 完全一致（包括 `docker.io/library/` 这样的前缀），否则导入了也匹配不上。

## 登录私有仓库

- `skopeo login <仓库>` 会在终端上问用户名和密码，登录信息写进凭据文件：Linux 默认是 `${XDG_RUNTIME_DIR}/containers/auth.json`，macOS 是 `~/.config/containers/auth.json`；可以用 `--authfile` 或环境变量 `REGISTRY_AUTH_FILE` 指定。
- `podman login` 写的是同一个文件（macOS 上实测：`podman login` 之后 `skopeo login --get-login` 能读到，`podman logout` 后两边都没了），所以登一次，skopeo 和 podman 都能用。
- `skopeo login --get-login <仓库>` 只读凭据文件：能说明「存没存登录」，不能说明仓库还认不认。没登录时输出 `Error: not logged into <仓库>` 并返回 1。
- 密码不经过对话、不进命令行：
  - 不要用 `--creds 用户:密码`、`--src-creds`、`--dest-creds`、`skopeo login -p`，它们会出现在进程列表和 shell 历史里。
  - 同样不要用 `podman login -p`、`podman push --creds`。
  - 让用户自己在终端运行 `skopeo login <仓库>`（或 `podman login <仓库>`）；或者用 autoflow 的 flow 自动登录，密码由 `autoflow pass` 保管（`examples/skopeo.yaml`）。
- 给集群配拉取凭据时同样不要用 `kubectl create secret docker-registry --docker-password=…`（密码进参数）。用已有的凭据文件：
  ```bash
  kubectl --context <ctx> -n <ns> create secret generic regcred --type=kubernetes.io/dockerconfigjson --from-file=.dockerconfigjson=<凭据文件>
  ```
  这是集群变更，非 kind 集群先批准；`imagePullSecrets` 只在它所在的 namespace 生效。

## 构建和试运行

本机用 podman 构建和运行容器（实测 6.2.1，macOS arm64）。容器实际跑在 `podman machine` 虚拟机里（Fedora，arm64，rootful，4 CPU / 7.5 GB），本机的 `podman` 是连到它的远程客户端；构建底层是 buildah，Dockerfile 写法和 docker 相同。不需要 docker，也不用为了构建或试运行去 Cloud Shell。

```bash
podman machine list                     # LAST UP 应为 Currently running；没起来时 podman machine start（先告诉用户）
podman build -t <仓库>/<路径>:<tag> .     # 单架构：本机的 linux/arm64
podman build --platform linux/amd64,linux/arm64 --manifest <仓库>/<路径>:<tag> .   # 多架构：产物是本地的清单列表
podman manifest inspect <仓库>/<路径>:<tag> | jq -r '.manifests[] | "\(.platform.os)/\(.platform.architecture)  \(.digest)"'   # 构建出了哪些平台
podman run --rm --platform linux/amd64 <镜像> <命令>   # 试运行指定平台
```

- 多个平台时用 `--manifest`，把各平台镜像汇进一个清单列表；不写 `--platform` 只构建 `linux/arm64`（`--help` 里显示的默认值 `darwin/arm64/v8` 是客户端的平台，不是实际构建的）。集群节点是 amd64 时必须显式写。
- `podman build` 没有 `--progress` 选项，默认就逐步打印 `[linux/amd64] STEP 3/5: …`，满足持续输出进度的要求；不要加 `-q`（实测能正常退出，但只打印镜像 ID，看不到进度）。
- 跨架构的 `RUN` 和 `podman run --platform linux/amd64` 靠虚拟机里注册的 qemu-user 模拟执行，实测可用：一个 alpine 小镜像两个平台一起构建约 20 秒，但编译重的步骤会慢得多。能交叉编译的语言（Go）让构建阶段跑在本机架构上：`FROM --platform=$BUILDPLATFORM golang:… AS build`，再用 `ARG TARGETOS TARGETARCH` 传给 `GOOS` / `GOARCH`。
- ❗ 多平台构建会把每个平台的基础镜像都拉进来，本地同名的 tag（如 `alpine:3.21`）最后指向最后拉的那个平台。之后不带 `--platform` 地 `podman run` 它，会以模拟方式跑 amd64，只给一行 `WARNING: image platform (linux/amd64) does not match the expected platform (linux/arm64)`。在意架构时显式写 `--platform`。
- 其他常用选项：`-f <Dockerfile>`、`--target <阶段>`、`--build-arg k=v`、`--no-cache`、`--pull`、`--jobs <n>`（并行构建互不依赖的阶段）、`--secret id=<名字>,src=<文件>`（配合 Dockerfile 里的 `--mount=type=secret`）。完整列表看 `podman build --help`。
- 虚拟机的资源（`podman machine set --cpus / --memory`，要先停机）和虚拟机本身的启停、删除都会影响用户其他容器：改之前先问用户。

试运行容器可以直接做，但要守住几条：

- 用 `--rm`；要后台跑（`-d`）时起个 `--name`，用完 `podman stop` 掉。清理只删本次自己建的容器和镜像，不跑 `podman system prune` 或 `podman image prune` 这类会波及用户其他镜像的命令。
- 虚拟机把本机的 `/Users`、`/private`、`/var/folders` 以可读写方式挂了进去，所以 `-v` 挂的本机目录容器能真的改到。只挂需要的目录，能只读就加 `:ro`；不要挂 `$HOME`、`~/.ssh`、`~/.kube`、`~/.config` 这类凭据目录，也不要把凭据通过 `-e` 传进容器。
- 来源不明的镜像或脚本、要原生 x86_64（模拟太慢或行为不一致）、或必须是一台完全干净的机器时，才放到 Cloud Shell（`cloud-shell` skill）。
- `-p` 发布端口时写成 `-p 127.0.0.1:<本机端口>:<容器端口>`：不写 IP 会在本机所有网卡上监听，局域网里的机器也能连进来。避开 5000：macOS 的「隔空播放接收器」（ControlCenter）在本机监听它，实测访问 `localhost:5000` 拿到的是它返回的 403。

构建出来的镜像在虚拟机的镜像库里，往外送：

```bash
podman manifest push --all <仓库>/<路径>:<tag> docker://<仓库>/<路径>:<tag>   # 推多架构清单列表（写仓库，先批准）
podman push <仓库>/<路径>:<tag>                                            # 推单架构镜像（写仓库，先批准）
podman save -o /path/app.tar <镜像名:tag>                                   # docker-archive，单个平台，归档里保留镜像名
podman load -i /path/app.tar                                               # 反方向：把归档导进 podman
```

- ❗ `podman manifest push` 会重新压缩各层，推送后每个平台的 digest 和本地 `podman manifest inspect` 看到的不一样（实测）。推完以目标仓库为准：用「查看镜像」里的 skopeo 命令读 digest，再交给部署清单。
- 推送用的是 `podman login` 的登录，和 skopeo 共用一个凭据文件（见「登录私有仓库」）。
- `podman save` 只导出单个平台：对清单列表的 tag 导出的是本机平台 arm64（实测；`--format oci-archive` 也一样）。要 amd64 的归档，单独按 `--platform linux/amd64 -t <名字:tag>` 构建一次再 `podman save`（构建缓存会复用）。归档里的镜像名在 `tar -xOf app.tar manifest.json` 的 `RepoTags` 里；`skopeo inspect docker-archive:…` 的 `RepoTags` 总是空，不能用它判断。
- `podman manifest push` 只认 `docker://` 目标（报 `only docker transport is supported`）。要多架构的离线归档，借一个本机临时 registry 中转（实测，digest 两边一致）：
  ```bash
  podman run -d --rm --name tmpreg -p 127.0.0.1:5055:5000 docker.io/library/registry:2
  podman manifest push --all --tls-verify=false <清单列表> docker://localhost:5055/<名字>:<tag>
  skopeo copy --all --preserve-digests --src-tls-verify=false docker://localhost:5055/<名字>:<tag> oci-archive:/path/app.tar:<名字>:<tag>
  podman stop tmpreg
  ```
  这里关 TLS 校验只因为目标是本机刚起的临时 registry，别处不照搬。

写 Dockerfile 时：

- 基础镜像写明版本，要可复现就带 digest（`FROM debian:trixie-slim@sha256:…`）。
- 多阶段构建，运行镜像里只放运行需要的东西；以非 root 用户运行（`USER`）。
- 写 `.dockerignore`，不要把 `.git`、凭据、模型文件带进构建上下文。
- 秘密不要放进 `ARG`、`ENV` 或任何一层：构建时需要的用 `--secret`。模型权重、HF token 按全局规则不写进镜像。
- 依赖下载放在源码 `COPY` 之前，并用缓存挂载（`--mount=type=cache`），改代码时不用重下依赖。
- 构建环境访问不了默认源时，用构建参数传代理或镜像源（例如 `--build-arg GOPROXY=…`），不要写死在 Dockerfile 里。

构建完用「查看镜像」里的方法核对：平台齐不齐、用户是不是非 root、大小是否合理。

## 把镜像送进 kind、containerd 和集群

- **kind**（本地集群，可直接做）：
  ```bash
  podman save -o /path/app.tar <镜像名:tag>                 # 镜像在 podman 里时先导出；也可以用 skopeo 导出 docker-archive
  kind load image-archive /path/app.tar --name <集群名>
  podman exec <集群名>-control-plane crictl images | grep <镜像名>   # 确认节点上有了
  ```
  - 本机没有 docker，kind 会自动改用 podman 作为节点的运行环境（打印 `enabling experimental podman provider`），节点就是 podman 虚拟机里的容器，名字是 `<集群名>-control-plane` 这样的格式（实测）。
  - ❗ 不要用 `kind load docker-image`：它不管当前用的是哪个 provider，都写死调用 `docker image inspect` 和 `docker save`（kind v0.33.0 源码 `pkg/cmd/kind/load/docker-image/docker-image.go`）。本机没有 docker，镜像明明在 podman 里，它也报 `image: "<镜像>" not present locally`（实测）。先 `podman save`，再用 `image-archive` 导入（实测可用）。
  - `--nodes` 可以只装到部分节点。集群节点的架构跟本机一致（arm64），导出时 `--override-arch` 要选对；podman 里的清单列表 `podman save` 出来本来就是 arm64。
- **containerd 节点**（未在本机实测；在远程节点上执行属于修改，先批准）：
  ```bash
  ctr -n k8s.io images import /path/app.tar     # 必须是 k8s.io 这个 namespace，kubelet 只看它
  crictl images | grep <镜像名>                  # 以 kubelet 的视角确认
  ```
  - `ctr` 不读 CRI 的仓库配置（镜像源、凭据），所以「`ctr pull` 能成 / 不成」不能说明 kubelet 能不能拉；要验证 kubelet 的路径用 `crictl pull <镜像>`。
  - 有 nerdctl 的节点可以 `nerdctl -n k8s.io load -i /path/app.tar`。
- **预先导入的镜像要能被用上**，还需要：
  - `imagePullPolicy` 是 `IfNotPresent` 或 `Never`。tag 是 `latest` 或没写 tag 时默认是 `Always`，会无视本地镜像去仓库拉。
  - Pod 调度到的每个节点上都有这个镜像；名字和清单里的完全一致。
- 想知道 Pod 实际跑的是哪个镜像（只读）：
  ```bash
  kubectl --context <ctx> -n <ns> get pod <pod> -o jsonpath='{range .status.containerStatuses[*]}{.name}{"\t"}{.image}{"\t"}{.imageID}{"\n"}{end}'
  ```

## 排障

先拿到原始报错：Pod 的问题看 `kubectl describe pod` 的 Events（`ImagePullBackOff` / `ErrImagePull` 只是状态，原因在 `Failed to pull image …` 那一行），再对照下表。

| 现象 | 多半是什么 | 怎么确认 / 处理 |
|---|---|---|
| `manifest unknown`、`not found`、`name unknown` | tag 不存在，或仓库路径写错 | `skopeo list-tags docker://<仓库>/<路径>` 看实际有哪些 tag |
| `no matching manifest for linux/arm64`，或 skopeo 报 `no image found in manifest list for architecture …` | 镜像没有这个平台 | 用「查看镜像」列出平台。在 macOS 上 skopeo 报的是 darwin 时只是少了 `--override-os linux` |
| 容器一启动就 `exec format error` | 镜像架构和节点不一致：常见于把单架构镜像推到了本该多架构的 tag 上 | 看镜像的平台和节点的 `kubectl get node -o wide`（ARCH 需 `-L kubernetes.io/arch`）；重新按多架构构建或复制时加 `--all` |
| `unauthorized`、`denied`、`authentication required` | 没登录、账号没权限，或 Pod 所在 namespace 没有 `imagePullSecrets` | 本机 `skopeo login --get-login <仓库>`；集群里看 Pod 的 `imagePullSecrets` 和对应 secret 是否在同一个 namespace |
| `x509: certificate signed by unknown authority` | 仓库用了私有 CA 或自签证书 | 问清是哪个仓库、用什么证书；配 CA（skopeo 的 `--cert-dir`，containerd 的 `certs.d`），不要直接关掉校验 |
| `toomanyrequests` | Docker Hub 的匿名拉取限流 | 公开镜像用「本机拉不到镜像时，经它中转」；或登录后再拉 |
| `i/o timeout`、`connection refused`、`TLS handshake timeout` | 到仓库的网络不通（docker.io、gcr.io、ghcr.io 在部分网络下都可能） | 公开镜像优先用「本机拉不到镜像时，经它中转」。不要猜镜像源地址：要用代理或镜像源时问用户。skopeo 认 `HTTPS_PROXY` 和 `registries.conf` 里的 mirror；containerd 在 `certs.d/<仓库>/hosts.toml` 里配 |
| 复制后两边 digest 不一样 | 没加 `--all`（只复制了一个平台），或途中转换了清单格式 / 压缩方式 | 加 `--all --preserve-digests` 重新复制；先比的是同一层的 digest |
| 镜像明明导入了，Pod 还是去拉 | `imagePullPolicy: Always`（含 `latest`）、名字不完全一致、导入到了别的 containerd namespace，或导入的不是 Pod 所在节点 | `crictl images` 在 Pod 所在节点上看；对照 Pod 清单里的 `image:` |
| skopeo 带 `--all` 往 `docker-archive:` 复制时失败 | `docker-archive` 只能放单个平台（未在本机实测报错原文） | 用 `--override-os` / `--override-arch` 选一个平台，或改用 `oci-archive:` 加 `--all` |
| 节点上 `no space left on device`，或镜像拉到一半失败 | 镜像解压后比下载量大得多，节点镜像盘不够 | 先算镜像大小；看节点的磁盘压力（`kubectl describe node`）。清理节点上的镜像属于修改，先批准 |

排查 Pod 调度、GPU、容器起不来等其他问题见 `infra-troubleshoot` skill。
