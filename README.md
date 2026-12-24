# claude-skills

个人使用的 [Claude Code](https://docs.claude.com/en/docs/claude-code) skills 和全局配置。除 `global/` 外，每个子目录是一个 skill，整个仓库作为插件软链接到 `~/.claude/skills/` 即可生效。

| Skill | 说明 |
|---|---|
| [autoflow](autoflow/) | 用 [autoflow](https://github.com/fqix/autoflow) 执行或新增配置驱动的终端自动化流程：自动应答交互式命令、多步编排、批量执行、ssh ProxyCommand、浏览器登录、OTP 账号和密码管理 |
| [teleport](teleport/) | 自动完成 Teleport（`tsh login`）的 MFA 登录，排查 kubectl 经 Teleport 访问集群的问题；底层调用 autoflow |
| [jumpserver](jumpserver/) | 自动完成 JumpServer SSH 的 MFA 登录并复用连接；底层调用 autoflow |
| [dbx](dbx/) | 通过 [DBX](https://github.com/t8y2/dbx) 的 MCP 安全查库（选连接、先看结构、只读、控制行数、UTC 时区），以及核对 DBX 里的连接和 MCP 权限 |
| [theseus](theseus/) | 通过 [Theseus](https://github.com/fqix/theseus) 的 MCP 查看 Kubernetes 集群（选连接、判断结果是否完整、只读、Secret 打码），以及管理 Theseus 里的连接、自动登录和 MCP 权限 |
| [envs](envs/) | 多套 Kubernetes 部署环境的清单（`envs.toml`：接入方式、namespace、登录方式、数据库源、MQ / Redis 等组件），按环境名检查访问、查部署版本、对比两个环境的镜像并列出相差的提交 |
| [ai-infra](ai-infra/) | 分布式训练、推理部署、GPU 调度、模型存储相关代码与配置的规范（Kubeflow Trainer、torchrun、Volcano、HAMi、vLLM / SGLang） |
| [infra-troubleshoot](infra-troubleshoot/) | Kubernetes / GPU / 训练 / 推理故障的排障清单：调度、GPU、containerd、Cilium、NCCL、OOM |
| [remote-linux](remote-linux/) | 两套免费的远程 Linux 环境，按需选用：Google Cloud Shell（原生 amd64、root 和 docker，跑命令、传文件、tmux 后台任务，不创建付费资源）和 OpenShift Dev Spaces（含红帽 Developer Sandbox，登录、执行命令、用 podman 跑容器、时间限制、调整资源、接入 VS Code） |
| [container-image](container-image/) | 容器镜像：用 skopeo 不拉取就查看（tag、digest、平台、大小）、在仓库之间复制和同步（多架构、保持 digest）、经 Cloud Shell 或 Dev Spaces 把公开镜像同步到私有仓库、导出离线包、登录私有仓库，用 podman 构建和试运行，导入 kind / containerd，排查拉不到镜像 |
| [commit-check](commit-check/) | git commit 前的检查流程：测试、`/code-review`、暂存区扫描（凭据、内网地址、调试代码、大文件、生成文件同步）、review 结论、Conventional Commits 且不加署名 |
| [repo-setup](repo-setup/) | 按统一约定检查和配置自己的 GitHub 仓库（合并方式、规则集、Actions 权限、Dependabot），接入 [fqix/.github](https://github.com/fqix/.github) 里公共的 `/lgtm` `/approve` 合并工作流 |

## 安装

```bash
git clone https://github.com/fqix/claude-skills.git ~/github/claude-skills
mkdir -p ~/.claude/skills
ln -sfn ~/github/claude-skills ~/.claude/skills/my-skills
```

整个仓库是一个名为 `my-skills` 的插件（[.claude-plugin/plugin.json](.claude-plugin/plugin.json)），放在 `~/.claude/skills/` 下就会加载，不用经过 marketplace。skill 的名称带插件前缀，例如 `my-skills:autoflow`；下文为了简短省略前缀。

- 用 `claude plugin details my-skills@skills-dir` 查看加载了哪些 skill。
- 只想要其中几个时，删掉 `plugin.json` 的 `skills` 里不需要的目录；新增 skill 时也要在这里加一行。写成 `"."` 不会识别（Claude Code 2.1.354 实测）。
- 修改 skill 后，在已打开的会话里运行 `/reload-plugins`，或者开新会话。
- 以前是每个 skill 单独软链接的，先删掉那些旧链接，避免同一个 skill 出现两份。

### 全局配置（可选）

`global/` 是我自己的全局指令、按路径加载的规则和 hook，内容是个人习惯（中文回复、审批约定、进度输出格式等），按需参考或替换成你自己的：

| 文件 | 软链到 | 说明 |
|---|---|---|
| [global/CLAUDE.user.md](global/CLAUDE.user.md) | `~/.claude/CLAUDE.md` | 用户级指令：工作方式、进度输出与 Emoji 约定、需要批准的操作（K8s、SSH、Cloud Shell、Git / GitHub、AI 任务、依赖）、提交规范；skill 由 Claude Code 按描述触发，这里不重复列出 |
| [global/rules/](global/rules/) | `~/.claude/rules` | 按 `paths` 匹配文件后才加载的规则：Go、Operator / Controller、VS Code 插件 |
| [global/hooks/](global/hooks/) | `~/.claude/hooks` | PreToolUse hook：`git commit` 前跑 commit-check 的暂存区扫描，有 ❌ 项就拦住；kubectl / oc / helm 变更落在非 kind 集群时弹确认框 |

```bash
mkdir -p ~/.claude
# 已有的真实文件 / 目录先改名备份；ln -sfn 遇到真实目录会把链接建到目录里面，而不是替换它
for f in CLAUDE.md rules hooks; do
  [ -e ~/.claude/$f ] && [ ! -L ~/.claude/$f ] && mv ~/.claude/$f ~/.claude/$f.bak-$(date +%Y%m%d%H%M%S)
done
ln -sfn ~/github/claude-skills/global/CLAUDE.user.md ~/.claude/CLAUDE.md
ln -sfn ~/github/claude-skills/global/rules ~/.claude/rules
ln -sfn ~/github/claude-skills/global/hooks ~/.claude/hooks
```

hook 软链后还要在 `~/.claude/settings.json` 里注册才会运行。下面三项和 `CLAUDE.user.md` 里的规则配套，合并进你自己的 settings：

```json
{
  "attribution": { "commit": "", "pr": "", "sessionUrl": false },
  "permissions": {
    "ask": [
      "Bash(git push *--force*)",
      "Bash(git push -f*)",
      "Bash(git push * -f*)",
      "Bash(git push * +*)"
    ]
  },
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [{ "type": "command", "command": "~/.claude/hooks/guard.py" }]
      }
    ]
  }
}
```

- `attribution`：关掉 Claude Code 默认加的 `Co-Authored-By` 和 PR 署名。
- `permissions.ask`：force push 弹确认框。
- `hooks`：`guard.py` 只按字面解析命令，是兜底而不是保证；经 ssh、脚本文件或别名间接执行的命令看不到，它依赖同仓库的 `commit-check/scripts/staged-scan.py`。

- 软链后 `CLAUDE.md` 和 rules 都能正常加载：rules 只在读到匹配 `paths` 的文件后才进入上下文。
- 仓库里的文件名用 `CLAUDE.user.md` 而不是 `CLAUDE.md`，避免在本仓库里工作时又被当作目录级 CLAUDE.md 重复加载。
- 改全局指令时直接改仓库里的文件；如果某个编辑器用「写临时文件再改名」的方式保存 `~/.claude/CLAUDE.md`，软链会被换成普通文件，可以用 `[ -L ~/.claude/CLAUDE.md ] || echo "已不是软链"` 检查。

`ai-infra` 和 `infra-troubleshoot` 中「先问我」「遵循全局 CLAUDE.md 的批准规则」等措辞，默认你在 `~/.claude/CLAUDE.md` 里有自己的审批约定。

## autoflow

### 依赖

- [autoflow](https://github.com/fqix/autoflow)，macOS 或 Linux：
  ```bash
  curl -fsSL https://raw.githubusercontent.com/fqix/autoflow/main/install.sh | sh
  ```
  默认装到 `~/.local/bin`；也可以 `go install github.com/fqix/autoflow/cmd/autoflow@latest`。skill 里的升级命令带了 `--dir ~/go/bin`（我本机的安装位置），装在别处的话改成你的目录，否则会装出第二份。

### 要点

- skill 按某个 autoflow 版本写（开头注明了版本号），执行前会先核对本机版本。主文件只留常用流程和秘密的规则，OTP / 密码 / KeePass、编排语法、浏览器登录、容器等拆在 `references/`，用到时再读。
- 配置放在 `~/.config/autoflow/`，只写秘密的来源、不写值，也不进 Git。
- OTP 账号启用了主密钥、而当前环境拿不到密钥时，skill 要求 Claude 把命令交给用户在终端里运行，不许绕过（不读钥匙串里的密钥、不让用户把密钥贴进对话）。是否配置免输入（`otp_key`）由用户决定。

## teleport、jumpserver

两个 skill 共用同一份 autoflow 配置和下面的准备步骤；更换密码和 OTP 种子、KeePass 报错的处理写在 `autoflow` skill 的 `references/keepass.md`，所以要和 `autoflow` skill 一起安装。

### 依赖

- autoflow，安装见上面 [autoflow](#autoflow) 一节
- autoflow v0.11.0 起：密码和 TOTP 密钥存在 KeePass 数据库（KDBX 文件）里，由 autoflow 自己读写，KeePassXC 也能打开同一个文件；不需要安装 KeePass 程序（v0.8.0～v0.10.0 用的是 gopass 库，已移除）
- macOS（钥匙串）或 Linux（Secret Service，需要 `secret-tool`）：存 KeePass 数据库的口令
- `tsh`（Teleport 客户端）

### 初始化

1. 写 autoflow 配置：把下面的内容存为 `~/.config/autoflow/10-mfa.yaml`，按本机环境修改 proxy、用户名、ssh 别名。这个文件只写秘密的来源，不写值，也不进 Git。
   ```yaml
   version: 1

   vars:
     tsh_proxy: teleport.example.com:443
     tsh_user: alice

   inventory:
     jms-all: [jms-dev, jms-test]          # ~/.ssh/config 里的 JumpServer 别名

   secrets:
     keepass_pw:   {keychain: {service: autoflow, account: keepass}}   # KeePass 数据库的口令
     teleport_pw:  {keepass: {entry: teleport}}                        # 条目的 Password
     teleport_otp: {keepass: {entry: teleport, otp: true}}             # 条目 otp 字段里的种子
     jms_otp:      {keepass: {entry: jumpserver, otp: true}}

   keepass:
     key: keepass_pw          # 数据库默认在 ~/.local/share/autoflow/secrets.kdbx，要换位置加 file: ...

   flows:
     teleport:
       desc: Teleport tsh login (password + OTP)
       check: {run: "tsh status", ok: 'Valid until', not_ok: 'EXPIRED', expires: 'Valid until:\s+(.+?) \['}
       steps:
         - interact:
             run: [tsh, login, --mfa-mode=otp, "--proxy={{.vars.tsh_proxy}}", "--user={{.vars.tsh_user}}"]
             answers:
               - {expect: 'Enter password for Teleport user', send: teleport_pw}
               - {expect: 'Enter an OTP code from a device', send: teleport_otp}
             fail: ['(?i)invalid|access denied|locked']
           timeout: 90s

     jms:
       desc: JumpServer ControlMaster connection (later ssh calls reuse it without MFA)
       params:
         host: {desc: ssh alias, allow_from: jms-all, default: jms-dev}
       guards: [{ssh_direct: "{{.params.host}}"}]
       check: {run: [ssh, -O, check, "{{.params.host}}"]}
       steps:
         - interact:
             run: [ssh, -fN, -o, ControlMaster=auto, -o, ControlPersist=12h, "{{.params.host}}"]
             answers:
               - {expect: '\[[^\]]*Code\]:\s*$', send: jms_otp}
             fail: ['Permission denied', 'continue connecting \(yes', 'Select MFA Option']
           timeout: 60s
   ```
2. 把 KeePass 数据库的口令存进系统密钥库（自己定一个口令，用 KeePassXC 打开数据库时也用它）。两条命令都会提示输入，避免口令留在 shell 历史里：
   ```bash
   security add-generic-password -s autoflow -a keepass -l 'autoflow KeePass passphrase' -w   # macOS
   secret-tool store --label 'autoflow KeePass passphrase' service autoflow account keepass    # Linux
   ```
3. 建 KeePass 数据库（KDBX 4、Argon2d；文件已存在时什么都不改）：
   ```bash
   autoflow keepass init
   ```
4. 写入密码和 TOTP 种子，条目名要和配置里的 `{keepass: {entry: ...}}` 一致。值从终端读（不回显、输入两次）或从管道读，不走命令行参数：
   ```bash
   autoflow keepass set teleport                                 # Teleport 密码
   autoflow keepass set teleport --field otp --force             # Teleport 的 otpauth:// 链接
   pbpaste | autoflow keepass set jumpserver --field otp         # JumpServer 的 otpauth:// 链接，macOS 上从剪贴板读
   ```
   也可以在 KeePassXC 里建条目：种子放在 KeePassXC 的 TOTP 设置里，数据库的密钥派生要选 Argon2d（autoflow 打不开 Argon2id）。autoflow 从 `otp` 字段读种子，建好后用下一步的 `autoflow secrets check` 确认验证码是 6 位；读不到就改用上面的 `autoflow keepass set ... --field otp`。用 autoflow 写入前先在 KeePassXC 里关掉数据库：autoflow 只能发现在它写入那一瞬间发生的保存，KeePassXC 之后再保存旧状态会把改动盖掉。
5. 自检：
   ```bash
   autoflow lint && autoflow secrets check && autoflow check teleport
   ```

### 原理

- **Teleport**：`tsh` 没有传入 OTP 的参数，只能从终端读取。autoflow 在 pty 里运行 `tsh login --mfa-mode=otp`，应答 `Enter password for Teleport user` 和 `Enter an OTP code from a device` 两个提示。
- **JumpServer**：koko 先做公钥认证，再用 keyboard-interactive 询问 `[OTP Code]: `。autoflow 在 pty 里运行 `ssh -fN` 建立 ControlMaster 主连接并应答 OTP，有效期内后续 ssh 都复用这条连接。`ssh_direct` guard 用 `ssh -G` 解析实际目标，经过 ProxyJump / ProxyCommand 的连接一律拒绝，再加上别名白名单，防止把凭据交给其他主机。
- 每个提示默认只应答一次，命中失败输出立即中止且不重试，避免反复输错导致锁号。

密码和 TOTP 密钥都放在同一台机器上。它们在 KeePass 数据库里是加密的，但数据库的口令放在钥匙串里免输入（`keepass.key`），所以这台机器上的第二因素实际上只靠系统钥匙串（登录密码）来保护；钥匙串里的条目还能被以你身份运行的任何进程静默读取。不想这样的话，去掉配置里的 `keepass.key`，autoflow 每次会在终端询问口令（或者存口令时加 `-T ""`，每次读取都弹窗确认）。数据库文件放进同步目录时，口令要足够长：文件被拷走后可以离线暴力破解。请自行评估是否可以接受。

## dbx

### 依赖

- [DBX](https://github.com/t8y2/dbx) 桌面应用，以及它安装的 `~/.dbx/bin/dbx-mcp`，注册为 Claude Code MCP server：`claude mcp add --scope user dbx -- ~/.dbx/bin/dbx-mcp`；skill 中的行为说明按 dbx-mcp 0.4.154 核对
- Python 3（`dbx-info.py` 只用标准库）

### 要点

- 连接和 MCP 权限都在 DBX 桌面应用里管理；密码用 AES-256-GCM 加密后存进本地库，密钥在系统钥匙串，不会明文落盘
- MCP 权限从未配置时**默认可写**，所有连接、所有工具都开放：在「设置 → MCP」里设为只读，并限定允许的连接和工具
- `dbx-info.py`：以只读方式打开 DBX 的本地库，概览连接（密码是否加密、`time_zone` 参数）和 MCP 权限，并提示风险；不输出密码
- 查询用 `dbx_query`（只接受单条只读语句），默认只返回 100 行，最多 1000 行

## theseus

### 依赖

- [Theseus](https://github.com/fqix/theseus) 桌面应用，以及它安装的 `~/.theseus/bin/theseus-mcp`，注册为 Claude Code MCP server：`claude mcp add --scope user theseus -- ~/.theseus/bin/theseus-mcp`；skill 中的行为说明按 Theseus 0.11.0 的源码核对

### 要点

- 连接和 MCP 权限都在 Theseus 桌面应用里管理；凭据加密保存，密钥在系统钥匙串里
- MCP 默认最严：只读，一个连接都不开放，Secret 的值打码
- 需要 MFA 的环境，把 autoflow 的登录命令写进连接的「连接命令」，登录过期后会自动重新登录
- 和 `envs` 的分工：日常查看用 Theseus；查部署版本、对比两个环境用 `envs.py`，Theseus 里没有的环境用它给出的 kubectl 前缀

## envs

### 依赖

- Python ≥ 3.11（`envs.py` 用标准库 `tomllib`）、`kubectl`、`git`
- 环境清单 `~/.config/envs/envs.toml`，参照 [envs/envs.example.toml](envs/envs.example.toml) 新建；里面是内网主机名、namespace 等，放在仓库外，不入库

### 要点

- 清单里每个 `[[envs]]` 是一套环境，`description` 写清楚是哪套环境，Claude 按环境名选，不凭印象拼主机和 namespace
- 环境里的组件（Kafka、RabbitMQ、Redis 等）写成 `[[envs.components]]`：类型、地址、用途、访问方式；不写密码，只写凭据在哪里
- 接入方式有两种：本机 `kubeconfig` / `context`，或者 `ssh` 到跳板机上执行 kubectl（JumpServer 后面的集群）；登录失效时按清单里的 `login` 走 `teleport` / `jumpserver` skill
- `envs.py` 对集群只执行 `kubectl get`。`diff` 按 Deployment 名对齐两个环境、比较镜像 tag；tag 以 `-<短提交号>` 结尾且本机有同名仓库时，列出谁落后、差哪些提交
- 不提供包装 kubectl 的命令：变更要原样写出完整命令，这样批准规则和 `guard.py` 才看得到

## remote-linux

`SKILL.md` 只写怎么选和共同约束，两套环境的用法分别在 `references/` 里，用到时再读。

### 依赖

- Google Cloud Shell：本机安装并登录 [gcloud CLI](https://cloud.google.com/sdk/docs/install)（`gcloud auth login`），首次 `gcloud cloud-shell ssh` 会生成 `~/.ssh/google_compute_engine`。Cloud Shell 本身免费，默认每周 50 小时配额
- OpenShift Dev Spaces：`kubectl`、只用来登录的 `oc`（`brew install openshift-cli`），以及一个账号，例如免费的 [Developer Sandbox](https://developers.redhat.com/developer-sandbox)

### 要点

- `gcloud cloud-shell ssh --command` 不传递远端退出码（总是 0），非交互执行也不加载 login profile（`go` 不在 PATH）；`cs.sh run` 用标记行回传退出码，并从 login shell 取 PATH
- `cs.sh run --env A,B` 把本机环境变量经 ssh 的标准输入带过去，不进命令行、不写磁盘
- 从不传 `--authorize-session`，Cloud Shell 里拿不到本机 gcloud 凭据，也就无法在里面创建 GCP 资源
- Cloud Shell 非交互会话 40 分钟后结束，只有 `$HOME`（5 GB）持久；长任务用 `cs.sh bg` 放进 tmux，并用 `status` / `logs` 跟进
- Dev Spaces 的登录信息写在单独的 `~/.kube/devspaces.config`，不动 `~/.kube/config`；token 24 小时过期，重新登录要在浏览器里授权。登录之外都用 `kubectl`
- Developer Sandbox 在 IDE 里 30 分钟没有操作就停（`kubectl exec` 不算操作）、连续运行 12 小时删 Pod、账号 30 天到期删数据，不适合跑常驻服务

## container-image

### 依赖

- [skopeo](https://github.com/containers/skopeo)（`brew install skopeo`）和 `jq`：查看、复制、同步、导出镜像都靠它，不需要 docker 守护进程
- 构建和试运行用 [podman](https://podman.io)（`brew install podman`，再 `podman machine init` / `start`）；需要原生 amd64 或干净 Linux 机器时按 `remote-linux` skill 放到 Cloud Shell
- 可选：`kind`（把镜像装进本地集群）
- 可选：`image-sync.sh` 依赖 `remote-linux` skill 和本机的 autoflow（密码存在 `autoflow pass` 里）；Cloud Shell 里缺 skopeo 时会自动安装，Dev Spaces 要用自带 skopeo 的镜像

### 要点

- 在 macOS 上 skopeo 默认按本机平台 `darwin/arm64` 找镜像，多数镜像没有：查看时加 `--override-os linux --override-arch <架构>`，复制时加 `--all`
- 判断「是不是同一个镜像」比 digest，不比 tag：`skopeo inspect --raw … | skopeo manifest-digest /dev/stdin` 与平台无关
- 写镜像仓库（复制、同步、推送、删除）和改远程节点都要先批准；仓库密码不进命令行参数，用 `skopeo login` 或 autoflow 的 flow
- `image-sync.sh <源> <目标>` 把公开镜像推到私有仓库，数据不经过本机，并输出实时速度。`--via cloudshell`（默认）送过去的是 `autoflow pass` 里的登录，`--via devspaces` 只送 10 分钟有效的临时令牌，都不落盘；目标 tag 已存在且内容不同时默认拒绝。本机拉公开镜像超时或被限流时，也用它中转后再拉

## commit-check

### 依赖

- Python ≥ 3.8（`staged-scan.py` 只用标准库）、git

### 要点

- `staged-scan.py [--msg "<message>"]`：只读扫描暂存区新增的行和文件，匹配到凭据时只报位置和规则名，不打印内容；有 ❌ 项时退出码为 1
- 不想进公开仓库的敏感词（公司域名、内部主机名等）写在 `commit-check/patterns.local`，每行一个 Python 正则，该文件已被 `.gitignore` 忽略
- 「必须调用」和「不加 Co-Authored-By」这两条硬规则仍写在全局 CLAUDE.md 里：skill 按需加载，没触发时规则不能跟着失效

## 测试

```bash
python3 -m unittest discover tests
```

只用标准库和 git，不访问网络和集群：检查 `guard.py` 会拦哪些命令、`staged-scan.py` 的规则、插件清单和 README 是否列全、文档里的相对链接、脚本语法和参数检查。CI（[.github/workflows/ci.yml](.github/workflows/ci.yml)）在 Linux 和 macOS 上跑同样的测试，外加 shellcheck。新增 skill 时要同时改 `plugin.json` 和上面的表格，漏了测试会失败。

## License

[MIT](LICENSE)
