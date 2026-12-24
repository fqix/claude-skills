#!/bin/bash
# 在远程环境里用 skopeo 把公开镜像同步到私有仓库，数据不经过本机，并输出实时速度。
#
#   image-sync.sh <源镜像> <目标镜像> [--via cloudshell|devspaces] [--workspace <名字>] [--overwrite]
#   image-sync.sh docker.io/library/ubuntu:26.04 registry.cn-beijing.aliyuncs.com/gh-mirror/ubuntu:26.04
#
# --via        在哪里执行：cloudshell（默认，Google Cloud Shell）或 devspaces（OpenShift Dev Spaces 工作区）
# --workspace  Dev Spaces 工作区名；只有一个在运行时不用写
# --overwrite  允许覆盖内容不同的已有 tag（先征得用户同意），默认拒绝
#
# 目标仓库的用户名和密码取自本机的 autoflow pass：用 URL 等于目标仓库地址的那个条目（阿里云是 aliyun-cr）。
#   cloudshell  用户名和密码经 cs.sh run --env 作为环境变量送过去，登录文件放在内存盘，退出时删除。
#   devspaces   密码只在本机换一个临时令牌（仅限目标仓库的读写），送过去的只有令牌；只支持阿里云，令牌 10 分钟过期。
# 退出码：0 成功或目标已是同一个镜像；1 同步失败或拒绝覆盖；2 用法错误或环境没准备好；4 登录被拒绝。
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
CS=$HERE/../../remote-linux/scripts/cs.sh
DS_KUBECONFIG=$HOME/.kube/devspaces.config

die() { local rc=$1; shift; echo "❌ $*" >&2; exit "$rc"; }

src='' dst='' via=cloudshell workspace='' overwrite=no
while [ $# -gt 0 ]; do
  case $1 in
    -h|--help) sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    --overwrite) overwrite=yes ;;
    --via|--workspace) [ $# -ge 2 ] || die 2 "$1 缺少值"; [ "$1" = --via ] && via=$2 || workspace=$2; shift ;;
    -*) die 2 "未知选项：$1" ;;
    *) if [ -z "$src" ]; then src=$1; elif [ -z "$dst" ]; then dst=$1; else die 2 "多余的参数：$1"; fi ;;
  esac
  shift
done
[[ $via = cloudshell || $via = devspaces ]] || die 2 "--via 只能是 cloudshell 或 devspaces"
re='^[a-z0-9.-]+\.[a-z]+(:[0-9]+)?/[a-z0-9._/-]+:[A-Za-z0-9_][A-Za-z0-9._-]*$'
[[ $src =~ $re && $dst =~ $re ]] || die 2 "镜像要写全名 <仓库地址>/<路径>:<tag>，用法见 --help"

registry=${dst%%/*}
entry=$(autoflow pass list --json |
  jq -r --arg url "$registry" '.[] | select(.url == $url and .password) | "\(.name) \(.user // "")"')
[ -n "$entry" ] || die 2 "autoflow pass 里没有 URL 是 $registry 的密码，先在终端运行 autoflow pass add <名字> --user <用户名> --url $registry"
[ "$(wc -l <<<"$entry")" -eq 1 ] || die 2 "autoflow pass 里有多个条目的 URL 是 $registry：$(cut -d' ' -f1 <<<"$entry" | xargs)"
read -r name user <<<"$entry"
[ -n "$user" ] || die 2 "autoflow pass 的条目 $name 没有用户名，运行 autoflow pass edit $name --user <用户名>"
read_pass() { pass=$(autoflow pass show "$name") && [ -n "$pass" ] || die 2 "读不出 autoflow pass 的条目 $name"; }

via_cloudshell() {
  read_pass
  echo "⏳ 在 Cloud Shell 执行，用条目 $name 登录 $registry"
  REG_USER=$user REG_PASS=$pass "$CS" run --env REG_USER,REG_PASS \
    "bash -c \"\$(echo $(base64 <"$HERE/image-sync-remote.sh" | tr -d '\n') | base64 -d)\" image-sync $src $dst $overwrite"
}

# 用密码换一个只能读写目标仓库的临时令牌，存进 token
get_token() {
  local repo hdr realm service resp
  repo=${dst#*/}; repo=${repo%:*}
  hdr=$(curl -sSI -m 15 "https://$registry/v2/" | tr -d '\r' | grep -i '^www-authenticate:') || die 2 "连不上 $registry"
  realm=$(sed -E 's/.*realm="([^"]+)".*/\1/' <<<"$hdr"); service=$(sed -E 's/.*service="([^"]+)".*/\1/' <<<"$hdr")
  [[ $realm =~ ^https://[a-z0-9.-]+\.aliyuncs\.com/ ]] || die 2 "--via devspaces 只支持阿里云，这个仓库的认证地址是：$realm"
  read_pass
  esc() { local v=${1//\\/\\\\}; printf %s "${v//\"/\\\"}"; }
  resp=$(printf 'user = "%s:%s"\n' "$(esc "$user")" "$(esc "$pass")" |
    curl -sS -m 20 -K - --get "$realm" --data-urlencode "service=$service" --data-urlencode "scope=repository:$repo:pull,push") ||
    die 1 "连不上阿里云的认证服务 $realm"
  token=$(jq -r '.token // .access_token // empty' <<<"$resp" 2>/dev/null) || token=
  [ -n "$token" ] || die 4 "阿里云没有返回令牌，核对 autoflow pass 里 $name 的密码，不要反复重试"
}

via_devspaces() {
  local ws ws_name id container
  ws=$(kubectl --kubeconfig "$DS_KUBECONFIG" --request-timeout=20s get devworkspace -o json) ||
    die 2 "连不上 Dev Spaces 集群；登录过期时按 remote-linux skill 重新授权"
  ws=$(jq -r --arg w "$workspace" '.items[] | select(.status.phase == "Running" and ($w == "" or .metadata.name == $w))
    | [.metadata.name, .status.devworkspaceId, ([.spec.template.components[] | select(.container)][0].name)] | join(" ")' <<<"$ws")
  [ -n "$ws" ] || die 2 "没有运行中的工作区${workspace:+ $workspace}"
  [ "$(wc -l <<<"$ws")" -eq 1 ] || die 2 "有多个运行中的工作区，用 --workspace 指定：$(cut -d' ' -f1 <<<"$ws" | xargs)"
  read -r ws_name id container <<<"$ws"
  get_token
  echo "⏳ 在 Dev Spaces 工作区 $ws_name 执行，用条目 $name 换到的临时令牌（10 分钟内有效）"
  kubectl --kubeconfig "$DS_KUBECONFIG" exec -i "deploy/$id" -c "$container" -- \
    bash -c 'read -r REG_TOKEN; export REG_TOKEN; exec bash -c "$0" image-sync "$@"' \
    "$(cat "$HERE/image-sync-remote.sh")" "$src" "$dst" "$overwrite" <<<"$token"
}

rc=0; "via_$via" || rc=$?
[ $rc -eq 0 ] && echo "✅ 同步完成，总耗时 ${SECONDS}s" || echo "❌ 同步失败（退出码 $rc）" >&2
exit $rc
