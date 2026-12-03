#!/bin/bash
# DBHub 启动包装：把 dbhub.toml 中引用的 ${VAR} 从 macOS 钥匙串取出来设成环境变量，再执行后面的命令。
# 这样配置文件里只写 password = "${DBHUB_DEV_PASSWORD}"，密码不再明文落盘。
#
# 钥匙串条目：service=dbhub，account=变量名。录入（-w 不带值会提示输入，不进 shell 历史）：
#   security add-generic-password -s dbhub -a DBHUB_DEV_PASSWORD -w
#
# 用法（作为 MCP server 的 command，后面接原来的启动命令）：
#   dbhub-launch.sh --config=/path/dbhub.toml -- npx -y @bytebase/dbhub@2.1.0 --transport stdio --config=/path/dbhub.toml
set -euo pipefail

config=""
while [ $# -gt 0 ]; do
  case "$1" in
    --config=*) config="${1#--config=}"; shift ;;
    --) shift; break ;;
    *) echo "dbhub-launch: 未知参数 $1（命令前要用 -- 分隔）" >&2; exit 2 ;;
  esac
done
[ -n "$config" ] || { echo "dbhub-launch: 缺少 --config=" >&2; exit 2; }
[ $# -gt 0 ] || { echo "dbhub-launch: 缺少要执行的命令" >&2; exit 2; }
config="${config/#\~/$HOME}"
[ -f "$config" ] || { echo "dbhub-launch: 配置文件不存在：$config" >&2; exit 2; }

# 与 DBHub v2.1.0 findUnresolvedEnvVars 一致：解析 TOML 后，只在 [[sources]] 的字符串值里找 ${NAME}
# （注释和 [[tools]] 中的内容不参与）；已在环境中设置的变量不覆盖
if ! vars=$(python3 -I - "$config" <<'PY'
import re, sys, tomllib
pat = re.compile(r"\$\{([^}]+)\}")
found = []
def visit(x):
    if isinstance(x, str):
        found.extend(m.group(1) for m in pat.finditer(x))
    elif isinstance(x, list):
        for i in x: visit(i)
    elif isinstance(x, dict):
        for i in x.values(): visit(i)
try:
    with open(sys.argv[1], "rb") as f:
        visit(tomllib.load(f).get("sources", []))
except (OSError, tomllib.TOMLDecodeError) as e:
    print(f"dbhub-launch: {e}", file=sys.stderr)
    sys.exit(1)
print("\n".join(dict.fromkeys(found)))
PY
); then
  echo "dbhub-launch: 解析配置失败：$config" >&2
  exit 1
fi
for v in $vars; do
  if [[ ! "$v" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
    echo "dbhub-launch: 变量名 $v 不能作为环境变量名" >&2
    exit 1
  fi
  [ -n "${!v+x}" ] && continue
  if ! val="$(security find-generic-password -s dbhub -a "$v" -w 2>/dev/null)"; then
    # stdout 是 MCP 协议通道，提示只能写 stderr
    echo "dbhub-launch: 钥匙串中没有 service=dbhub account=$v" >&2
    exit 1
  fi
  export "$v=$val"
done
unset val

exec "$@"
