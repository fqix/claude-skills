---
name: ai-infra
description: 编写或修改分布式训练、推理部署、GPU 调度、模型存储相关的代码与配置时使用：Kubeflow Trainer（TrainJob / PyTorchJob）、torchrun、NCCL、Volcano Queue / PodGroup、HAMi、MIG、vLLM / SGLang、HuggingFace 模型下载
---

# AI Infra 规范

## Kubeflow Trainer
- v1（Training Operator，`kubeflow.org/v1`）与 v2（`trainer.kubeflow.org`，TrainJob / TrainingRuntime）API 完全不同，先确认项目用的是哪个

## 分布式训练
- 默认用 `torchrun` 启动；`MASTER_ADDR` / `MASTER_PORT` / `WORLD_SIZE` / `RANK` 等由 Trainer 注入，不手写
- 多机训练必须启用 gang scheduling（Volcano PodGroup 或 Trainer 的 PodGroupPolicy），避免只起部分 Pod 导致死锁
- NCCL 环境变量（`NCCL_DEBUG`、`NCCL_SOCKET_IFNAME`、`NCCL_IB_*`）按集群网络配置，不确定时先问我

## GPU 资源与调度
- 资源名：整卡 `nvidia.com/gpu`；HAMi 切分 `nvidia.com/gpumem` / `nvidia.com/gpucores`；以项目和集群实际配置为准
- 训练与推理混部通过 Volcano Queue / PriorityClass 区分优先级与抢占，修改前先确认现有队列配置
- 涉及 MIG、NVLink / NUMA 拓扑感知调度时，先确认节点实际 GPU 型号和拓扑，不做假设

## 模型与存储
- 模型权重和数据集的存放位置（PVC / Ceph / 对象存储）以项目现有方案为准，不另起一套
- 从 HuggingFace 下载时遵循项目或环境中的 `HF_ENDPOINT` / `HF_HOME` 设置
