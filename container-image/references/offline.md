# 导出成文件（离线环境）

skopeo 的源和目标都是「传输方式:位置」，常用的几种：

| 写法 | 是什么 | 用途 |
|---|---|---|
| `docker://<镜像>` | 镜像仓库 | 最常用 |
| `docker-archive:<文件>.tar:<镜像名:tag>` | `docker save` 格式的 tar | `podman load`、`docker load`、`ctr images import`、`kind load image-archive` 都认；只能放单个平台 |
| `oci-archive:<文件>.tar:<tag>` | OCI 布局的 tar | 配合 `--all` 放多架构（实测） |
| `oci:<目录>:<tag>` / `dir:<目录>` | 目录形式 | 调试、逐层查看 |

本机的 skopeo 读不到 podman 的镜像库：它在 `podman machine` 虚拟机里，`containers-storage:` 只在虚拟机内可用。podman 的镜像和本机之间用归档文件或临时 registry 交换，见同目录的 `build.md`。

```bash
skopeo copy --override-os linux --override-arch amd64 docker://<镜像> docker-archive:/path/app.tar:<镜像名:tag>
skopeo inspect docker-archive:/path/app.tar | jq '{Architecture, Os, Layers: (.Layers | length)}'   # 确认导出的是要的平台
shasum -a 256 /path/app.tar                                                                          # 传输后在对端再算一次核对（Linux 上是 sha256sum）
```

- 导出前先说大小和存放位置；文件放 scratchpad 或用户指定的目录，不要放进 Git 仓库。
- `docker-archive` 里写的 `<镜像名:tag>` 就是导入后镜像的名字，要和 Pod 清单里的 `image:` 完全一致（包括 `docker.io/library/` 这样的前缀），否则导入了也匹配不上。
