#!/bin/bash
# 由 image-sync.sh 送到 Cloud Shell 或 Dev Spaces 里执行，不要直接运行。参数：源镜像 目标镜像 是否覆盖（yes / no）
# 目标仓库的认证来自环境变量：REG_TOKEN（临时令牌），或 REG_USER + REG_PASS（登录，长时间复制时 skopeo 会自动续期）。
set -euo pipefail
s=$1 d=$2 overwrite=$3
w=$(mktemp -d /dev/shm/image-sync.XXXXXX); mon=
trap '[ -z "$mon" ] || kill "$mon" 2>/dev/null; rm -rf "$w"' EXIT
trap 'exit 129' HUP INT TERM

command -v skopeo >/dev/null || {
  echo "⏳ 安装 skopeo ..."
  { sudo apt-get update -qq && sudo apt-get install -y -qq --no-install-recommends skopeo; } >"$w/apt" 2>&1 || { tail -5 "$w/apt" >&2; exit 2; }
}
command -v jq >/dev/null || { echo "❌ 缺 jq" >&2; exit 2; }
echo "✅ $(skopeo --version)"

inspect_auth=() dest_auth=()
if [ -n "${REG_TOKEN:-}" ]; then
  inspect_auth=(--registry-token "$REG_TOKEN") dest_auth=(--dest-registry-token "$REG_TOKEN")
else
  export REGISTRY_AUTH_FILE=$w/auth.json
  printf %s "$REG_PASS" | skopeo login --username "$REG_USER" --password-stdin "${d%%/*}" >/dev/null 2>"$w/err" || {
    cat "$w/err" >&2
    if grep -qiE 'invalid username/password|unauthorized|too many (failed )?login' "$w/err"; then echo "❌ 目标仓库拒绝登录" >&2; exit 4; fi
    echo "❌ 登录目标仓库失败，不是密码被拒绝" >&2; exit 1
  }
fi
unset REG_TOKEN REG_USER REG_PASS

mb() { awk -v b="$1" 'BEGIN {printf "%.1f", b / 1e6}'; }
net() { awk 'NR > 2 && $1 != "lo:" {r += $2; t += $10} END {printf "%d %d\n", r, t}' /proc/net/dev; }   # 收、发总字节数
src_raw() { skopeo inspect --raw --no-creds "docker://$1"; }
dst_raw() { skopeo inspect --raw ${inspect_auth[@]+"${inspect_auth[@]}"} "docker://$d"; }
copy() { skopeo copy --quiet --preserve-digests --retry-times 3 ${dest_auth[@]+"${dest_auth[@]}"} "$@"; }

src_raw "$s" >"$w/src"; want=$(skopeo manifest-digest "$w/src")
have=
if dst_raw >"$w/dst" 2>"$w/err"; then have=$(skopeo manifest-digest "$w/dst")
elif ! grep -qiE 'manifest unknown|name unknown|not found' "$w/err"; then cat "$w/err" >&2; exit 1; fi
[ "$have" != "$want" ] || { echo "✅ 目标已是同一个镜像：$want"; exit 0; }

# index/ 是 skopeo 的 dir: 目录格式，去掉证明后的索引从这里写到目标 tag
list='' strip=''
if jq -e .manifests "$w/src" >/dev/null; then
  list=1
  for m in $(jq -r '.manifests[].digest' "$w/src"); do src_raw "${s%:*}@$m"; echo; done >"$w/all"
  # 阿里云不接受空配置类型的清单（新版 BuildKit 的构建证明），其他仓库照原样复制
  if [[ ${d%%/*} = *.aliyuncs.com ]] && jq -e -s 'any(.[]; .config.mediaType == "application/vnd.oci.empty.v1+json")' "$w/all" >/dev/null; then
    strip=1; mkdir "$w/index"; echo "Directory Transport Version: 1.1" >"$w/index/version"
    jq -c '.manifests |= map(select(.annotations["vnd.docker.reference.type"] != "attestation-manifest"))' "$w/src" >"$w/index/manifest.json"
    want=$(skopeo manifest-digest "$w/index/manifest.json")
    echo "🟡 阿里云不接受这个镜像附带的构建证明，只复制平台镜像；索引的 digest 会和源不同"
    [ "$have" != "$want" ] || { echo "✅ 目标已是同一个镜像：$want"; exit 0; }
  fi
else cp "$w/src" "$w/all"; fi

if [ -n "$have" ]; then
  [ "$overwrite" = yes ] || { echo "❌ 目标 tag 已存在且内容不同：现有 $have，应为 $want。确认要覆盖时加 --overwrite" >&2; exit 1; }
  echo "🟡 将覆盖现有 tag，原 digest $have"
fi

# 所有平台的层去重后相加
total=$(jq -s '[.[] | .layers[]? | {digest, size}] | unique_by(.digest) | map(.size) | add // 0' "$w/all")
echo "⏳ 复制 $s -> $d，共 $(mb "$total") MB"
read -r r0 t0 < <(net); start=$(date +%s)
(
  r=$r0 t=$t0 last=$start
  while sleep 10 >/dev/null 2>&1; do   # 不占用标准输出，否则结束后 ssh / exec 还要等它
    read -r r1 t1 < <(net); now=$(date +%s); n=$((now - last))
    echo "⏳ 已用 $((now - start))s  下载 $(mb $(((r1 - r) / n))) MB/s  上传 $(mb $(((t1 - t) / n))) MB/s  已上传 $(mb $((t1 - t0))) / $(mb "$total") MB"
    r=$r1 t=$t1 last=$now
  done
) & mon=$!
rc=0
if [ -n "$strip" ]; then
  for m in $(jq -r '.manifests[].digest' "$w/index/manifest.json"); do
    copy --src-no-creds "docker://${s%:*}@$m" "docker://${d%:*}@$m" || { rc=$?; break; }
  done
  [ $rc -ne 0 ] || copy --multi-arch index-only "dir:$w/index" "docker://$d" || rc=$?
else copy ${list:+--all} --src-no-creds "docker://$s" "docker://$d" || rc=$?; fi
sec=$(($(date +%s) - start)); [ $sec -gt 0 ] || sec=1
kill "$mon" 2>/dev/null || true; mon=
read -r r1 t1 < <(net)
echo "📊 传输 ${sec}s  下载 $(mb $((r1 - r0))) MB，平均 $(mb $(((r1 - r0) / sec))) MB/s  上传 $(mb $((t1 - t0))) MB，平均 $(mb $(((t1 - t0) / sec))) MB/s"
[ $rc -eq 0 ] || { echo "❌ 复制失败（退出码 $rc）" >&2; exit 1; }
dst_raw >"$w/dst"; have=$(skopeo manifest-digest "$w/dst")
[ "$have" = "$want" ] || { echo "❌ digest 不一致：应为 $want，目标 $have" >&2; exit 1; }
echo "✅ 目标 digest 核对一致：$want"
