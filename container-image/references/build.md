# 构建和试运行（podman）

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
- 来源不明的镜像或脚本、要原生 x86_64（模拟太慢或行为不一致）、或必须是一台完全干净的机器时，才放到 Cloud Shell（`remote-linux` skill）。
- `-p` 发布端口时写成 `-p 127.0.0.1:<本机端口>:<容器端口>`：不写 IP 会在本机所有网卡上监听，局域网里的机器也能连进来。避开 5000：macOS 的「隔空播放接收器」（ControlCenter）在本机监听它，实测访问 `localhost:5000` 拿到的是它返回的 403。

构建出来的镜像在虚拟机的镜像库里，往外送：

```bash
podman manifest push --all <仓库>/<路径>:<tag> docker://<仓库>/<路径>:<tag>   # 推多架构清单列表（写仓库，先批准）
podman push <仓库>/<路径>:<tag>                                            # 推单架构镜像（写仓库，先批准）
podman save -o /path/app.tar <镜像名:tag>                                   # docker-archive，单个平台，归档里保留镜像名
podman load -i /path/app.tar                                               # 反方向：把归档导进 podman
```

- ❗ `podman manifest push` 会重新压缩各层，推送后每个平台的 digest 和本地 `podman manifest inspect` 看到的不一样（实测）。推完以目标仓库为准：用 SKILL.md 的「查看镜像」里的 skopeo 命令读 digest，再交给部署清单。
- 推送用的是 `podman login` 的登录，和 skopeo 共用一个凭据文件（见 SKILL.md 的「登录私有仓库」）。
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

构建完用 SKILL.md 的「查看镜像」里的方法核对：平台齐不齐、用户是不是非 root、大小是否合理。
