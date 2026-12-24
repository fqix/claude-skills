---
name: infra-troubleshoot
description: 排查 Kubernetes / GPU / 训练 / 推理故障时使用：Pod Pending 或调度失败、GPU 不可见或分配异常、容器起不来或反复重启、网络不通、节点异常或驱逐、训练卡住或 NCCL 报错、推理延迟高、OOM / OOMKilled
---

# 基础设施排障

先收集证据再下结论，结论附依据（日志行、Event、指标、源码位置）。没有证据的只写成「可能」，并说明还缺什么。

## 流程

1. **定环境**：用户没说清是哪套环境就先问。环境、namespace 和登录方式查 `envs` skill，集群访问优先用 `theseus` skill。
2. **找入口**（Theseus 里没有这个连接时，用 `envs` 给的 kubectl 前缀做同样的事）：

   | 情况 | 先用 | kubectl 等价 |
   |---|---|---|
   | 只知道「有问题」 | `theseus_health` | `get pods -A`、`get events -A --field-selector type=Warning` |
   | 知道是哪个 Pod / 工作负载 / Service / PVC | `theseus_diagnose` | `describe`、`logs --previous` |
   | 等不到 GPU、卡的占用不对 | `theseus_gpus` | `describe node` 的 Allocated resources |
   | 节点慢、磁盘满、驱逐 | `theseus_node_stats` | `describe node` 的 Conditions |
   | 变慢、偶发 | `theseus_metrics`、`theseus_query`、`theseus_alerts` | — |
   | 发布之后才坏 | `theseus_rollout_history` 比较两个版本 | `rollout history --revision` |

3. **对时间线**：把发布、重启、告警和第一条报错按时间排好。多副本、多 rank 时先找**最早**出错的那个，其余的往往只是跟着超时。
4. **验证假设**：说清楚「如果是这个原因，还应该看到什么」，再去查。只读能查清的不要靠改动来试。
5. **汇报**：现象、根因、依据、处理建议；修复命令按全局 CLAUDE.md 的规则等批准。

## 按现象查

| 现象 | 看什么 | 常见原因 |
|---|---|---|
| Pending，有调度事件 | Pod 的 Events、节点 `allocatable`、污点和亲和性 | 资源不够；总量够但没有单个节点放得下（碎片） |
| Pending，用 Volcano | PodGroup 的 phase 和 conditions、Queue 的 allocated / capability、volcano-scheduler 日志 | `Pending`：还没放行；`Inqueue`：已允许建 Pod 但没调度成功，多半是队列限额或 gang 凑不齐；`Unknown`：只起来一部分 |
| 节点 GPU 数不对 | 节点的 `capacity` 和 `allocatable`、device plugin（或 HAMi）日志、节点上 `nvidia-smi` 和 `dmesg` 里的 Xid | `capacity` 大于 `allocatable`：有故障卡；两者都没有：device plugin 没注册 |
| 容器里看不到 GPU | Pod 的资源申请、RuntimeClass、containerd 的 nvidia runtime 配置 | 没申请 GPU 资源；runtime 没配 |
| 反复重启 | `lastState` 的退出码和 reason、`logs --previous` | 137：被 SIGKILL，看 reason 是不是 `OOMKilled`，不是就查探针失败和驱逐；143：SIGTERM；139：段错误；126 / 127：命令不能执行或不存在 |
| OOM | 先分清是哪种：日志里 `CUDA out of memory` 是显存；`OOMKilled` 是容器内存 | 显存：batch、KV cache、并发；容器内存：limit、`/dev/shm`、dataloader worker 数 |
| 节点 NotReady、`PLEG is not healthy` | kubelet 和 containerd 日志、节点磁盘 I/O 和容器数 | 容器运行时响应慢，例如磁盘被打满 |
| 网络不通 | 同节点、跨节点、经 Service、经域名逐层试；Cilium 用 `cilium status`、`hubble observe` | DNS、NetworkPolicy、kube-proxy 或 CNI 的规则过期 |
| 训练卡住 | 各 rank 日志停在哪个 step、GPU 利用率、`NCCL_DEBUG=INFO` 选了哪个网卡 | 某个 rank 先退出；网卡选错；rendezvous 地址解析不到 |
| 推理延迟高 | 见下 | 排队、KV cache 满、输入过长 |

节点上用 `crictl`（不是 `docker`）查容器和镜像，服务日志用 `journalctl -u containerd` / `-u kubelet`。通过 ssh 执行时，只读查看可以直接做，修改和重启先批准。

**推理延迟**先分清慢在哪一段。vLLM（按 v0.35.0 源码核对，别的版本先用 `theseus_metric_names` 查实际名字）：
- 排队：`vllm:num_requests_waiting`、`vllm:request_queue_time_seconds`
- 首 token：`vllm:time_to_first_token_seconds`、`vllm:request_prefill_time_seconds`
- 逐 token：`vllm:inter_token_latency_seconds`
- KV cache：`vllm:kv_cache_usage_perc` 接近 1，并且 `vllm:num_preemptions` 在涨，说明显存不够、请求被反复抢占
- 前缀缓存：`vllm:prefix_cache_hits` 除以 `vllm:prefix_cache_queries`

SGLang 的指标以 `sglang:` 开头，例如 `sglang:cache_hit_rate`、`sglang:gen_throughput`，其余用 `theseus_metric_names` 查。

## 验证过的案例

以前排查或读源码确认过的，遇到相似现象先对照。版本不同时要重新核实。

| 现象 | 根因 | 怎么确认 |
|---|---|---|
| 集群空闲卡的总数够，多卡作业一直 Pending | 碎片：剩余的卡分散在各节点，没有一个节点放得下 | 按节点看空闲卡数，不要只看总数 |
| 高优先级作业没有抢占低优先级作业，而是跑到了别的资源池 | Volcano 的 allocate 只要能成功，gangpreempt 就不会执行 | scheduler 日志里有没有走到 preempt；看作业落在哪个池 |
| 作业被抢占后重建，一直 Pending，PodGroup 停在 `Inqueue` | 队列已用量加上这个作业超过限额 | Queue 的 allocated 和 capability |
| 节点多的集群里，作业偶尔没有落到打分最高的节点 | 节点数超过 `--minimum-feasible-nodes`（默认 100）后 Volcano 只采样一部分节点 | 看 volcano-scheduler 启动参数；`--percentage-nodes-to-find=100` 会检查全部（读源码得出，没有在集群上验证） |
| 某节点的 GPU 全部从可用列表里消失 | 卡全部故障：kubelet 把故障设备只计入 `capacity`，不计入 `allocatable` | 比较节点的两个字段 |
| 控制面 IP 变了之后，部分节点上 Service 和跨节点网络不通 | 用宿主机网络的 Pod（kube-proxy、CNI）用的是创建时复制的 `/etc/hosts`，之后不更新，节点重启也沿用 | 对照节点 `/var/lib/kubelet/pods/<uid>/etc-hosts` 和当前 IP；重建这些 Pod 才会更新 |

解决了新的、有代表性的问题后，建议用户把它补进这张表，只写通用的现象和原因，不写公司名、地址和集群名。
