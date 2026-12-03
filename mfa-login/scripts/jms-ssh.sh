#!/bin/bash
# 带 cotp 自动 MFA 的 ssh 包装：参数原样传给 ssh。
#   jms-ssh.sh <jumpserver 别名> hostname
#   jms-ssh.sh -fN <jumpserver 别名>      # 只建立 ControlMaster 主连接，供 VS Code / 后续 ssh 复用
#
# 只允许连接 config.env 中 JMS_HOSTS 解析出的 JumpServer 地址，且不允许经过 ProxyJump / ProxyCommand，
# 避免 askpass 把 JumpServer 的密码 / OTP 回答给其他主机。
set -euo pipefail
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=_config.sh
. "$dir/_config.sh"

# 用 ssh -G 解析本次连接实际生效的配置，不自己解析 ssh 参数
effective() { ssh -G "$@" 2>/dev/null; }
field() { awk -v k="$1" '$1 == k { $1 = ""; sub(/^ /, ""); print; exit }'; }

cfg="$(effective "$@")" || { echo "jms-ssh: ssh -G 解析参数失败" >&2; exit 2; }
target="$(field hostname <<<"$cfg"):$(field port <<<"$cfg")"

if [ -n "$(field proxyjump <<<"$cfg")" ] || [ -n "$(field proxycommand <<<"$cfg")" ]; then
  echo "jms-ssh: 拒绝自动应答：连接经过 ProxyJump / ProxyCommand（$target）" >&2
  exit 2
fi

read -ra hosts <<<"${JMS_HOSTS:-}"
allowed=0
for h in ${hosts[@]+"${hosts[@]}"}; do
  hc="$(effective "$h")" || continue
  [ "$(field hostname <<<"$hc"):$(field port <<<"$hc")" = "$target" ] && { allowed=1; break; }
done
if [ "$allowed" -ne 1 ]; then
  echo "jms-ssh: 拒绝自动应答：$target 不是 JMS_HOSTS（${JMS_HOSTS:-<未配置>}）对应的 JumpServer" >&2
  exit 2
fi

export JMS_TARGET_HOST="${target%:*}"
export SSH_ASKPASS="$dir/jms-askpass.sh"
export SSH_ASKPASS_REQUIRE=force
exec ssh "$@"
