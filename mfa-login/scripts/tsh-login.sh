#!/bin/bash
# 按 config.env 中的 TSH_PROXY / TSH_USER 执行 tsh-login.exp；额外参数原样传给 tsh login。
#   tsh-login.sh
#   tsh-login.sh --proxy=teleport.example.com:443 --user=alice   # 不用配置文件时
set -euo pipefail
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=_config.sh
. "$dir/_config.sh"

args=()
[ -n "${TSH_PROXY:-}" ] && args+=("--proxy=$TSH_PROXY")
[ -n "${TSH_USER:-}" ] && args+=("--user=$TSH_USER")
exec expect "$dir/tsh-login.exp" ${args[@]+"${args[@]}"} "$@"
