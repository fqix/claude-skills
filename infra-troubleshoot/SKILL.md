---
name: infra-troubleshoot
description: 排查 Kubernetes / GPU / 训练 / 推理故障时使用：Pod Pending 或调度失败、GPU 不可见或分配异常、容器起不来、网络不通、训练卡住或 NCCL 报错、推理延迟高、OOM / OOMKilled
---

# 基础设施排障清单

先收集证据再下结论，结论附依据（日志行、Event、指标、源码位置）。按故障类型查：

- 调度：`kubectl describe pod` 的 Events、scheduler / volcano-scheduler 日志、PodGroup / Queue 状态
- GPU：节点 `allocatable` / `capacity`、device plugin（或 HAMi）日志、Pod 资源请求
- 容器运行时（containerd）：节点上用 `crictl`（而非 `docker`）查容器和镜像，看 `journalctl -u containerd`；GPU 容器确认 nvidia-container-runtime 配置
- 网络（Cilium）：`cilium status`、`hubble observe`、相关 NetworkPolicy
- 推理：KV cache 使用率、batch 大小、TTFT / TPOT、vLLM / SGLang 的 `/metrics`
- 训练：NCCL 日志、`nvidia-smi` / DCGM 指标、各 rank 日志是否卡在同一 step
- OOM：先区分 GPU 显存 OOM（CUDA OOM）和容器内存 OOM（OOMKilled），再分析原因

节点上的命令（`crictl`、`journalctl`、`nvidia-smi`）通过 ssh 执行时，只读查看可直接执行；任何修改、重启遵循全局 CLAUDE.md 的批准规则。
