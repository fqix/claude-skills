---
name: kbx
description: 通过 kbx MCP（fqix/kbx 的 kbx-mcp，工具名形如 kbx_get、kbx_describe、kbx_logs、kbx_events，按 connection 选连接）查看 Kubernetes 集群，以及管理 kbx 里的连接和 MCP 权限（允许的连接、读写模式、工具）。凡是要看集群里的资源 / Pod 状态 / 日志 / 事件 / 用量 / Helm release、查某个工作负载跑的镜像或配置、找 CRD 或字段含义，或者新增 / 修改 / 排障 kbx 连接、收紧 MCP 权限、安装或升级 kbx，都应使用，即使用户没提 kbx，只说「看下 dev 环境的 Pod」「这个服务为什么重启」「查一下日志」。会话里没有 kbx 工具、或 kbx 里没有这个连接时，改用 envs skill 的 kubectl 前缀。
---

# kbx：查集群规范与连接管理

kbx 是一个桌面 Kubernetes 客户端，`kbx-mcp` 是它的 MCP server：读 kbx 保存的连接，按 `connection` 选连接访问集群。本 skill 分两部分：
1. **查集群**：怎样安全、准确地用这些工具拿信息。
2. **连接与权限**：都在 kbx 桌面应用里改，这里讲怎么核对。

本 skill 的行为说明对照 kbx 0.2.0 的源码；换版本后，涉及默认值、上限、工具名的结论要重新核对。

## 开始前：弄清有哪些连接

先调用 `kbx_list_connections`。连接名就是其他工具的 `connection`；输出还有访问模式、环境、是不是生产、是不是只读、默认 namespace 和备注。

- 用户点名了环境，就用对应的连接；没点名而有多个相似的连接，先问用户，不要自己挑。查错环境得到的结论是错的。
- `PRODUCTION = yes`，或者备注表明是生产的连接，只在用户明确要求时才查。
- 列表里没有对应的连接时，用环境名作 `connection` 调一次只读工具（例如 `kbx_api_resources`），按报错区分：
  - `unknown connection`：kbx 里没有这个连接，按 `envs` skill 的 kubectl 前缀访问。
  - `is not exposed to MCP`：有这个连接，但用户没有开放。停下来告诉用户，由用户决定是在 kbx 里打开，还是同意改用 kubectl；不要自己改用 kubectl 绕过。

## 查集群规范

**用哪个工具**

| 要做什么 | 工具 |
|---|---|
| 列资源、取一个对象 | `kbx_get`：默认是和 `kubectl get` 一样的表格，`output=yaml` 看完整内容 |
| 看一个对象和它的事件 | `kbx_describe`：YAML 加事件，排障先用它 |
| 看日志 | `kbx_logs`：只取末尾若干行，不能持续跟踪；看上一次退出的容器加 `previous=true`；多容器的 Pod 要写 `container` |
| 看事件 | `kbx_events`：按 `kind` / `name` / `type=Warning` / `since` 过滤，新的在前 |
| 看当前用量 | `kbx_top`：`kind` 是 `nodes` 或 `pods`，依赖 metrics-server |
| 看历史用量 | `kbx_metrics`：依赖集群里的 Prometheus |
| 看 Helm release | `kbx_helm_releases`：要读 Secret，账号没有权限时会失败 |
| 找资源类型、看字段含义 | `kbx_api_resources`、`kbx_explain`，不要凭印象猜 CRD 名和字段 |

**namespace**
- 不写 `namespace` 时用连接的默认 namespace，不是所有 namespace。要说「集群里没有」之前，先用 `all_namespaces=true` 或写明 namespace 再查一次。

**结果是否完整**
- 列表和事件默认 100 条，`limit` 最多 1000；日志默认 200 行，`tail` 最多 2000；单次返回最多 64 KB。
- 输出里说明结果不完整（`the result is incomplete`、`older events may be missing` 等）时，要缩小范围再查（`label_selector`、`field_selector`、`since`），不要把截断后的结果当成全量来下结论。
- 有些网关（例如 Teleport）按权限过滤对象，某一页可能是空的，但后面还有。kbx 会在输出里提示，这不等于没有资源。

**超时**
- `timeout_secs` 默认 15，最多 60。先缩小范围，再调大超时。
- `ssh-kubectl` 模式的连接每个请求都是一次 ssh，比直连慢，大列表会在主机上整个读取：优先写明 namespace 和 selector。

**只读与写操作**
- 生产连接和 `ssh-kubectl` 连接在任何设置下都只读，返回 `KBX_READ_ONLY`。只读是防线，不是许可：不要改用 kubectl 等其他途径绕过。
- 默认没有写工具。用户开放了 `kbx_apply` / `kbx_scale` / `kbx_rollout_restart` / `kbx_delete` 时，仍按全局 CLAUDE.md 的批准规则走：先用 `dry_run=true` 预览，把作用对象和差异给用户看，等批准后再执行。
- `force_conflicts` 会抢走别的管理者（例如 Argo CD、Helm）拥有的字段，只在用户明确同意后使用。

**数据与隐私**
- Secret 的值默认打码，只显示键名和字节数。需要真实值时让用户自己在 kbx 里看，不要换 `kubectl get secret -o yaml` 去取。
- ConfigMap、环境变量、日志不打码，可能有密码或 token：汇报时打码，不写进文件、提交或日志。

**汇报格式**：写明用的连接、namespace、对象名和查询时间，附上关键的日志行或事件；结果被截断过也要说明。

## 连接与权限

由用户在 kbx 桌面应用里修改。配置在 kbx 的数据目录（macOS：`~/Library/Application Support/kbx`）：`config.json` 是连接和权限，`secrets.json` 是加密后的凭据，密钥在系统钥匙串里。不要直接改这两个文件，也不要读取或输出凭据。

**访问模式**

| 模式 | 适合 | 注意 |
|---|---|---|
| `direct` | 本机能访问 API server，或经过代理 | 凭据来自 kubeconfig，支持 exec 插件（例如 `tsh`） |
| `ssh-tunnel` | 跳板机允许端口转发 | 凭据留在本机 |
| `ssh-kubectl` | 堡垒机不允许端口转发（例如 JumpServer） | 在主机上执行 `kubectl get`，始终只读；可以直接用主机上的 kubeconfig |

**登录**
- 需要 MFA 的环境，在连接的「连接命令」里写登录命令，kbx 和 `kbx-mcp` 连接前会执行，登录过期后会再执行一次。配合 `teleport` / `jumpserver` skill 的 flow：
  ```bash
  autoflow check teleport || autoflow run teleport
  autoflow check jms -p host=<ssh 别名> || autoflow run jms -p host=<ssh 别名>
  ```
- 这两个命令以明文保存，不要在里面写密码。命令不能等待输入。
- 连接命令失败后一分钟内不会再执行，避免反复登录锁住账号。看到 `KBX_CONNECT_COMMAND_FAILED` 不要重试，按对应 skill 排查登录。

**MCP 权限**：在「设置 → MCP 访问」里改，`kbx-mcp` 每次调用都重新读取。
- 默认最严：只读，一个连接都不开放；新建的连接也不会自动开放。
- 连接名建议和环境清单（`envs` skill）里的 `id` 一致，用备注写清是哪个环境；备注会给 MCP 客户端看到，不要写密码。
- 生产集群标为「生产」，任何途径都不能从 kbx 修改它。
- 限制只管得住经过 kbx 的请求，开放给 MCP 的连接最好用只读权限的 kubeconfig。

**安装与升级**
- 安装：`curl -fsSL https://raw.githubusercontent.com/fqix/kbx/main/scripts/install.sh | sh`（macOS、Linux）。脚本会核对发布的 `SHA256SUMS`。
- `kbx-mcp` 内置在应用里，从「设置 → 关于 → 安装 kbx-mcp」装到 `~/.kbx/bin/kbx-mcp`。`~/.kbx/bin/kbx-mcp --version` 看版本，应该和应用一致。
- 注册：`claude mcp add --scope user kbx -- ~/.kbx/bin/kbx-mcp`。这会修改用户配置，执行前先列出命令等批准。
- 换了 `kbx-mcp` 或改了工具列表后，已经打开的会话要重启，或在 `/mcp` 里重连 kbx；只改允许的连接不用重连。

## 排障

| 现象 | 处理 |
|---|---|
| 会话里没有 `kbx_*` 工具 | `claude mcp get kbx` 看是否注册、是否 Connected；刚注册或刚升级时重启会话，或在 `/mcp` 里重连 |
| `No connections are exposed to MCP` 或 `KBX_POLICY_DENIED` | 报错是 `unknown connection` 时，见「开始前」；其他情况是连接没有开放，或者工具、资源被限制。告诉用户，不要改用 kubectl 绕过 |
| `KBX_READ_ONLY` | 连接是只读的。给出要执行的命令，由用户决定怎么做 |
| `KBX_CONNECT_COMMAND_FAILED` | 登录命令失败，不要重试；按 `teleport` / `jumpserver` skill 查原因 |
| `KBX_SSH_FAILED` | ssh 连不上主机。`kbx-mcp` 不会弹出密码或 OTP 询问，要先有可用的密钥或 ControlMaster 主连接 |
| `KBX_KEYRING_ACCESS_FAILED` | 读不到钥匙串里的密钥。让用户解锁钥匙串，或打开一次 kbx |
| `KBX_CLUSTER_ERROR` 带 401 / 403 | 401 是登录失效；403 是账号没有这个权限，换一个有权限的 namespace 或资源 |
