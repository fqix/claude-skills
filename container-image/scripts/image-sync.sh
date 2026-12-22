#!/bin/bash
# 在 Google Cloud Shell 里用 autoflow + skopeo 把公开镜像同步到私有仓库，数据不经过本机。
#
#   image-sync.sh <源镜像> <目标镜像> [--overwrite]
#   image-sync.sh docker.io/library/ubuntu:26.04 registry.cn-beijing.aliyuncs.com/gh-mirror/ubuntu:26.04
#
# 目标仓库的用户名和密码取自本机的 autoflow pass：用 URL 等于目标仓库地址的那个条目（阿里云是 aliyun-cr）。
# 它们经 cs.sh run --env 作为环境变量送进 Cloud Shell：不写磁盘、不进命令行参数；skopeo 的登录文件放在
# 内存盘 /dev/shm，退出时删除。
# 目标 tag 已存在且内容不同时默认拒绝；--overwrite 允许覆盖（先征得用户同意）。
# 退出码：0 成功或目标已是同一个镜像；2 用法错误或取不到凭据；其他见 autoflow（4 = 登录被拒绝）。
set -uo pipefail

AUTOFLOW_VERSION=v0.13.0
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
CS=$HERE/../../cloud-shell/scripts/cs.sh

die() { echo "❌ $*" >&2; exit 2; }

# 输出在 Cloud Shell 里执行的脚本。参数：源镜像 目标镜像 目标仓库地址 是否覆盖（yes / no）
remote_script() {
  cat <<REMOTE
set -euo pipefail
export PATH=\$HOME/.local/bin:\$PATH
command -v skopeo >/dev/null || { echo '⏳ 安装 skopeo ...'; sudo apt-get update -qq; sudo apt-get install -y -qq --no-install-recommends skopeo >/dev/null; }
command -v autoflow >/dev/null || { echo '⏳ 安装 autoflow ...'; curl -fsSL https://raw.githubusercontent.com/fqix/autoflow/$AUTOFLOW_VERSION/install.sh | sh -s -- --version $AUTOFLOW_VERSION; }
echo "✅ \$(autoflow --version)，\$(skopeo --version)"
work=\$(mktemp -d /dev/shm/image-sync.XXXXXX)
trap 'rm -rf "\$work"' EXIT
trap 'exit 129' HUP INT TERM
export REGISTRY_AUTH_FILE=\$work/auth.json
echo $(base64 < "$HERE/image-sync.yaml" | tr -d '\n') | base64 -d > "\$work/flow.yaml"
autoflow run image-sync -c "\$work/flow.yaml" -p src=$1 -p dst=$2 -p registry=$3 -p overwrite=$4
REMOTE
}

main() {
  local src='' dst='' overwrite=no a
  for a in "$@"; do
    case $a in
      -h|--help) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
      --overwrite) overwrite=yes ;;
      -*) die "未知选项：$a" ;;
      *) if [ -z "$src" ]; then src=$a; elif [ -z "$dst" ]; then dst=$a; else die "多余的参数：$a"; fi ;;
    esac
  done
  local re='^[a-z0-9.-]+\.[a-z]+(:[0-9]+)?/[a-z0-9._/-]+:[A-Za-z0-9_][A-Za-z0-9._-]*$'
  [[ $src =~ $re && $dst =~ $re ]] || die "镜像要写全名 <仓库地址>/<路径>:<tag>，用法见 --help"

  local registry=${dst%%/*} entry name user pass
  entry=$(autoflow pass list --json |
    jq -r --arg url "$registry" '.[] | select(.url == $url and .password) | "\(.name) \(.user // "")"')
  [ -n "$entry" ] || die "autoflow pass 里没有 URL 是 $registry 的密码，先在终端运行 autoflow pass add <名字> --user <用户名> --url $registry"
  [ "$(wc -l <<<"$entry")" -eq 1 ] || die "autoflow pass 里有多个条目的 URL 是 $registry：$(cut -d' ' -f1 <<<"$entry" | xargs)"
  read -r name user <<<"$entry"
  [ -n "$user" ] || die "autoflow pass 的条目 $name 没有用户名，运行 autoflow pass edit $name --user <用户名>"
  pass=$(autoflow pass show "$name") && [ -n "$pass" ] || die "读不出 autoflow pass 的条目 $name"

  echo "⏳ 用条目 $name 的登录，在 Cloud Shell 执行 autoflow：$src -> $dst"
  REG_USER=$user REG_PASS=$pass \
    "$CS" run --env REG_USER,REG_PASS "$(remote_script "$src" "$dst" "$registry" "$overwrite")"
  local rc=$?
  if [ $rc -eq 0 ]; then echo "✅ 同步完成，耗时 ${SECONDS}s"; else echo "❌ 同步失败（退出码 $rc）" >&2; fi
  exit $rc
}

[ "${BASH_SOURCE[0]}" != "$0" ] || main "$@"
