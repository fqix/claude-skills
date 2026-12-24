#!/bin/bash
# Google Cloud Shell 测试环境封装：在免费的 Cloud Shell VM 里跑命令、传文件、管理后台任务。
# 从不传 --authorize-session，Cloud Shell 里拿不到本机的 gcloud 凭据。
#
#   cs.sh check                      自检：本机 gcloud、远端规格 / 磁盘 / 工具 / 后台任务
#   cs.sh run '<命令>'               前台执行，实时输出，退出码与远端命令一致（无 TTY、stdin 为空）
#   cs.sh run --env A,B '<命令>'     同上，并把本机环境变量 A、B 带过去：走 ssh 的标准输入，不进命令行、不写磁盘
#   cs.sh push <本地路径> [远端目录]  本地 -> Cloud Shell，落到 <远端目录>/<名字>（默认 ~，相对路径以 ~ 为根）
#   cs.sh pull <远端路径> [本地目录]  Cloud Shell -> 本地，落到 <本地目录>/<名字>（默认 .）
#   cs.sh bg <名字> '<命令>'         在 tmux 里后台执行，日志 ~/.cs-jobs/<名字>.log
#   cs.sh status [名字]              后台任务状态：运行中 / 退出码、已运行时长、最后一行日志
#   cs.sh logs <名字> [行数]         查看后台任务日志尾部（默认 50 行）
#   cs.sh stop <名字>                结束后台任务
#   cs.sh clean                      删除整台 VM 上已停止的容器、悬空镜像，以及已结束任务的记录
#
# 退出码：远端命令的退出码；255 = 连接失败或没拿到远端退出码；2 = 用法错误。
set -uo pipefail

die() { echo "❌ $*" >&2; exit 2; }
command -v gcloud >/dev/null || die "本机没有 gcloud（brew install --cask google-cloud-sdk）"

# 非交互 ssh 不加载 login profile，go 等工具不在 PATH 里；从 login shell 取 PATH（丢弃欢迎横幅）
REMOTE_PRELUDE='[ -z "${CS_ENV:-}" ] || eval "$(printf %s "$CS_ENV" | base64 -d)"; unset CS_ENV
p=$(bash -lc '\''printf "__CS_PATH__%s\n" "$PATH"'\'' 2>/dev/null </dev/null | sed -n "s/^__CS_PATH__//p" | tail -1)
[ -n "$p" ] && export PATH="$p"
cd ~'

# run --env 要带过去的变量，编码成一行；远端先从标准输入读出，再还原成环境变量
env_payload=

b64() { printf '%s' "$1" | base64 | tr -d '\n'; }

# 在远端执行一段 bash 脚本，过滤 gcloud 隧道噪音，并把远端退出码带回来。
# gcloud cloud-shell ssh 本身不传递远端退出码（总是 0），所以用标记行回传。
remote() {
  local script="$1" wrapped
  wrapped="$REMOTE_PRELUDE
CS_CMD=\$(printf '%s' '$(b64 "$script")' | base64 -d)
bash -c \"\$CS_CMD\" </dev/null
printf '__CS_RC__=%d\n' \$?"
  { [ -z "$env_payload" ] || printf '%s\n' "$env_payload"; } \
    | gcloud cloud-shell ssh --command="read -r CS_ENV; export CS_ENV; printf '%s' '$(b64 "$wrapped")' | base64 -d | bash" 2>&1 \
    | awk '
        match($0, /__CS_RC__=[0-9]+$/) {
          pre = substr($0, 1, RSTART - 1); if (pre != "") print pre
          rc = substr($0, RSTART + 10); fflush(); next
        }
        /^Listening on local port \[[0-9]+\]\.$/ || /^Tunnel stopped\.$/ { next }
        /^Automatic authentication with GCP CLI tools in Cloud Shell is disabled/ { next }
        { print; fflush() }
        END { if (rc == "") exit 255; exit rc + 0 }'
  local s=("${PIPESTATUS[@]}")
  if [ "${s[2]}" -eq 255 ] && [ "${s[1]}" -ne 0 ]; then
    echo "❌ gcloud cloud-shell ssh 失败（rc=${s[1]}），检查网络 / gcloud auth login / 周配额" >&2
  fi
  return "${s[2]}"
}

scp_q() {
  local out rc
  out=$(gcloud cloud-shell scp --recurse "$1" "$2" 2>&1 </dev/null); rc=$?
  out=$(printf '%s\n' "$out" | tr -d '\r')
  out=$(printf '%s\n' "$out" | grep -v -E '^(Listening on local port \[[0-9]+\]\.|Tunnel stopped\.)$')
  [ $rc -eq 0 ] && out=$(printf '%s\n' "$out" | grep -v -E '^(/usr/bin/)?scp: Connection closed$')
  [ -n "$out" ] && printf '%s\n' "$out" >&2
  [ $rc -eq 0 ] && echo "✅ 已复制 $1 -> $2" || echo "❌ scp 失败（rc=$rc）" >&2
  return $rc
}

# tmux 会把会话名里的 . 和 : 换成 _，所以任务名不允许它们
check_name() { [[ "${1:-}" =~ ^[A-Za-z0-9_-]+$ ]] || die "任务名只能包含字母、数字、_ -：'${1:-}'"; }

# 远端路径：相对路径以 ~ 为根。远端要靠 shell 展开 ~，路径会不加引号拼进命令，
# 所以只允许白名单字符（pull 额外允许 * ? 通配）
rpath() {
  local re='^~?[A-Za-z0-9._/+@=,-]*$'
  [ "${2:-}" = glob ] && re='^~?[A-Za-z0-9._/+@=,*?-]*$'
  [[ -n "$1" && "$1" =~ $re ]] || die "远端路径只能包含字母、数字和 . _ / + @ = , -（可以 ~ 开头）：'$1'"
  # shellcheck disable=SC2088  # ~ 留给远端 shell 展开
  case "$1" in /*|'~'*) printf '%s' "$1" ;; *) printf '~/%s' "$1" ;; esac
}

cmd="${1:-}"; shift || true
case "$cmd" in
  check)
    acct=$(gcloud config get-value account 2>/dev/null)
    [ -n "$acct" ] && echo "✅ 本机 gcloud $(gcloud version 2>/dev/null | awk 'NR==1{print $NF}')，已登录账号" \
                   || die "gcloud 未登录（让用户执行 gcloud auth login）"
    [ -f ~/.ssh/google_compute_engine ] && echo "✅ ~/.ssh/google_compute_engine 已存在" \
      || echo "🟡 没有 ~/.ssh/google_compute_engine，首次连接时 gcloud 会生成密钥（会改本地 SSH 文件，先征得用户同意）"
    echo "⏳ 连接 Cloud Shell ..."
    remote '
echo "✅ 主机 $(hostname)  $(uname -m)  $(nproc) vCPU  $(free -g | awk "/^Mem:/{print \$2}") GiB 内存"
df -h "$HOME" | awk "NR==2{print \"✅ \$HOME 已用 \" \$3 \" / \" \$2 \"（只有 \$HOME 持久）\"}"
docker version --format "✅ docker client={{.Client.Version}} server={{.Server.Version}}" 2>/dev/null || echo "❌ docker 不可用"
for t in tmux git go python3 kubectl helm kind; do
  command -v "$t" >/dev/null && printf "%s " "$t" || printf "(%s 缺失) " "$t"
done; echo
n=$(ls ~/.cs-jobs/*.sh 2>/dev/null | wc -l); echo "📊 后台任务记录 $n 个"
'
    ;;

  run)
    if [ "${1:-}" = --env ]; then
      [[ "${2:-}" =~ ^[A-Za-z_][A-Za-z0-9_]*(,[A-Za-z_][A-Za-z0-9_]*)*$ ]] || die "用法：cs.sh run --env A,B '<命令>'"
      exports=
      for v in ${2//,/ }; do
        [ -n "${!v+x}" ] || die "本机没有环境变量 $v"
        exports+="export $v=$(printf '%q' "${!v}")"$'\n'
        unset "$v"
      done
      env_payload=$(b64 "$exports"); shift 2
    fi
    [ $# -ge 1 ] || die "用法：cs.sh run [--env A,B] '<命令>'"
    remote "$*"
    ;;

  push)
    [ $# -ge 1 ] || die "用法：cs.sh push <本地路径> [远端目录]"
    [ -e "$1" ] || die "本地不存在：$1"
    dir=$(rpath "${2:-.}") || exit 2
    # 先建目录，保证结果总是 <远端目录>/<basename>（scp -r 在目标不存在时会改名复制）
    # shellcheck disable=SC2088
    [ "$dir" = "~/." ] || remote "mkdir -p $dir" || exit $?
    scp_q "localhost:$1" "cloudshell:$dir/"
    ;;

  pull)
    [ $# -ge 1 ] || die "用法：cs.sh pull <远端路径> [本地目录]"
    src=$(rpath "$1" glob) || exit 2
    mkdir -p "${2:-.}" || exit 2
    scp_q "cloudshell:$src" "localhost:${2:-.}/"
    ;;

  bg)
    [ $# -ge 2 ] || die "用法：cs.sh bg <名字> '<命令>'"
    check_name "$1"; name="$1"; shift
    remote "
set -e
mkdir -p ~/.cs-jobs
if tmux has-session -t 'cs-$name' 2>/dev/null; then echo '❌ 任务 $name 仍在运行，先 stop 或换个名字'; exit 2; fi
rm -f ~/.cs-jobs/'$name'.rc
printf '%s' '$(b64 "$REMOTE_PRELUDE
$*")' | base64 -d > ~/.cs-jobs/'$name'.sh
date +%s > ~/.cs-jobs/'$name'.start
tmux new-session -d -s 'cs-$name' \"bash ~/.cs-jobs/'$name'.sh > ~/.cs-jobs/'$name'.log 2>&1; echo \\\$? > ~/.cs-jobs/'$name'.rc\" \\
  || { rm -f ~/.cs-jobs/'$name'.sh ~/.cs-jobs/'$name'.start; echo '❌ tmux 启动失败'; exit 1; }
echo '⏳ 已在后台启动 $name（tmux 会话 cs-$name），日志 ~/.cs-jobs/$name.log'
"
    ;;

  status)
    [ $# -ge 1 ] && check_name "$1"
    remote "
shopt -s nullglob
now=\$(date +%s); found=0
for f in ~/.cs-jobs/${1:-*}.sh; do
  found=1; n=\$(basename \"\$f\" .sh)
  st=\$(cat ~/.cs-jobs/\$n.start 2>/dev/null || echo \$now); el=\$((now - st))
  if tmux has-session -t \"cs-\$n\" 2>/dev/null; then s='⏳ 运行中'
  elif [ -f ~/.cs-jobs/\$n.rc ]; then rc=\$(cat ~/.cs-jobs/\$n.rc); [ \"\$rc\" = 0 ] && s='✅ rc=0' || s=\"❌ rc=\$rc\"; el=\$(( \$(stat -c %Y ~/.cs-jobs/\$n.rc) - st ))
  else s='❓ 已不在运行且无退出码（VM 可能被回收过）'; fi
  last=\$(tail -n 1 ~/.cs-jobs/\$n.log 2>/dev/null | cut -c1-160)
  printf '%s  %s  %dm%02ds  %s\n' \"\$s\" \"\$n\" \$((el/60)) \$((el%60)) \"\$last\"
done
[ \$found = 1 ] || echo '⏩ 没有后台任务记录'
"
    ;;

  logs)
    [ $# -ge 1 ] || die "用法：cs.sh logs <名字> [行数]"
    check_name "$1"; lines="${2:-50}"; [[ "$lines" =~ ^[0-9]+$ ]] || die "行数必须是数字"
    remote "tail -n $lines ~/.cs-jobs/'$1'.log"
    ;;

  stop)
    [ $# -ge 1 ] || die "用法：cs.sh stop <名字>"
    check_name "$1"
    # kill-session 只给 pane 里的进程发 SIGHUP，docker 守护进程托管的容器不会跟着停
    remote "tmux kill-session -t 'cs-$1' 2>/dev/null && { echo 143 > ~/.cs-jobs/'$1'.rc; echo '🛑 已结束 $1'; } || echo '⏩ $1 不在运行'
c=\$(docker ps -q | wc -l); [ \$c -eq 0 ] || { echo \"🟡 仍有 \$c 个容器在运行（tmux 结束不会停容器），按需 docker stop：\"; docker ps --format '  {{.ID}}  {{.Image}}  {{.Names}}  {{.Status}}'; }"
    ;;

  clean)
    remote '
docker container prune -f >/dev/null && echo "🧹 已删除停止的容器"
docker image prune -f >/dev/null && echo "🧹 已删除悬空镜像"
shopt -s nullglob
for f in ~/.cs-jobs/*.sh; do n=$(basename "$f" .sh)
  tmux has-session -t "cs-$n" 2>/dev/null || { rm -f ~/.cs-jobs/"$n".{sh,log,rc,start}; echo "🧹 已删除任务记录 $n"; }
done
docker system df
'
    ;;

  ""|-h|--help|help) sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//' ;;
  *) die "未知子命令：$cmd（cs.sh help 查看用法）" ;;
esac
