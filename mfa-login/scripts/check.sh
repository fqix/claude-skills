#!/bin/bash
# 登录前自检：只读，不输出任何密码 / 验证码。
#   check.sh [jumpserver 的 ssh Host 别名 ...]   # 不带参数时检查 config.env 里的 JMS_HOSTS
set -uo pipefail
# shellcheck source=_config.sh
. "$(dirname "${BASH_SOURCE[0]}")/_config.sh"

skill_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ -f "${MFA_LOGIN_CONFIG:-$skill_dir/config.env}" ]; then echo "✅ 配置 ${MFA_LOGIN_CONFIG:-$skill_dir/config.env}"
else echo "🟡 没有 config.env（从 config.example.env 复制后修改）"; fi
[ -n "${TSH_PROXY:-}" ] && echo "✅ Teleport proxy=$TSH_PROXY user=${TSH_USER:-<未设置>}" || echo "⏩ 未配置 TSH_PROXY"

ok()   { echo "✅ $*"; }
bad()  { echo "❌ $*"; }
warn() { echo "🟡 $*"; }

has_kc() { security find-generic-password -s "$1" >/dev/null 2>&1; }

if command -v cotp >/dev/null; then ok "cotp $(cotp --version 2>/dev/null | awk '{print $2}')"; else bad "cotp 未安装（brew install cotp）"; fi
command -v tsh >/dev/null && ok "tsh $(tsh version 2>/dev/null | awk 'NR==1{print $2}')" || warn "tsh 未安装"
command -v expect >/dev/null && ok "expect" || bad "expect 未安装"

has_kc "$COTP_KEYCHAIN" && ok "钥匙串 $COTP_KEYCHAIN" || bad "钥匙串缺少 $COTP_KEYCHAIN（cotp 主密码）"
has_kc "$TSH_KEYCHAIN"  && ok "钥匙串 $TSH_KEYCHAIN"  || warn "钥匙串缺少 $TSH_KEYCHAIN（Teleport 密码，tsh 登录需要）"
has_kc "$JMS_KEYCHAIN"  && ok "钥匙串 $JMS_KEYCHAIN"  || echo "⏩ 钥匙串无 $JMS_KEYCHAIN（JumpServer 走公钥时不需要）"

cotp_has() {
  security find-generic-password -s "$COTP_KEYCHAIN" -w 2>/dev/null \
    | cotp --password-stdin extract --issuer "$1" >/dev/null 2>&1
}
if command -v cotp >/dev/null && has_kc "$COTP_KEYCHAIN"; then
  cotp_has "$TSH_OTP_ISSUER" && ok "cotp 账号 issuer=$TSH_OTP_ISSUER" || warn "cotp 中没有 issuer=$TSH_OTP_ISSUER"
  cotp_has "$JMS_OTP_ISSUER" && ok "cotp 账号 issuer=$JMS_OTP_ISSUER" || warn "cotp 中没有 issuer=$JMS_OTP_ISSUER"
fi

if command -v tsh >/dev/null; then
  valid=$(tsh status 2>&1 | awk -F'Valid until: *' '/Valid until/{print $2; exit}')
  if [ -z "$valid" ]; then warn "tsh 未登录"
  elif [[ "$valid" == *EXPIRED* ]]; then warn "tsh 已过期：$valid"
  else ok "tsh 有效：$valid"; fi
fi

if [ $# -eq 0 ] && [ -n "${JMS_HOSTS:-}" ]; then
  read -ra _hosts <<<"$JMS_HOSTS"   # 按空白拆分，不做通配展开
  set -- "${_hosts[@]}"
fi
for host in "$@"; do
  if ssh -O check "$host" >/dev/null 2>&1; then ok "$host ControlMaster 存活（复用连接，无需 MFA）"
  else echo "⏩ $host 无存活主连接（下次连接会走 MFA）"; fi
done
