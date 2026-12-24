---
name: ai-infra
description: 编写或修改分布式训练、推理部署、GPU 调度、模型存储相关的代码与配置时使用：Kubeflow Trainer（TrainJob / PyTorchJob）、torchrun、NCCL、Volcano Queue / PodGroup、HAMi、MIG、vLLM / SGLang、HuggingFace 模型下载
---

# AI Infra 规范

排查故障用 `infra-troubleshoot` skill，这里只讲写代码和配置。

## 动手前先确认

版本以项目的 `go.mod` / `requirements` / `Chart.yaml` / 镜像 tag 和集群里实际装的为准。查集群用 `theseus` skill：

- 装了哪些 CRD、是哪个版本：`theseus_api_resources`；字段含义：`theseus_explain`，不要凭印象写字段
- 节点有什么卡、资源名是什么、还剩多少：`theseus_gpus`
- 用的调度器和现有队列：Pod 的 `schedulerName`、`queues.scheduling.volcano.sh`

## Kubeflow Trainer

- v1（Training Operator，`kubeflow.org/v1`，PyTorchJob）与 v2（`trainer.kubeflow.org`，TrainJob / TrainingRuntime）API 完全不同，先确认项目用的是哪个
- v2 给训练容器注入的是 torchrun 的 `PET_*` 变量：`PET_NNODES`、`PET_NPROC_PER_NODE`、`PET_NODE_RANK`、`PET_MASTER_ADDR`、`PET_MASTER_PORT`（按 v2.4.0 发布时的源码核对）。这些是保留名，不要在 TrainJob 的 `env` 里自己写
- 训练代码里的 `MASTER_ADDR`、`RANK`、`WORLD_SIZE` 由 `torchrun` 设置，所以启动命令要用 `torchrun`；直接 `python train.py` 读不到
- v2 通过 JobSet 一次创建全部 Pod，创建时还没有 rank0 的 IP；master 地址用 Pod 的 DNS 名，不要设计成把 IP 写进 env

## 分布式训练

- 默认用 `torchrun` 启动，上面这些变量不手写
- 多机训练必须启用 gang scheduling（Volcano PodGroup 或 Trainer 的 PodGroupPolicy），避免只起部分 Pod 导致死锁
- NCCL 环境变量（`NCCL_DEBUG`、`NCCL_SOCKET_IFNAME`、`NCCL_IB_*`）按集群网络配置，不确定时先问我
- 多进程 dataloader 和 NCCL 都用共享内存：给训练 Pod 挂 `medium: Memory` 的 `emptyDir` 到 `/dev/shm`，它的用量计入容器内存，limit 要留出来
- 定期写 checkpoint，并支持从最近一个恢复：抢占和节点故障是常态

## GPU 资源与调度

- 资源名：整卡 `nvidia.com/gpu`；HAMi 切分 `nvidia.com/gpumem` / `nvidia.com/gpucores`；以项目和集群实际配置为准
- 训练与推理混部通过 Volcano Queue / PriorityClass 区分优先级与抢占，修改前先确认现有队列配置
- 设计抢占时注意：Volcano 只要能正常分配就不会抢占。「先抢回自己的资源，再用公共池」要靠队列或资源池设计，只调优先级做不到
- 靠节点打分保证落点（例如优先用保障节点）时，大集群要考虑调度器只采样部分节点，见 `infra-troubleshoot` 的案例
- 涉及 MIG、NVLink / NUMA 拓扑感知调度时，先确认节点实际 GPU 型号和拓扑，不做假设

## 推理部署

- 启动参数以所用镜像版本的 `--help` 或官方文档为准，vLLM 和 SGLang 的参数名各版本变化大
- 就绪探针要等模型加载完才通过：加载几十 GB 权重要几分钟，用 `startupProbe` 给足时间，不要放宽存活探针
- 扩缩容看排队长度和 KV cache 使用率，不看 GPU 利用率：有请求在跑时利用率就接近满，不反映余量

## 模型与存储

- 模型权重和数据集的存放位置（PVC / Ceph / 对象存储）以项目现有方案为准，不另起一套
- 从 HuggingFace 下载时遵循项目或环境中的 `HF_ENDPOINT` / `HF_HOME` 设置；固定 `revision`，不要用会变的 `main`
- 权重不打进镜像；token 从 Secret 注入，不写进清单和代码
