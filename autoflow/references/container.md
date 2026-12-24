# 容器镜像 ghcr.io/fqix/autoflow

- 官方镜像是 `ghcr.io/fqix/autoflow`，有 amd64 和 arm64。标签：每次发版的 `:vX.Y.Z` 和 `:latest`，以及跟随 main 分支的 `:main`。要可复现就写具体版本，不要用 `:latest` 或 `:main`。
- 镜像内容：`debian:trixie-slim` 上的 autoflow 二进制，带 shell、`ssh`、CA 证书和密钥库；入口是一个先处理密钥库、再启动 autoflow 的脚本，用法和直接运行 autoflow 一样，以非 root 用户（uid 10001）运行，配置从 `/config` 读取（`AUTOFLOW_CONFIG=/config`）。
  ```bash
  docker run --rm -v "$PWD/flows":/config:ro -e VPN_SEED ghcr.io/fqix/autoflow:v0.14.0 run <flow>
  ```
- 容器里和本机不一样的地方，写 flow 时要按这个来：
  - 系统密钥库是 gnome-keyring，默认不启动：
    - 给了密钥库密码才启动：`-e AUTOFLOW_KEYRING_PASSWORD`（不带值，传宿主机上已有的变量），或 `AUTOFLOW_KEYRING_PASSWORD_FILE` 指向挂进去的文件。启动后 `keychain`、`otp`、`pass` 来源、`autoflow otp` / `autoflow pass` 和 OTP 主密钥的用法与 Linux 桌面一致。
    - 密钥库在 `/home/autoflow/.local/share/keyrings`：挂一个卷才能保留，例如 `-v autoflow-keyring:/home/autoflow/.local/share/keyrings`；不挂卷时容器退出就没了。
    - 这个密码是卷里内容的唯一保护，按秘密对待：不写进命令行、compose 文件或镜像，Claude 也不要替用户设定或读取它。
    - 密码不对时入口脚本以退出码 2 退出，报 `the keyring did not unlock`。
    - 不给密码就没有密钥库：秘密用 `env` 或 `command` 来源，TOTP 验证码用 `totp` 来源、种子来自前两者之一。
    - 另一条路是存储文件：`-e AUTOFLOW_STORE_FILE=/store/autoflow.json -v autoflow-store:/store`，再用不带值的 `-e AUTOFLOW_OTP_KEY` 传主密钥。OTP 账号和密码存在这个文件里，不需要密钥库；见 [secrets.md](secrets.md) 的「存储文件」。
  - 没带 Chromium，browser step 用不了；也没有剪贴板和屏幕，`--qr` 只能读挂载进去的图片文件（v0.14.0 起）。容器里添加 OTP 账号也可以用 `docker run -it ... otp add <名字>`，由用户在自己的终端里输入种子。
  - 含 `handoff` 的 flow 要 `docker run -it`，由用户在自己的终端里运行。
  - 挂载进去的配置和其他文件要让 uid 10001 读得到，否则报 `permission denied`。
  - 长时间运行的容器加 `--init`：autoflow 作为 1 号进程不回收孤儿进程。
- 秘密的值不要写在命令行里（`-e VAR=值` 会进 shell 历史）：用不带值的 `-e VAR` 传递宿主机上已有的变量，或者用编排系统的 secret 注入（Kubernetes secret、CI 的 secret 变量）。
- 自己构建用仓库根目录的 `Dockerfile`：`docker build -t autoflow --build-arg VERSION=$(git describe --tags --always) .`。构建环境访问不了 `proxy.golang.org` 时加 `--build-arg GOPROXY=direct` 或一个镜像代理地址；Google Cloud Shell 上的 `docker build` 就属于这种情况（实测）。
- 按用户的全局规则，在本机用 podman 构建和试运行（`podman build`、`podman run`，`-t`、`--build-arg`、`-e`、`-v` 写法与 docker 相同，见 `container-image` skill）。不要手动往任何仓库推镜像。镜像的发布由 autoflow 仓库的 `Image` 工作流完成：推送到 main 发布 `:main`，推送 `v*` tag 发布带版本号的标签和 `:latest`。

## 报错对照

| 现象 | 处理 |
|---|---|
| 容器里报 `permission denied`，读不了 `/config` | 镜像以 uid 10001 运行，挂载的配置只有属主可读。放宽文件权限，不要改成以 root 运行来绕过 |
| 容器里 `keychain` / `otp` 来源报 `Cannot autolaunch D-Bus without X11 $DISPLAY`，或找不到 `secret-tool` | 密钥库没启动：容器没拿到密钥库密码（`AUTOFLOW_KEYRING_PASSWORD` / `_FILE`）。让用户提供密码，或改用 `env` / `command` / `totp` 来源，见上面的密钥库说明 |
| 容器启动即退出码 2，报 `autoflow-entrypoint: the keyring did not unlock` | 密钥库密码和卷里已有的密钥库对不上。让用户核对密码；不要删卷重建来绕过，那会丢掉里面的全部秘密 |
