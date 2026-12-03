# shellcheck shell=bash
# 被其他脚本 source：加载 skill 目录下的 config.env（或 $MFA_LOGIN_CONFIG 指定的文件）。
# 只解析 KEY=VALUE 行（允许 export 前缀），不执行文件内容；只接受本 skill 的配置键
# （TSH_* / JMS_* / COTP_* / TELEPORT_KUBECONFIG），其他键忽略；环境中已设置的变量优先。

_mfa_skill_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
_mfa_cfg="${MFA_LOGIN_CONFIG:-$_mfa_skill_dir/config.env}"

if [ -f "$_mfa_cfg" ]; then
  while IFS= read -r _line || [ -n "$_line" ]; do
    _line="${_line%$'\r'}"
    [[ "$_line" =~ ^[[:space:]]*(export[[:space:]]+)?([A-Z_][A-Z0-9_]*)=(.*)$ ]] || continue
    _k="${BASH_REMATCH[2]}"
    _v="${BASH_REMATCH[3]}"
    [[ "$_k" =~ ^(TSH_[A-Z0-9_]+|JMS_[A-Z0-9_]+|COTP_[A-Z0-9_]+|TELEPORT_KUBECONFIG)$ ]] || continue
    # 去掉末尾空白，再去掉成对的首尾引号
    _v="${_v%"${_v##*[![:space:]]}"}"
    if [[ "$_v" =~ ^\"(.*)\"$ ]] || [[ "$_v" =~ ^\'(.*)\'$ ]]; then _v="${BASH_REMATCH[1]}"; fi
    # 展开开头的 ~/
    [[ "$_v" == "~/"* ]] && _v="$HOME/${_v#\~/}"
    [ -z "${!_k+x}" ] && export "$_k=$_v"
  done < "$_mfa_cfg"
fi

# 默认值
export COTP_KEYCHAIN="${COTP_KEYCHAIN:-cotp-master}"
export TSH_KEYCHAIN="${TSH_KEYCHAIN:-teleport}"
export TSH_OTP_ISSUER="${TSH_OTP_ISSUER:-Teleport}"
export JMS_KEYCHAIN="${JMS_KEYCHAIN:-jumpserver}"
export JMS_OTP_ISSUER="${JMS_OTP_ISSUER:-JumpServer}"
unset _line _k _v
