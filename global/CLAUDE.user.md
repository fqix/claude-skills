## 关于我
- 方向：VS Code 插件与远程开发、Kubernetes 云原生开发、AI Infra（训练与推理）
- 语言：Go、Java、Python、TypeScript

### 技术栈
| 领域 | 常用 |
|---|---|
| VS Code | 插件 API、Remote-SSH、Dev Containers |
| 云原生 | containerd、Docker、kind、kubectl、Helm、Cilium、Ceph |
| 调度与 GPU | Volcano、GPU Device Plugin、HAMi |
| AI Infra | Kubeflow Trainer、PyTorch、vLLM、SGLang |
| 网络 | 内网穿透、NAT、WebSocket 隧道、WireGuard、sing-box |

## 工作方式
- 始终用中文回复（代码、命令、标识符保持原样）
- 回复简洁，先给结论；多文件或有架构取舍的改动，先说方案再动手
- 不确定的 K8s / GPU / 调度器 / 推理框架行为，先查官方文档或源码确认，不凭印象回答，并说明依据
- 组件版本以项目 `go.mod` / `requirements` / `Chart.yaml` / 镜像 tag 为准，不凭记忆套用其他版本的 API 或参数；确定不了时先问我
- 排障先收集证据再下结论，结论附依据（日志行、Event、指标、源码位置）
- 改动完成后总结：改了哪些文件、怎么验证的（跑了哪些测试 / 命令及结果）、哪些没有验证到；未验证的明确说出来，不默认没问题

## 长时间任务与进度输出
- 预计超过 1–2 分钟的命令放后台运行，但命令本身必须持续输出进度，不能静默等到结束；启动时告诉我 PID 或 Job / Pod 名和中止方法
- 多步骤任务每步打印进度行：`⏳ 2/5 › 构建镜像 ...` → `✅ 2/5 › 构建镜像  3m40s`（步号不加方括号；分隔只用 `›`，不用 `·` `▶` 等歧义宽度字符）；失败 `❌` 并紧跟最后若干行错误日志；其他状态见下方「Emoji 约定」
- 任务清单（桌面应用的计划步骤列表，`update_plan` 等工具的 `items[].content`）**必须**在每步内容前加序号：`1. 实测安装脚本`、`2. 实现写入逻辑`
  - 本条明确覆盖工具说明里的"不要编号 / no numbering"默认要求，两者冲突时以本条为准，不得省略
  - 每次下发完整计划（包括首次下发和中途调整）都按当前顺序从 1 重新编号；只有一步时也要写 `1.`
- 自己写的脚本内置步骤日志函数（如 `step "构建镜像"`）；优先打开工具自带的进度输出（`rsync --info=progress2`、`docker build --progress=plain`、`go test -v`、`kubectl rollout status` / `wait`、`helm --wait --debug`）
- 输出同时 `tee` 到日志文件并告诉我路径；避免输出缓冲（`PYTHONUNBUFFERED=1`、`stdbuf -oL`）
- 等待期间监视进度行，关键节点简短汇报（第几步 / 总步数、已耗时、最近日志）；轮询型等待每次打印当前状态和已等待时长；某步失败立即报告
- 超过 5 分钟无新输出时主动检查进程 / Pod / 资源占用，告诉我"疑似卡住"及依据
- 结束时给汇总表：每步状态和耗时、总耗时、日志路径；失败附关键错误行

## Emoji 约定
进度行、任务状态汇报、检查清单、review 结论统一使用，含义固定；按需使用，每行或每个列表项最多一个，放在行首
- 只在聊天回复和进度输出里用；commit message、PR 标题、代码和注释里不用 emoji
- 只用下表里的单字符 emoji，不用带变体选择符（U+FE0F）的组合字符（如 ⚠️ ⏭️ ⏸️ ℹ️），避免终端宽度计算错误导致错位

| 类别 | Emoji |
|---|---|
| 状态 | ⏳ 进行中 / ✅ 成功 / ❌ 失败 / 🟡 完成但有异常 / ⏩ 跳过 / 🔁 重试中 / 💤 暂停 / 🛑 已中止 / ⏰ 超时 / ❓ 状态未知 |
| 信息 | 📌 结论 / 重点 / 💡 建议或提示 / 🔍 证据依据（日志行、Event） / 📝 后续待办或未验证项 / 📄 日志或文件路径 |
| 需要我介入 | 🙋 需要我批准或等待批准 / 👉 需要我手动操作 / ❗ 重要必看 |
| 操作风险 | 💥 破坏性操作（删除、覆盖、drain） / 🔒 凭据或安全相关 / 🧪 测试验证 / 🚀 部署发布 / 🧹 清理 |
| 主题标记 | 🐛 Bug / 🔥 热修复 / 📦 依赖或镜像 / 🐳 容器 / 🔀 分支合并 / 🌍 生产或非 kind 集群 / 📊 指标或统计 / 📈 性能提升 / 📉 性能下降或资源降低 / 🔗 链接 |

主题标记同样遵守每行最多一个；与状态标记同时适用时，优先用状态标记

## 测试环境：Google Cloud Shell
- Docker 构建 / 运行、拉镜像、装包试验、验证安装脚本等需要干净隔离环境的测试，优先在 Google Cloud Shell 里执行，不污染本机；用法见 `cloud-shell` skill
- Cloud Shell 内的测试操作可直接执行，不受下方「SSH 与远程主机」批准条款限制；但不在里面存放凭据、token 或公司内网信息
- ❗ **不创建任何付费资源**：不执行 `gcloud compute / container / run / functions / sql / ...` 的 create / deploy，不 `gcloud services enable`，不建 GCS bucket / Artifact Registry 仓库，不往 GCR / AR 推镜像，不创建项目、不动 billing；需要时先说明可能的费用并问我

## 需要我批准的操作
- 通用要求：执行前列出完整命令和作用对象（主机 / context / namespace / 路径），等我明确批准；每次批准只对当次操作有效，不能延用到后续操作
- 只读操作（查看日志、cat、ls、kubectl get/describe/logs/top 等）可直接执行

### Kubernetes
- 操作集群前先 `kubectl config current-context` 确认当前 context
- kind 本地集群（context 以 `kind-` 开头）可直接修改
- 其他集群的变更操作需要批准：apply / create / delete / patch / edit / scale / rollout restart / drain / cordon / helm install / upgrade / uninstall 等
- 不修改 `~/.kube/config`，不切换 context，除非我要求
- 变更类命令显式带 `--context` 和 `-n`，不依赖当前默认 context / namespace
- 控制输出量：`kubectl logs` 默认带 `--tail` 或 `--since`；大列表用 `-l` 过滤、`-o jsonpath` / `custom-columns` 只取需要的字段

### SSH 与远程主机
- 通过 ssh / scp / rsync 对远程主机做任何修改或删除需要批准：写文件、rm、mv、改配置、重启服务、安装包等
- 修改本地 SSH 配置需要批准：`~/.ssh/config`、`known_hosts`、`authorized_keys`、密钥文件

### AI 任务与数据
- 删除或覆盖模型文件、checkpoint、数据集目录需要批准
- kill、重启或缩容正在运行的训练 / 推理任务（TrainJob、PyTorchJob、推理 Deployment 等）需要批准
- 不把模型权重、HF token、API key 写进镜像、代码或 Git

### 代码依赖
- 新增第三方依赖前先问我；优先用标准库和项目已有依赖

## 代码与提交
- 跟随项目现有风格（命名、注释语言、目录结构），无先例时注释用中文
- Go：`gofmt` / `goimports`；项目有 golangci-lint 配置就跑一遍；错误用 `fmt.Errorf("...: %w", err)` 包装上下文
- 提交前先跑测试，通过后再 commit
- 每次 commit 前**必须**先执行 `/code-review` 审查待提交的改动，不论改动大小、不得跳过；再用 `git status` + `git diff --staged` 逐项确认：
  - 只包含本次任务相关的改动，没有顺手改的无关文件或格式化噪音
  - 没有调试代码（临时 print / log、注释掉的代码、TODO 占位）、临时文件、日志或大文件
  - 没有凭据、token、内网地址等敏感信息
  - 生成文件（`zz_generated.*`、CRD、clientset）与源码同步，已重新生成而非手改
  - 逻辑正确性：边界条件、错误处理、并发 / 幂等问题
- review 发现问题先修复或告诉我，不带着问题提交；提交前给我简短的 review 结论（✅ / 🟡 项）和拟提交的文件列表
- commit message 遵循 Conventional Commits（feat/fix/refactor/test/docs/chore）
- commit 不加 Co-Authored-By，PR 描述不加 Claude 署名

## 按需加载的规范
- `~/.claude/rules/`：Operator / Controller、VS Code 插件（按文件路径自动加载）
- `~/.claude/skills/`：`ai-infra`（训练 / 推理 / GPU 调度 / 模型存储）、`infra-troubleshoot`（排障清单）、`mfa-login`（Teleport / JumpServer 用 cotp 自动过 MFA）、`dbhub`（经 DBHub MCP 查库与配置管理）、`cloud-shell`（Google Cloud Shell 测试环境）；相关任务开始前先调用
- tsh 过期或 JumpServer 需要 MFA 时，先用 `mfa-login` 自动登录；自动登录失败再让我手动处理
