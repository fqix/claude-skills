# OpenShift Dev Spaces

工作区就是集群里的一个 Pod，由 `DevWorkspace` 资源管理。本机通过集群 API 操作它，不需要工作区提供 SSH。

标 🔍 的是 2026-12 在 Developer Sandbox 上的实测结果，别的集群和版本可能不同，用前先查。

## 约定

- **单独的 kubeconfig**：固定用 `~/.kube/devspaces.config`，不动 `~/.kube/config`。里面有登录 token，不要打印内容或提交。
- **`oc` 只用来登录**，其余一律用 `kubectl`：全局 hook（`guard.py`）只认识 kubectl / helm，用 `oc patch` 会绕过它的确认框。
- **变更要先批准**：这不是 kind 集群。patch、delete、启动 / 停止工作区，以及在工作区里写文件、装包，都按全局 CLAUDE.md 的规则先给出完整命令，等用户同意。变更命令显式带 `--kubeconfig`、`--context`、`-n`，先用 `--dry-run=server` 试算。

## 登录

1. 先检查，有效就不用重新登录：
   ```bash
   kubectl --kubeconfig ~/.kube/devspaces.config get devworkspace
   ```
   登录 token 有效期 24 小时 🔍，报 `Unauthorized` 就是过期了。
2. 没登录或已过期时，从工作区链接推出 API 地址：`https://devspaces.apps.<集群域名>/...` → `https://api.<集群域名>:6443`。
3. 发起网页登录，放后台运行，告诉用户去浏览器里授权。账号密码由用户自己输入：
   ```bash
   KUBECONFIG=~/.kube/devspaces.config oc login --web --server=https://api.<集群域名>:6443
   ```
   - 缺 `oc` 时用 `brew install openshift-cli`，先问用户。
   - 不加 `--insecure-skip-tls-verify`；报证书错误时先告诉用户，不要绕过。

登录后默认 namespace 就是用户自己的项目，Sandbox 上是 `<用户名>-dev`。

## 执行命令

先查工作区状态、ID 和容器名。`PHASE` 不是 `Running` 时没有 Pod，要先启动：

```bash
kubectl --kubeconfig ~/.kube/devspaces.config get devworkspace -o custom-columns='NAME:.metadata.name,PHASE:.status.phase,ID:.status.devworkspaceId,CONTAINERS:.spec.template.components[*].name,URL:.status.mainUrl'
```

| 操作 | 命令（省略 `--kubeconfig`） |
|---|---|
| 执行一条命令 | `kubectl exec deploy/<ID> -c <容器> -- bash -c '<命令>'` |
| 交互终端（给用户自己运行） | `kubectl exec -it deploy/<ID> -c <容器> -- bash` |
| 取回文件 | `kubectl cp -c <容器> <pod>:<路径> <本地路径>` |
| 转发端口 | `kubectl port-forward deploy/<ID> <本地端口>:<容器端口>` |

- Deployment 名就是 `<ID>`，Pod 重建后不变；`cp` 只能用 Pod 名，用 `kubectl get pod -l controller.devfile.io/devworkspace_name=<工作区名>` 查。
- 必须带 `-c`：Pod 里还有网关、遥测等容器。
- 退出码会原样传回，可以用 `-i` 从 stdin 传内容 🔍。
- `port-forward` 建立要几秒（实测约 5 秒），等输出 `Forwarding from` 再连；用完关掉进程。

## 跑容器和构建镜像

工作区自带 rootless 的 podman 5.6.0 和 buildah，没有 docker。实测能拉镜像、`podman run`、容器内联网、用 Dockerfile 构建（构建时可以 `apk add` 装包）🔍：

```bash
podman --root /tmp/pt/root --runroot /tmp/pt/run run --rm docker.io/library/alpine:3.25.1 uname -m
```

- 默认存储在 `/home/user/.local/share/containers`，占 10Gi 的持久卷。临时测试像上面这样把存储放到 `/tmp`，Pod 重建后自动消失；同一次测试的 `run`、`build`、`rmi` 都要带同样的 `--root` 和 `--runroot`。
- 需要装系统包时，在容器里装，不用动工作区本身。
- 能这样用是因为集群给工作区开了用户命名空间（`container-run` SCC）🔍；别的集群不一定开，先跑一次上面的命令确认。
- CPU 和内存受开发容器的上限约束（见下面「CPU、内存、存储」），构建大镜像前先看够不够。
- 📝 未验证：`-p` 发布端口、`podman compose`、多架构构建、大镜像。

## 时间限制

| 限制 | Developer Sandbox | 怎么查 |
|---|---|---|
| 空闲停止 | 30 分钟 🔍 | 工作区里的 `SECONDS_OF_DW_INACTIVITY_BEFORE_IDLING`（秒） |
| 连续运行 | 12 小时后删除 Pod | [Sandbox FAQ](https://developers.redhat.com/developer-sandbox/faq)；`SECONDS_OF_DW_RUN_BEFORE_IDLING` 是 `-1`，说明这个限制不是 Dev Spaces 设的 🔍 |
| 账号有效期 | 30 天，到期收回权限并删除所有数据，要重新注册 | [Sandbox FAQ](https://developers.redhat.com/developer-sandbox/faq)、[Che 托管版文档](https://eclipse.dev/che/docs/stable/hosted-che/hosted-che/)；到期日可按项目的 `creationTimestamp` 估算 |

- 同一个 Pod 里的 `DEVWORKSPACE_IDLE_TIMEOUT` 是给 Web Terminal 用的，不是工作区的空闲时间，不要看错。
- 空闲按 IDE 里的操作算，`kubectl exec` 不算：实测一直在用 exec 传镜像、跑命令，工作区照样被停 🔍（注解 `controller.devfile.io/stopped-by=inactivity`）。终端进程只有在 `CLI_ACTIVITY_TRACKER_ENABLED=true` 时才算活动，Sandbox 上没有开。
- 所以只用 exec 时，从启动或最后一次 IDE 操作起大约只有 30 分钟：长任务先告诉用户，让用户在浏览器里保持使用，或改用 Cloud Shell。
- 工作区停止后，持久卷上的 `/home/user` 和 `/projects` 会保留（`ephemeral` 存储除外），其他目录的改动会丢。重要代码及时推到 Git。

## CPU、内存、存储

先查上限：

```bash
kubectl --kubeconfig ~/.kube/devspaces.config get resourcequota,limitrange,pvc -o yaml
```

- 长期运行的 Pod 看 `NotTerminating` 那条配额（Sandbox 上是 `compute-deploy`：limit 30 核 / 30Gi，request 3 核 / 30Gi）；存储总共 80Gi；GPU 是 0 🔍。
- 没指定时开发容器只有 1 核、1280Mi。**用户要求的规格是 2 核 8Gi**：新建工作区按下面的示例写；发现现有工作区更小时提醒用户，批准后再改。
- 容器实际的上限会比写的多 0.5 核、1Gi，是编辑器加上去的（写 2 核 8Gi，实际 2500m / 9Gi）🔍。

**新建时指定**：在仓库的 `devfile.yaml` 里写。只调 CPU 和内存也可以在链接后加参数：`https://devspaces.apps.<集群域名>/#<git 仓库地址>?cpuLimit=2&memoryLimit=8Gi`（[参数文档](https://docs.redhat.com/en/documentation/red_hat_openshift_dev_spaces/3.30/develop-assembly_optional_parameters_for_urls)）。

```yaml
schemaVersion: 2.2.0
metadata:
  name: dev
attributes:
  controller.devfile.io/storage-type: per-workspace   # 默认的 per-user 是所有工作区共用一块盘，下面的 size 不生效
components:
  - name: tools
    container:
      image: quay.io/devfile/universal-developer-image:ubi9-latest
      cpuRequest: 500m
      cpuLimit: "2"
      memoryRequest: 2Gi
      memoryLimit: 8Gi
      volumeMounts:
        - name: data
          path: /data
  - name: data
    volume:
      size: 40Gi
```

**改现有的**（都要先批准）：

```bash
# CPU / 内存：会重建 Pod（实测约 45 秒），运行中的进程会中断；之后每次启动都是这个配置。components/0 要先确认是开发容器
kubectl --kubeconfig ~/.kube/devspaces.config --context <ctx> -n <ns> patch devworkspace <名字> --type=json \
  -p '[{"op":"add","path":"/spec/template/components/0/container/cpuLimit","value":"2"},{"op":"add","path":"/spec/template/components/0/container/memoryLimit","value":"8Gi"}]'

# 存储：只能扩大，不能缩小
kubectl --kubeconfig ~/.kube/devspaces.config --context <ctx> -n <ns> patch pvc <PVC 名> --type=merge \
  -p '{"spec":{"resources":{"requests":{"storage":"40Gi"}}}}'
```

## 启动和停止

把 `spec.started` 设为 `true` 或 `false`（要先批准）：

```bash
kubectl --kubeconfig ~/.kube/devspaces.config --context <ctx> -n <ns> patch devworkspace <名字> --type=merge -p '{"spec":{"started":true}}'
```

Sandbox 同时只能运行 1 个工作区（Che 托管版文档）。

## 从本地 VS Code 接入

只是执行命令时用上面的 `kubectl exec` 就够了。要用本地 VS Code 编辑时有两种办法：

- **SSH**：看链接里的端口，`3100` 是浏览器版编辑器，没有 sshd；`3400` 是 SSH 版的说明页，sshd 监听 Pod 内的 2022。浏览器版要改用 SSH，得新建工作区并选 `VS Code (desktop) (SSH)` 编辑器，再装红帽的 [devspaces-remote-ssh](https://github.com/redhat-developer/devspaces-remote-ssh) 插件，它会自动登录、转发端口、写 SSH 配置。
  - 没有公网 `ssh user@host` 地址，只能经 `port-forward`。
  - 🔒 装之前告诉用户：插件会修改 `~/.ssh/config`，登录时写死了 `--insecure-skip-tls-verify`（2026-12 源码）。
- **Remote Tunnels**：在工作区里运行独立版 `code` CLI 的 `./code tunnel`，只需要出站连接。微软服务条款和 GitHub / 微软账号授权都由用户自己确认。

📝 未验证：两种接入方式都没有完整跑通过；devfile 和链接参数新建也没有实测；扩存储只做过服务端 dry-run。第一次用时把结果告诉用户，并更新这里。

## 排障

| 现象 | 处理 |
|---|---|
| 浏览器或 curl 打开工作区链接返回 403 | 没登录，不代表工作区坏了；用 kubectl 查 `PHASE` |
| `Unauthorized` | token 过期，按「登录」重新授权 |
| `exec` 报找不到 Deployment 或没有可用 Pod | 工作区已停止（空闲或满 12 小时），查 `PHASE`，要启动先批准 |
| 工作区突然断开 | 看 `PHASE` 和 DevWorkspace 的注解 `controller.devfile.io/stopped-by`，再看 `kubectl get events --sort-by=.lastTimestamp` |
| 改完资源后 Pod 起不来 | 查 events 里有没有 `exceeded quota` 或 `Insufficient cpu / memory` |
