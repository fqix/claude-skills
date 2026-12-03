#!/bin/bash
# JumpServer (koko) SSH 登录用的 SSH_ASKPASS 程序。
# ssh 在 SSH_ASKPASS_REQUIRE=force 时，把每个认证提示作为 $1 传进来，取 stdout 作为回答。
#
# 只能通过 jms-ssh.sh 使用：它校验目标是 JumpServer 后设置 JMS_TARGET_HOST，
# 未设置时本脚本拒绝回答任何提示，避免把 JumpServer 的密码 / OTP 交给其他主机。
#
# 依赖的钥匙串条目（service 名见 config.env）：
#   COTP_KEYCHAIN : cotp 数据库主密码
#   JMS_KEYCHAIN  : JumpServer 登录密码（只有走密码认证时才用到）
set -euo pipefail
# shellcheck source=_config.sh
. "$(dirname "${BASH_SOURCE[0]}")/_config.sh"

prompt="${1:-}"
target="${JMS_TARGET_HOST:-}"

if [ -z "$target" ]; then
  echo "jms-askpass: 未设置 JMS_TARGET_HOST，请通过 jms-ssh.sh 使用" >&2
  exit 1
fi

case "$prompt" in
  *"Code]:"*)
    # koko MFA 提示固定为 "[%s Code]: "，例如 "[OTP Code]: "（pkg/auth/mfa_option.go）
    security find-generic-password -s "$COTP_KEYCHAIN" -w \
      | cotp --password-stdin extract --issuer "$JMS_OTP_ISSUER"
    ;;
  *"@$target's password:"*)
    # OpenSSH 密码提示格式为 "user@host's password: "，只回答发往 JumpServer 的
    security find-generic-password -s "$JMS_KEYCHAIN" -w
    ;;
  *)
    # 其他提示（host key 确认、其他主机的密码等）不自动回答，交给用户处理
    echo "jms-askpass: 未处理的提示: $prompt" >&2
    exit 1
    ;;
esac
