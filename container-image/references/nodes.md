# 把镜像送进 kind、containerd 和集群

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
