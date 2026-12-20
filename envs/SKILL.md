---
name: envs
description: 管理多套部署环境（dev / test / staging / 预发 / 联调等 Kubernetes 环境）：维护环境清单 envs.toml（每个环境怎么接入、哪个 namespace、怎么登录、对应哪个数据库源、有哪些 MQ / Redis 等组件及其地址），按环境名检查能否访问、查某个环境部署了哪个版本、对比两个环境的镜像并列出相差的提交。凡是提到某个具体环境名、「环境上是不是最新代码」「两个环境一样吗」「某环境同步了没」「部署的是哪个版本 / 镜像」，要到某个环境看 Pod / 日志 / 事件、查某个环境的数据库，要找或连某个环境的 Kafka / RabbitMQ / RocketMQ / Redis 等中间件（地址、topic、消费组、key），环境登录失效，或者要新增 / 修改环境，都应使用，即使用户没说集群名或 namespace。
---

# envs：多环境清单与版本对比

环境清单是一个 TOML 文件，每个 `[[envs]]` 描述一套环境：怎么接入（本机 kubeconfig，或先 ssh 到跳板机）、namespace、登录方式、对应的数据库源，以及环境里的组件（MQ、Redis 等中间件）。本 skill 分两部分：
1. **使用**：按环境名拿到正确的接入方式，查版本、对比环境。
2. **配置**：新增或修改环境。

脚本：`~/.claude/skills/envs/scripts/envs.py`（下文简称 `envs.py`），需要 Python ≥ 3.11。对集群只执行 `kubectl get`。

| 命令 | 作用 |
|---|---|
| `envs.py list` | 列出每个环境的说明、kubectl 前缀、登录方式、数据库连接名、组件 |
| `envs.py check [环境 ...]` | 检查能否访问，默认检查全部；失败时给出该环境的登录方式，退出码 2 |
| `envs.py versions <环境> [--filter 正则]` | 该环境各 Deployment 的镜像 tag、digest、就绪情况 |
| `envs.py diff <环境A> <环境B> [--filter 正则]` | 对比两个环境的镜像；tag 不同时列出两边的 digest 和相差的提交 |

清单默认在 `~/.config/envs/envs.toml`，所有命令都可以在子命令前加 `--config FILE` 换一个文件。

## 开始前：弄清有哪些环境

先执行 `envs.py list`。环境名、主机、namespace 都以它的输出为准，不要凭印象拼。它会告诉你：
- 每个环境的 `description`：是哪套环境、怎么更新、是不是生产
- kubectl 前缀：后面直接接子命令。经 ssh 的环境是 `ssh -o BatchMode=yes <主机> "kubectl ... <子命令>"`
- 登录方式：访问失败时按它登录
- 数据库：这个环境对应的 DBX 连接名
- 组件：这个环境里每个 MQ、Redis 等中间件的类型、地址、用途和访问方式

## 使用规范

**选对环境**
- 用户点名了环境，就用清单里对应的那一个。
- 没点名，而清单里有多套环境时，先问用户，不要自己挑一个。查错环境得到的结论是错的。
- `description` 标明生产 / 线上的环境，只在用户明确要求时才操作。

**只读与变更**
- `envs.py` 只读。其他只读操作（get / describe / logs / top / events）优先用 Theseus MCP 里同名的连接，规范见 `theseus` skill；Theseus 里没有这个连接时（不是没有开放），用 `list` 给出的前缀自己拼命令，可以直接执行。
- 变更（apply、delete、patch、edit、scale、rollout restart、删 Pod 等）按全局 CLAUDE.md 的批准规则走：不是 kind 集群的，先列出完整命令和作用对象，等用户批准。
- 变更命令要原样写出来执行，不要包进脚本、函数、别名或变量，否则用户和检查命令的 hook 都看不到实际执行了什么。
- 不改 `~/.kube/config`，不切 context。每条命令都带上前缀里的 `--kubeconfig` / `--context` / `-n`，不依赖默认 context 或残留的 `KUBECONFIG` 环境变量。
- `kubectl logs` 带 `--tail` 或 `--since`；大列表用 `-l` 或 `custom-columns` 收窄。

**登录失效**
- `check` 或其他命令访问失败时，输出里会带上该环境的登录方式，一般指向 `teleport` 或 `jumpserver` skill。按对应 skill 的流程走，不要让用户手输 OTP。
- 先 check，已经满足就不要重复登录。登录失败不要反复重试，连续失败可能锁账号。

**查库**
- 环境的 `db` 是 DBX 的连接名，查库时作为 `dbx_query` 等工具的 `connection_name`，查库规范见 `dbx` skill。环境没有写 `db` 时，先问用户用哪个连接。

**组件（MQ、Redis 等）**
- 地址、topic、消费组、访问方式以 `list` 的输出为准。同一种组件在不同环境里地址不同，一个环境里也可能有几套，不要把一个环境的地址用到另一个环境。清单里没有的组件先问用户，不要从 Service 名字猜。
- 多数组件只能在集群内访问。优先在已有的 Pod 里 `kubectl exec` 用现成的客户端；需要临时起探测 Pod 时，起和删都是变更，先给用户看命令、等批准，用完删掉。
- 只读查看可以直接做：topic 列表、offset、消费组 lag、队列长度，Redis 的 `INFO`、`TTL`、`TYPE`、读单个 key。
- 会改状态的操作先等批准：发消息、重置或提交 offset、删 topic / 队列、清空队列，Redis 的 `SET` / `DEL` / `EXPIRE` / `FLUSH*`。
- 看消息内容时用自己的临时消费组，不要用业务消费组，否则会抢走业务消息或移动它的 offset。
- Redis 不用 `KEYS *`（会阻塞实例），用 `SCAN` 带 `COUNT` 和 `MATCH`。
- 密码不进清单，也不进对话：清单的 `access` 只写凭据在哪里（哪个 Secret、哪个密码库条目）。取密码时在同一条命令里直接传给客户端，不要打印出来。

**命令写法**
- 经 ssh 的环境：远端命令整体放进双引号，jsonpath 里的双引号要转义。
- zsh 下 `custom-columns=...containers[0]...` 要加单引号，否则 `[0]` 会被当作通配符，报 `no matches found`。
- 把前缀存进变量再 `$K get pod`，zsh 不会按空格拆开，会报 `no such file or directory`；要复用就写成函数。

## 查版本、对比两个环境

```bash
~/.claude/skills/envs/scripts/envs.py versions <环境>
~/.claude/skills/envs/scripts/envs.py diff <环境A> <环境B>
~/.claude/skills/envs/scripts/envs.py diff <环境A> <环境B> --filter '^myapp-api$'
```

`diff` 按 Deployment 名对齐两边，比较 Pod 模板里第一个容器的镜像 tag。怎么看结果：
- `✅` tag 一致，两边的 Pod 都已就绪，并且跑在模板镜像上。
- `🟡` tag 一致，但有 Pod 还在旧镜像上或没有就绪，说明正在滚动或卡住了。过一会儿再跑一次；还卡着就看 Pod 的 Events。
- `❌` 版本不一致：tag 不同，或者 tag 相同但模板里固定的 digest 不同。下面会列出两边实际运行的 digest。
- `❓` 只有一边有这个 Deployment。

tag 不同、tag 以 `-<短提交号>` 结尾、并且清单里设了 `repo_root` 时，脚本会到 `<repo_root>/<Deployment 名>` 这个本机仓库里判断谁落后，并列出相差的提交（找不到提交时会先 `git fetch` 一次）。

汇报时给出两边的 tag，说清楚谁落后几个提交，并列出相差提交里和用户关心的功能有关的那几条。

读结果时注意：
- 脚本只看 Deployment，不看 StatefulSet / DaemonSet；多容器的 Pod 只比第一个容器。
- 模板写成 `tag@sha256:…` 固定了 digest 时，Pod 的 `status.image` 只显示镜像 ID，要用 `imageID` 里的 digest 判断，脚本已经这样处理。
- tag 相同不等于内容相同：tag 可以被重新推送。要确认是同一个镜像就比 `versions` 里的 digest。镜像是原样同步到另一个仓库的，digest 不变，可以跨仓库比较；各自重新构建的，digest 一定不同。
- 核对某个提交是否已经部署：`git -C <仓库> merge-base --is-ancestor <要找的提交> <tag 里的提交> && echo 已包含`。

## 配置管理

清单放在仓库外的 `~/.config/envs/envs.toml`。里面有内网主机名、namespace 等信息：不要提交，也不要把其中的内容抄进本 skill、README 或其他会入库的文件。示例见 skill 目录下的 `envs.example.toml`。

**顶层字段**（都可选）
- `filter`：`versions` / `diff` 默认只看名字匹配这个正则的 Deployment。
- `repo_root`：本机代码仓库的根目录，用来比较提交先后。

**`[[envs]]` 字段**
- 必填：`id`（环境名，命令里用它）、`namespace`
- 接入方式，至少写一个：
  - `ssh`：`~/.ssh/config` 里的别名，kubectl 在这台主机上执行（JumpServer 后面的跳板机等）
  - `kubeconfig`：本机 kubeconfig 文件，不能和 `ssh` 同时写
  - `context`：kubeconfig 里的 context；和 `ssh` 一起写时是远端主机上的 context
- 建议填：`description`，写清楚是哪套环境、怎么更新、是不是生产，选环境时靠它
- 可选：`login`（访问失败时怎么登录，写成一句话）、`db`（对应的 DBX 连接名）

**`[[envs.components]]` 字段**：环境里的组件，写在所属 `[[envs]]` 块的后面，每个组件一块
- 必填：`id`（环境内唯一，如 `kafka`、`redis-cache`）、`type`（kafka / rabbitmq / rocketmq / redis / elasticsearch / minio 等，自由填写）
- 可选：`address`（host:port，多个节点用逗号分隔）、`description`（做什么用，常用的 topic、消费组、db 编号、key 前缀）、`access`（从哪里能访问、协议和认证方式、探测用的镜像、凭据在哪里）
- 不写密码。`password` 之类的字段脚本不认，会报错。
- 写了不认识的字段脚本会报错，避免拼错的 `context` 被悄悄忽略而连到别的集群。

**新增或修改环境**
1. 向用户确认接入方式、namespace 和登录方式；能从 `~/.ssh/config`、kubeconfig 里查到的先自己查。组件的地址可以用 `kubectl get svc` 找候选，但应用实际连的是哪一套要向用户确认，或者从应用配置里核实（配置里可能有明文密码，只取地址相关的行，不要整段打印）。
2. 编辑 `~/.config/envs/envs.toml`，只改需要的块。
3. 校验：`envs.py list` 看解析结果和 kubectl 前缀对不对，再 `envs.py check <环境>` 确认能访问。

## 排障

| 现象 | 处理 |
|---|---|
| `没有找到环境清单` | 还没建清单：参照 `envs.example.toml` 建 `~/.config/envs/envs.toml`，内容要问用户 |
| `check` 失败，ssh 报 `Permission denied` 或卡在 OTP | JumpServer 主连接不在，按输出里的登录方式走 `jumpserver` skill |
| `check` 失败，报证书过期、`Unauthorized` 或要求登录 | Teleport 等会话过期，按输出里的登录方式走 `teleport` skill |
| 偶发 `etcdserver: request timed out`，或某次特别慢 | 集群 API 自己慢，不是登录问题；隔一会儿重试，仍然不行再告诉用户 |
| `kubectl 没有任何输出` 或 `No resources found` | 清单里的 `namespace` 写错了，或者经跳板机时请求超时、退出码却是 0；先重试一次，再核对 namespace |
| `kubectl 的输出不是 JSON` | 跳板机在输出前打印了横幅或提示；手工执行一次前缀命令看原始输出 |
| `diff` 提示本机没有仓库 | `repo_root` 下没有和 Deployment 同名的仓库，只能比较 tag 和 digest；需要提交差异就让用户指出仓库位置 |
