#!/usr/bin/env python3
"""按环境名查看和对比多套 Kubernetes 环境里的部署版本（只读）。

环境清单是一个 TOML 文件，每个环境一个 [[envs]] 块，格式见 skill 目录下的
envs.example.toml。默认读 ~/.config/envs/envs.toml，可用 --config 指定别的文件。

用法:
  envs.py list                    列出环境，以及各自的 kubectl 前缀、登录方式、数据库、组件
  envs.py check [环境 ...]        检查能否访问（默认全部环境）
  envs.py versions <环境>         该环境各 Deployment 的镜像和就绪情况
  envs.py diff <环境A> <环境B>    对比两个环境的镜像；tag 不同时列出相差的提交

versions / diff 可加 --filter <Deployment 名正则>，默认用配置里的 filter。

对集群只执行 kubectl get；tag 不同且本机仓库里找不到提交时，会对该仓库执行一次
git fetch。只看 Deployment，镜像取 Pod 模板里的第一个容器。
退出码: 0 正常，2 配置错误或环境访问失败。
"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import time
import tomllib

DEFAULT_CONFIG = "~/.config/envs/envs.toml"
ENV_KEYS = {"id", "description", "ssh", "kubeconfig", "context", "namespace", "login", "db", "components"}
COMPONENT_KEYS = {"id", "type", "address", "description", "access"}
SHA_RE = re.compile(r"-([0-9a-f]{7,40})$")


def die(msg):
    print(f"❌ {msg}", file=sys.stderr)
    sys.exit(2)


def check_table(item, keys, where):
    """item 必须是 TOML 表，字段都在 keys 里，值都是字符串（components 除外）。"""
    if not isinstance(item, dict):
        die(f"{where} 要写成 [[...]] 表数组，每个元素是一组 key = \"value\"")
    unknown = sorted(set(item) - keys)
    if unknown:
        die(f"{where} 有不认识的字段：{', '.join(unknown)}")
    for k, v in item.items():
        if k != "components" and not isinstance(v, str):
            die(f"{where} 的 {k} 要写成字符串")


class AccessError(Exception):
    pass


class Env:
    def __init__(self, conf):
        where = f"环境 {conf['id']}" if isinstance(conf, dict) and isinstance(conf.get("id"), str) else "[[envs]]"
        check_table(conf, ENV_KEYS, where)
        self.name = conf.get("id", "")
        if not self.name:
            die("每个 [[envs]] 都要有非空的 id")
        self.ssh = conf.get("ssh", "")
        self.kubeconfig = os.path.expanduser(conf.get("kubeconfig", ""))
        self.context = conf.get("context", "")
        self.ns = conf.get("namespace", "")
        self.login = conf.get("login", "")
        self.db = conf.get("db", "")
        self.desc = conf.get("description", "")
        if not self.ns:
            die(f"环境 {self.name} 没有设置 namespace")
        if not (self.ssh or self.kubeconfig or self.context):
            die(f"环境 {self.name} 至少要设置 ssh、kubeconfig、context 之一")
        if self.ssh and self.kubeconfig:
            die(f"环境 {self.name} 同时设置了 ssh 和 kubeconfig；经 ssh 执行时用远端主机自己的 kubeconfig")
        self.components = conf.get("components") or []
        if not isinstance(self.components, list):
            die(f"环境 {self.name} 的组件要写成 [[envs.components]]")
        seen = set()
        for c in self.components:
            check_table(c, COMPONENT_KEYS, f"环境 {self.name} 的 [[envs.components]]")
            if not c.get("id") or not c.get("type"):
                die(f"环境 {self.name} 的每个组件都要有 id 和 type")
            if c["id"] in seen:
                die(f"环境 {self.name} 的组件 id 重复：{c['id']}")
            seen.add(c["id"])

    def kubectl_argv(self, *args):
        argv = ["kubectl"]
        if self.kubeconfig:
            argv += ["--kubeconfig", self.kubeconfig]
        if self.context:
            argv += ["--context", self.context]
        return argv + ["-n", self.ns, *args]

    def prefix(self):
        """给人看的 kubectl 前缀，后面接子命令即可。"""
        base = shlex.join(self.kubectl_argv())
        if self.ssh:
            return f'ssh -o BatchMode=yes {shlex.quote(self.ssh)} "{base} ..."'
        return f"{base} ..."

    def kubectl(self, *args):
        argv = self.kubectl_argv("--request-timeout=30s", *args)
        if self.ssh:
            argv = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", self.ssh, shlex.join(argv)]
        try:
            r = subprocess.run(argv, capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            raise AccessError("120 秒内没有返回")
        if r.returncode != 0:
            tail = (r.stderr.strip() or r.stdout.strip()).splitlines()[-5:]
            raise AccessError("\n".join(tail) or f"退出码 {r.returncode}")
        if not r.stdout.strip():
            # 退出码是 0 却没有输出：namespace 里没有东西，或者经跳板机时请求超时被吞掉了
            tail = r.stderr.strip().splitlines()[-5:]
            raise AccessError("\n".join(tail) or "kubectl 没有任何输出（namespace 写错了，或者集群当时没有正常返回）")
        return r.stdout


def load_config(path):
    path = os.path.expanduser(path or DEFAULT_CONFIG)
    if not os.path.isfile(path):
        die(f"没有找到环境清单 {path}：参照 skill 目录下的 envs.example.toml 新建")
    try:
        with open(path, "rb") as f:
            conf = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        die(f"{path} 解析失败：{e}")
    for key in ("filter", "repo_root"):
        if not isinstance(conf.get(key, ""), str):
            die(f"{path} 的 {key} 要写成字符串")
    if not isinstance(conf.get("envs") or [], list):
        die(f"{path} 里的环境要写成 [[envs]]（两层方括号）")
    envs = {}
    for item in conf.get("envs") or []:
        env = Env(item)
        if env.name in envs:
            die(f"环境 id 重复：{env.name}")
        envs[env.name] = env
    if not envs:
        die(f"{path} 里没有 [[envs]]")
    return path, conf, envs


def pick(envs, name):
    if name not in envs:
        die(f"没有环境 {name}；已配置的环境：{' '.join(envs)}")
    return envs[name]


class Steps:
    def __init__(self, total):
        self.total, self.n, self.t0 = total, 0, 0.0

    def start(self, title):
        self.n += 1
        self.t0 = time.monotonic()
        self.title = title
        print(f"[{self.n}/{self.total}] ⏳ {title} ...", flush=True)

    def ok(self, extra=""):
        cost = time.monotonic() - self.t0
        print(f"[{self.n}/{self.total}] ✅ {self.title}{extra}  {cost:.1f}s", flush=True)

    def fail(self, env, err):
        print(f"[{self.n}/{self.total}] ❌ {self.title}", flush=True)
        for line in str(err).splitlines():
            print(f"   {line}")
        if env.login:
            print(f"💡 {env.name} 的登录方式：{env.login}")


def fetch(env):
    """返回 (Deployment 名 → 对象, Pod 列表)。"""
    out = env.kubectl("get", "deploy,pod", "-o", "json")
    try:
        items = json.loads(out).get("items", [])
    except ValueError:
        raise AccessError("kubectl 的输出不是 JSON：" + out.strip()[:200])
    deploys, pods = {}, []
    for it in items:
        if it.get("kind") == "Deployment":
            deploys[it["metadata"]["name"]] = it
        elif it.get("kind") == "Pod":
            pods.append(it)
    return deploys, pods


def fetch_all(envs, extra_steps=0):
    steps = Steps(len(envs) + extra_steps)
    data = []
    for env in envs:
        steps.start(f"拉取 {env.name} 的 Deployment 和 Pod")
        try:
            data.append(fetch(env))
        except AccessError as e:
            steps.fail(env, e)
            sys.exit(2)
        steps.ok()
    return steps, data


def split_image(image):
    """返回 (仓库路径, tag, 模板里固定的 digest)。"""
    digest = ""
    if "@" in image:
        image, digest = image.split("@", 1)
    repo, tag = image, ""
    if ":" in image.rsplit("/", 1)[-1]:
        repo, tag = image.rsplit(":", 1)
    return repo, tag, digest


def main_container(deploy):
    cs = deploy["spec"]["template"]["spec"].get("containers", [])
    return cs[0] if cs else {}


def main_image(deploy):
    return main_container(deploy).get("image", "")


def pod_info(deploy, pods):
    """该 Deployment 下还在运行期的 Pod：[(就绪, status.image, 实际 digest)]。"""
    sel = deploy["spec"].get("selector", {}).get("matchLabels", {})
    name = main_container(deploy).get("name")
    out = []
    if not sel:
        return out
    for p in pods:
        labels = p["metadata"].get("labels", {})
        if any(labels.get(k) != v for k, v in sel.items()):
            continue
        status = p.get("status", {})
        if status.get("phase") in ("Succeeded", "Failed"):  # 被驱逐后残留的 Pod 不算
            continue
        css = status.get("containerStatuses") or []
        # 状态列表的顺序和模板里的容器顺序不保证一致，按容器名找
        c = next((x for x in css if x.get("name") == name), {})
        image_id = c.get("imageID", "")
        digest = image_id.rsplit("@", 1)[-1] if "@" in image_id else ""
        out.append((bool(css) and all(x.get("ready") for x in css), c.get("image", ""), digest))
    return out


def normalize(image):
    """运行时上报的镜像名会补全 docker.io/library/ 前缀和 :latest，比较前两边统一。"""
    for prefix in ("docker.io/", "library/"):
        if image.startswith(prefix):
            image = image[len(prefix):]
    repo, tag, digest = split_image(image)
    return image if tag or digest else f"{repo}:latest"


def on_template(tmpl, image, digest):
    """Pod 是否跑在模板镜像上。模板固定了 digest 时 status.image 只显示镜像 ID，要按 digest 比。"""
    tdigest = split_image(tmpl)[2]
    if tdigest:
        return digest == tdigest
    return normalize(image) == normalize(tmpl)


def rollout_note(deploy, pods):
    """有 Pod 不在模板镜像上或没就绪时返回说明，否则返回空串。"""
    stale = [x for x in pods if not on_template(main_image(deploy), x[1], x[2])]
    unready = [x for x in pods if not x[0]]
    if stale or unready:
        return f"{len(stale)} 个 Pod 在旧镜像，{len(unready)} 个未就绪"
    return ""


def ready(pods):
    return f"{sum(x[0] for x in pods)}/{len(pods)}"


def short(digest):
    return digest.replace("sha256:", "")[:12] if digest else "-"


def digests(pods):
    return ", ".join(short(x) for x in sorted({p[2] for p in pods if p[2]})) or "-"


def print_table(headers, rows):
    """rows 的第一列是标记，最后一列是不参与对齐的说明。"""
    widths = [max(len(str(r[i])) for r in rows + [headers]) for i in range(1, len(headers) - 1)]
    for r in [headers] + rows:
        cells = "  ".join(str(c).ljust(w) for c, w in zip(r[1:-1], widths))
        print(f"{r[0] or '  '} {cells}  {r[-1]}".rstrip())


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)


def git_relation(repo, na, a, nb, b):
    """a、b 是环境 na、nb 上部署的提交；返回说明两者先后的若干行。"""
    def has(c):
        return git(repo, "cat-file", "-e", f"{c}^{{commit}}").returncode == 0

    if not (has(a) and has(b)):
        git(repo, "fetch", "-q", "origin")
    missing = [c for c in (a, b) if not has(c)]
    if missing:
        return [f"❓ 本地仓库找不到提交 {', '.join(missing)}（已 fetch）：{repo}"]
    out = []
    for name, c in ((na, a), (nb, b)):
        out.append(f"   {name}: {git(repo, 'log', '-1', '--format=%h %ci %an %s', c).stdout.strip()}")

    def ancestor(x, y):
        return git(repo, "merge-base", "--is-ancestor", x, y).returncode == 0

    if ancestor(b, a):
        rng, who = f"{b}..{a}", f"📌 {nb} 落后 {na}"
    elif ancestor(a, b):
        rng, who = f"{a}..{b}", f"📌 {na} 落后 {nb}"
    else:
        base = git(repo, "merge-base", a, b).stdout.strip()[:9]
        out.append(f"📌 两边已分叉（merge-base {base}），各自独有的提交：")
        for name, r in ((na, f"{b}..{a}"), (nb, f"{a}..{b}")):
            for line in git(repo, "log", "--oneline", "--no-merges", r).stdout.splitlines()[:15]:
                out.append(f"   [{name}] {line}")
        return out
    logs = git(repo, "log", "--oneline", rng).stdout.splitlines()
    out.append(f"{who} {len(logs)} 个提交（{rng}）：")
    out += [f"   {line}" for line in logs[:30]]
    if len(logs) > 30:
        out.append(f"   ... 其余 {len(logs) - 30} 个省略")
    return out


def compare(na, a, nb, b, pattern, repo_root):
    """a、b 是 fetch() 的结果。返回 (表格行, 不一致服务的详情, 不一致个数)。"""
    (a_dep, a_pods), (b_dep, b_pods) = a, b
    rows, details, n_diff = [], [], 0
    for n in sorted(x for x in set(a_dep) | set(b_dep) if pattern.search(x)):
        da, db = a_dep.get(n), b_dep.get(n)
        if not da or not db:
            def tag_of(dep):
                return split_image(main_image(dep))[1] if dep else "-"
            rows.append(("❓", n, tag_of(da), tag_of(db), "只在一边存在"))
            n_diff += 1
            continue
        _, ta, ga = split_image(main_image(da))
        _, tb, gb = split_image(main_image(db))
        pa, pb = pod_info(da, a_pods), pod_info(db, b_pods)
        notes = [f"就绪 {ready(pa)} | {ready(pb)}"]
        same = ta == tb and (not (ga and gb) or ga == gb)
        mark = "✅" if same else "❌"
        if ta == tb and not same:
            notes.append("tag 相同，但模板里固定的 digest 不同")
        for name, dep, pods in ((na, da, pa), (nb, db, pb)):
            note = rollout_note(dep, pods)
            if note:
                mark = "🟡" if same else mark
                notes.append(f"{name} 滚动中或异常：{note}")
        rows.append((mark, n, ta or "-", tb or "-", "；".join(notes)))
        if same:
            continue
        n_diff += 1
        lines = [f"❌ {n}", f"   {na} digest {digests(pa)}", f"   {nb} digest {digests(pb)}"]
        sa, sb = SHA_RE.search(ta), SHA_RE.search(tb)
        if sa and sb and sa.group(1) != sb.group(1) and repo_root:
            repo = os.path.join(repo_root, n)
            if os.path.isdir(os.path.join(repo, ".git")):
                lines += git_relation(repo, na, sa.group(1), nb, sb.group(1))
            else:
                lines.append(f"💡 本机没有仓库 {repo}，无法比较提交先后")
        details.append(lines)
    return rows, details, n_diff


def cmd_list(conf, envs, args):
    for env in envs.values():
        print(f"{env.name}  {env.desc}".rstrip())
        print(f"  kubectl  {env.prefix()}")
        if env.login:
            print(f"  登录     {env.login}")
        if env.db:
            print(f"  数据库   {env.db}")
        for c in env.components:
            print(f"  组件     {c['id']}（{c['type']}）  {c.get('address', '')}".rstrip())
            if c.get("description"):
                print(f"           {c['description']}")
            if c.get("access"):
                print(f"           访问：{c['access']}")
    print(f"配置 {args.config_path}  filter={conf.get('filter') or '(全部 Deployment)'}  "
          f"repo_root={conf.get('repo_root') or '(未设置)'}")
    return 0


def cmd_check(conf, envs, args):
    targets = [pick(envs, n) for n in args.envs] or list(envs.values())
    steps, failed = Steps(len(targets)), 0
    for env in targets:
        steps.start(f"访问 {env.name}")
        try:
            count = len(env.kubectl("get", "deploy", "-o", "name").split())
        except AccessError as e:
            steps.fail(env, e)
            failed += 1
            continue
        steps.ok(f"  {count} 个 Deployment")
    return 2 if failed else 0


def cmd_versions(conf, envs, args):
    env = pick(envs, args.env)
    _, [(deploys, pods)] = fetch_all([env])
    rows = []
    for n in sorted(x for x in deploys if args.pattern.search(x)):
        d = deploys[n]
        _, tag, pinned = split_image(main_image(d))
        ps = pod_info(d, pods)
        note = rollout_note(d, ps)
        rows.append(("🟡" if note else "✅", n, tag or "-", short(pinned) if pinned else digests(ps), ready(ps), note))
    if not rows:
        print(f"❓ {env.name} 里没有名字匹配 {args.pattern.pattern} 的 Deployment")
        return 0
    print_table(("", "Deployment", "TAG", "DIGEST", "READY", ""), rows)
    return 0


def cmd_diff(conf, envs, args):
    ea, eb = pick(envs, args.a), pick(envs, args.b)
    steps, (a, b) = fetch_all([ea, eb], extra_steps=1)
    steps.start("对比镜像")
    repo_root = os.path.expanduser(conf.get("repo_root", ""))
    rows, details, n_diff = compare(ea.name, a, eb.name, b, args.pattern, repo_root)
    steps.ok()
    if not rows:
        print(f"❓ 两边都没有名字匹配 {args.pattern.pattern} 的 Deployment")
        return 0
    print_table(("", "Deployment", ea.name, eb.name, "说明"), rows)
    for lines in details:
        print()
        print("\n".join(lines))
    print()
    print(f"📊 共 {len(rows)} 个 Deployment，{len(rows) - n_diff} 个一致，{n_diff} 个不一致")
    return 0


def main():
    ap = argparse.ArgumentParser(description="按环境名查看和对比 Kubernetes 环境里的部署版本（只读）")
    ap.add_argument("--config", metavar="FILE", help=f"环境清单，默认 {DEFAULT_CONFIG}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="列出环境").set_defaults(func=cmd_list)
    p = sub.add_parser("check", help="检查能否访问")
    p.add_argument("envs", nargs="*", metavar="环境")
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("versions", help="一个环境的部署版本")
    p.add_argument("env", metavar="环境")
    p.set_defaults(func=cmd_versions)
    p = sub.add_parser("diff", help="对比两个环境的镜像")
    p.add_argument("a", metavar="环境A")
    p.add_argument("b", metavar="环境B")
    p.set_defaults(func=cmd_diff)
    for name in ("versions", "diff"):
        sub.choices[name].add_argument("--filter", metavar="正则", help="Deployment 名正则，默认用配置里的 filter")
    args = ap.parse_args()

    args.config_path, conf, envs = load_config(args.config)
    if hasattr(args, "filter"):
        try:
            args.pattern = re.compile(args.filter or conf.get("filter", ""))
        except re.error as e:
            die(f"Deployment 名正则不合法：{e}")
    return args.func(conf, envs, args)


if __name__ == "__main__":
    sys.exit(main())
