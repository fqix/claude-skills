---
name: container-image
description: 查看、复制、同步、离线搬运和构建容器镜像（Docker / OCI），以及把镜像送进 containerd、kind 或 Kubernetes 节点：用 skopeo 不拉取就查看镜像（有哪些 tag、digest、支持哪些平台、多大、入口和用户）、在仓库之间复制或批量同步（skopeo copy / sync，多架构、保持 digest）、导出成 tar 带进离线环境、登录私有仓库；用 Apple 的 container build 多架构构建和 Dockerfile 写法；用 ctr / crictl / nerdctl / kind load 导入镜像；排查 ImagePullBackOff、manifest unknown、no matching manifest、exec format error、unauthorized、x509、toomanyrequests。凡是提到镜像、image、tag、digest、manifest、多架构、镜像仓库（Harbor、ghcr、registry）、skopeo、crane、docker pull / push / save / load / build、container build、镜像同步 / 迁移 / 离线包、Pod 拉不到镜像，或想确认某个镜像有没有 arm64、有多大、是不是同一个版本，都应使用，即使用户没有说出具体工具。
---

# 容器镜像

本机（macOS arm64）实测装了 `skopeo`、`kind` 和 Apple 的 `container`，没有 docker、crane、ctr、crictl、nerdctl。所以：

- 查看、复制、同步、导出镜像用 skopeo，它不需要守护进程，也不需要先把镜像拉到本地。
- 构建镜像用 Apple 原生的 `container build`（见「构建」），不在本机装 docker。
- 用某个工具前先 `command -v <工具>` 确认它在不在；机器上的工具可能已经和这里写的不一样。
- 别人给的命令用的是 crane 时不用为此装它，换成 skopeo 的等价写法：`crane ls` → `skopeo list-tags`，`crane manifest` → `skopeo inspect --raw`，`crane digest` → `skopeo inspect --raw … | skopeo manifest-digest /dev/stdin`，`crane config` → `skopeo inspect --config`，`crane copy` → `skopeo copy --all --preserve-digests`。
- 下面 skopeo 和 kind 的命令在 skopeo 1.25.2 上实测过；docker、ctr、crictl、nerdctl 的命令本机没法实测，执行前先看 `<工具> <子命令> --help` 核对参数。

## 先分清是读还是写

| 类型 | 例子 | 怎么做 |
|---|---|---|
| 只读 | `skopeo inspect` / `list-tags` / `manifest-digest`、`crictl images`、`kubectl describe pod` | 直接执行 |
| 下载到本机 | `skopeo copy docker://… docker-archive:…` | 先算出大小（见「查看镜像」），告诉用户大小和存放位置；推理 / 训练镜像常常十几 GB，先问再下 |
| 写镜像仓库 | `skopeo copy` / `sync` 的目标是 `docker://…`、`docker push`、给已有 tag 重新指向 | 先给用户看完整命令、源和目标，等批准。覆盖已有 tag 会改变所有引用它的部署，要特别说明 |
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

## 导出成文件（离线环境）

skopeo 的源和目标都是「传输方式:位置」，常用的几种：

| 写法 | 是什么 | 用途 |
|---|---|---|
| `docker://<镜像>` | 镜像仓库 | 最常用 |
| `docker-archive:<文件>.tar:<镜像名:tag>` | `docker save` 格式的 tar | `docker load`、`ctr images import`、`kind load image-archive` 都认；只能放单个平台 |
| `oci-archive:<文件>.tar:<tag>` | OCI 布局的 tar | 可以配合 `--all` 放多架构（未在本机实测） |
| `oci:<目录>:<tag>` / `dir:<目录>` | 目录形式 | 调试、逐层查看 |
| `docker-daemon:<镜像名:tag>` | 本机 docker 守护进程 | 有 docker 的机器上直接进出本地镜像 |

```bash
skopeo copy --override-os linux --override-arch amd64 docker://<镜像> docker-archive:/path/app.tar:<镜像名:tag>
skopeo inspect docker-archive:/path/app.tar | jq '{Architecture, Os, Layers: (.Layers | length)}'   # 确认导出的是要的平台
shasum -a 256 /path/app.tar                                                                          # 传输后在对端再算一次核对（Linux 上是 sha256sum）
```

- 导出前先说大小和存放位置；文件放 scratchpad 或用户指定的目录，不要放进 Git 仓库。
- `docker-archive` 里写的 `<镜像名:tag>` 就是导入后镜像的名字，要和 Pod 清单里的 `image:` 完全一致（包括 `docker.io/library/` 这样的前缀），否则导入了也匹配不上。

## 登录私有仓库

- `skopeo login <仓库>` 会在终端上问用户名和密码，登录信息写进凭据文件：Linux 默认是 `${XDG_RUNTIME_DIR}/containers/auth.json`，其他平台见 `containers-auth.json(5)`；可以用 `--authfile` 或环境变量 `REGISTRY_AUTH_FILE` 指定。
- `skopeo login --get-login <仓库>` 只读凭据文件：能说明「存没存登录」，不能说明仓库还认不认。没登录时输出 `Error: not logged into <仓库>` 并返回 1。
- 密码不经过对话、不进命令行：
  - 不要用 `--creds 用户:密码`、`--src-creds`、`--dest-creds`、`skopeo login -p`，它们会出现在进程列表和 shell 历史里。
  - 让用户自己在终端运行 `skopeo login <仓库>`；或者用 autoflow 的 flow 自动登录，密码由 `autoflow pass` 保管（`examples/skopeo.yaml`）。
- 给集群配拉取凭据时同样不要用 `kubectl create secret docker-registry --docker-password=…`（密码进参数）。用已有的凭据文件：
  ```bash
  kubectl --context <ctx> -n <ns> create secret generic regcred --type=kubernetes.io/dockerconfigjson --from-file=.dockerconfigjson=<凭据文件>
  ```
  这是集群变更，非 kind 集群先批准；`imagePullSecrets` 只在它所在的 namespace 生效。

## 构建

本机用 Apple 原生的 `container` 命令构建（实测 1.7.1，macOS arm64；底层是 BuildKit，Dockerfile 写法不变）。不需要 docker，也不用为了构建去 Cloud Shell。

```bash
container system status                                   # 服务要在运行；没起来时 container system start（先告诉用户）
container build --progress plain -t <仓库>/<路径>:<tag> --platform linux/amd64,linux/arm64 .
container image list                                      # DIGEST 列是清单列表 digest 的前 12 位
container image inspect <镜像> | jq '[.[0].variants[] | "\(.platform.os)/\(.platform.architecture)"]'   # 构建出了哪些平台
```

- ❗ 不要加 `-q`：实测在非终端下（Claude 的 Bash 就是）`container build -q` 会一直卡住不退出。用 `--progress plain`，它同时满足持续输出进度的要求。
- 不写 `--platform` 时只构建本机架构 `linux/arm64`。集群节点是 amd64 时必须显式写；多个平台用逗号分隔或重复 `--platform`，两种写法实测都得到多架构镜像。
- 构建由一个叫 `buildkit` 的 builder 容器执行，首次构建会自动启动它，默认 2 CPU / 2 GB。大镜像或编译重的构建用 `-c <核数> -m <内存>` 调大；用完可以 `container builder stop` 释放资源。
- 其他常用选项：`-f <Dockerfile>`、`--target <阶段>`、`--build-arg k=v`、`--no-cache`、`--pull`、`--secret id=<名字>,src=<文件>`（配合 Dockerfile 里的 `--mount=type=secret`）。完整列表看 `container build --help`。
- ❗ `.dockerignore` 里不要写「排除整个目录再取反」（`scripts` 加 `!scripts/entry.sh`）：实测构建会在 `load build context` 失败，报 `changes out of order`。把排除写成 `scripts/*` 再取反就能通过，docker 下两种写法等价。
- 跨架构的 `RUN` 步骤靠模拟执行，速度未实测。能交叉编译的语言（Go）让构建阶段跑在本机架构上：`FROM --platform=$BUILDPLATFORM golang:… AS build`，再用 `ARG TARGETOS TARGETARCH` 传给 `GOOS` / `GOARCH`。

构建出来的镜像在 `container` 自己的镜像库里，往外送有两条路：

```bash
container image save -o /path/app.tar <镜像>                                    # OCI 归档，多架构一起导出
skopeo inspect --raw oci-archive:/path/app.tar | skopeo manifest-digest /dev/stdin   # 应与 container image list 的 DIGEST 一致
skopeo copy --all --preserve-digests oci-archive:/path/app.tar docker://<仓库>/<路径>:<tag>
container image push <仓库>/<路径>:<tag>                                        # 或直接推送；--platform 可以只推部分平台
```

- 推送是写仓库，先批准。`container image push` 用的是 `container registry login <仓库>` 的登录（和 skopeo 的凭据文件是两套），同样让用户自己在终端登录，不要把密码写进参数。
- `container image save` 导出的是 OCI 归档，实测 skopeo 能按 `oci-archive:` 读出两个平台，digest 与构建时一致。要给 `kind load image-archive` 或 `docker load` 用时，再用 skopeo 转成单平台的 `docker-archive`（见「导出成文件」）。
- 只有在需要干净的 Linux 环境、或要用 docker 特有功能时才去 Cloud Shell（`cloud-shell` skill）；那里的约束照旧：不创建付费资源，不往 GCR / Artifact Registry 推镜像。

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
  kind load image-archive /path/app.tar --name <集群名>      # 配合上面 docker-archive 导出的 tar，不需要本机有这个镜像
  kind load docker-image <镜像名:tag> --name <集群名>        # 镜像已在本机 docker 里时
  ```
  `--nodes` 可以只装到部分节点。集群节点的架构跟本机一致，导出时 `--override-arch` 要选对。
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
| `toomanyrequests` | Docker Hub 的匿名拉取限流 | 登录后再拉，或把镜像复制到自己的仓库后从那里拉 |
| `i/o timeout`、`connection refused`、`TLS handshake timeout` | 到仓库的网络不通（docker.io、gcr.io、ghcr.io 在部分网络下都可能） | 不要猜镜像源地址：问用户用哪个代理或镜像源。skopeo 认 `HTTPS_PROXY` 和 `registries.conf` 里的 mirror；containerd 在 `certs.d/<仓库>/hosts.toml` 里配 |
| 复制后两边 digest 不一样 | 没加 `--all`（只复制了一个平台），或途中转换了清单格式 / 压缩方式 | 加 `--all --preserve-digests` 重新复制；先比的是同一层的 digest |
| 镜像明明导入了，Pod 还是去拉 | `imagePullPolicy: Always`（含 `latest`）、名字不完全一致、导入到了别的 containerd namespace，或导入的不是 Pod 所在节点 | `crictl images` 在 Pod 所在节点上看；对照 Pod 清单里的 `image:` |
| skopeo 带 `--all` 往 `docker-archive:` 复制时失败 | `docker-archive` 只能放单个平台（未在本机实测报错原文） | 用 `--override-os` / `--override-arch` 选一个平台，或改用 `oci-archive:` 加 `--all` |
| 节点上 `no space left on device`，或镜像拉到一半失败 | 镜像解压后比下载量大得多，节点镜像盘不够 | 先算镜像大小；看节点的磁盘压力（`kubectl describe node`）。清理节点上的镜像属于修改，先批准 |

排查 Pod 调度、GPU、容器起不来等其他问题见 `infra-troubleshoot` skill。
