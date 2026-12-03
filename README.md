# claude-skills

个人使用的 [Claude Code](https://docs.claude.com/en/docs/claude-code) skills。每个子目录是一个独立 skill，软链接到 `~/.claude/skills/` 即可生效。

| Skill | 说明 |
|---|---|
| [mfa-login](mfa-login/) | 用 [cotp](https://github.com/replydev/cotp) 里的 TOTP 自动完成 Teleport（`tsh login`）和 JumpServer SSH 的 MFA 登录（macOS） |

## 安装

```bash
git clone https://github.com/fqix/claude-skills.git ~/github/claude-skills
ln -s ~/github/claude-skills/mfa-login ~/.claude/skills/mfa-login
```

## mfa-login

### 依赖

- macOS（密码存放在钥匙串，通过 `security` 读取）
- [cotp](https://github.com/replydev/cotp)：`brew install cotp`
- `expect`（macOS 自带）、`tsh`（Teleport 客户端）、OpenSSH ≥ 8.4（需支持 `SSH_ASKPASS_REQUIRE`）

### 初始化

1. 创建配置：
   ```bash
   cp ~/github/claude-skills/mfa-login/config.example.env ~/github/claude-skills/mfa-login/config.env
   ```
   按本机环境修改 `config.env`，它已被 `.gitignore` 忽略。
2. 初始化 cotp：在终端运行一次 `cotp`，设置主密码。
3. 把密码存进钥匙串。`-w` 后不带值，会提示输入，避免密码留在 shell 历史里：
   ```bash
   security add-generic-password -s cotp-master -a "$USER" -w
   security add-generic-password -s teleport -a <teleport 用户名> -w
   ```
4. 添加 OTP 账号，issuer 要与 `config.env` 一致：
   ```bash
   cotp add --issuer Teleport --label <用户名>
   cotp add --issuer JumpServer --label <用户名>
   ```
5. 自检：
   ```bash
   ~/github/claude-skills/mfa-login/scripts/check.sh
   ```

### 原理

- **Teleport**：`tsh` 没有传入 OTP 的参数，只能从终端读取。`tsh-login.exp` 用 expect 应答 `Enter password for Teleport user` 和 `Enter an OTP code from a device` 两个提示。
- **JumpServer**：koko 先做公钥（或密码）认证，再用 keyboard-interactive 询问 `[OTP Code]: `。`jms-ssh.sh` 设置 `SSH_ASKPASS_REQUIRE=force`，让 ssh 把提示交给 `jms-askpass.sh`，由它从 cotp 取验证码。`jms-ssh.sh` 用 `ssh -G` 解析实际连接目标，只对 `JMS_HOSTS` 对应的 JumpServer 地址自动应答，经过 ProxyJump / ProxyCommand 的连接一律拒绝，防止把凭据交给其他主机。配合 `ControlMaster` 使用时，有效期内只需认证一次。

密码和 TOTP 密钥都放在同一台机器上，也就意味着这台机器上的第二因素只靠钥匙串和 cotp 主密码来保护。请自行评估是否可以接受。

## License

[MIT](LICENSE)
