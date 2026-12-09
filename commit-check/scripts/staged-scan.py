#!/usr/bin/env python3
"""提交前只读扫描：检查暂存区（git diff --cached）里的常见问题。

    staged-scan.py [--msg "<commit message>"] [-C <仓库目录>]

只看本次新增的行和暂存的文件，不改任何东西。匹配到凭据时只报位置和规则名，不打印内容。
❌ 必须处理（退出码 1）；🟡 需要人工确认；✅ 通过。

额外的本地规则（如公司内网域名，不想进公开仓库）写在 skill 目录下的
patterns.local（已被 .gitignore 忽略），每行一个 Python 正则，# 开头为注释。
"""
import argparse
import os
import re
import subprocess
import sys

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (规则名, 正则, 级别)：级别 err = ❌，warn = 🟡
SECRET_RULES = [
    ("AWS Access Key", r"\bAKIA[0-9A-Z]{16}\b", "err"),
    ("GitHub token", r"\b(gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})\b", "err"),
    ("Slack token", r"\bxox[abprs]-[A-Za-z0-9-]{10,}", "err"),
    ("OpenAI / Anthropic key", r"\bsk-(ant-)?[A-Za-z0-9_-]{20,}", "err"),
    ("HuggingFace token", r"\bhf_[A-Za-z0-9]{30,}\b", "err"),
    ("Google API key", r"\bAIza[0-9A-Za-z_-]{35}\b", "err"),
    ("私钥", r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "err"),
    ("OTP 密钥 URI", r"(?i)otpauth://\S*[?&]secret=[A-Z2-7]{16,}", "err"),
    ("URL 中的密码", r"[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]{3,}@", "err"),
    ("疑似硬编码凭据",
     r"(?i)\b(password|passwd|secret|token|api[_-]?key|access[_-]?key)\b\s*[:=]\s*[\"'][^\"'\s$<{]{6,}[\"']", "warn"),
]
PRIVATE_NET_RULES = [
    ("内网 IP", r"\b(10\.\d{1,3}|172\.(1[6-9]|2\d|3[01])|192\.168)\.\d{1,3}\.\d{1,3}\b", "warn"),
]
DEBUG_RULES = [
    ("调试输出", r"\b(console\.(log|debug)\(|debugger;|pdb\.set_trace\(|breakpoint\(\)|fmt\.Print(ln|f)?\()", "warn"),
    ("TODO / FIXME 占位", r"\b(TODO|FIXME|XXX)\b", "warn"),
]
CONFLICT_START_RE = re.compile(r"^<{7}( |$)")
CONFLICT_REST_RE = re.compile(r"^(={7}|>{7})( |$)")  # 单独的 ======= 可能是 Markdown 标题下划线

SENSITIVE_FILE_RE = re.compile(
    r"(^|/)(\.env(\..+)?|.*\.(pem|key|p12|pfx|jks|keystore)|id_(rsa|ed25519|ecdsa)|credentials\.json|"
    r"kubeconfig(\.ya?ml)?|.*\.kubeconfig|settings\.local\.json|\.netrc|\.npmrc|\.pypirc)$")
JUNK_FILE_RE = re.compile(r"(^|/)(\.DS_Store|Thumbs\.db|.*\.(log|tmp|swp|orig|rej|bak)|__pycache__/.*|.*\.pyc|node_modules/.*)$")
ENV_EXAMPLE_RE = re.compile(r"\.env\.(example|sample|template)$")
LARGE_BYTES = 1024 * 1024

CONV_RE = re.compile(r"^(feat|fix|refactor|test|docs|chore|perf|build|ci|style|revert)(\([^)]+\))?!?: \S")


def git(*args, check=True):
    r = subprocess.run(["git", "-c", "core.quotePath=false", *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        sys.exit(f"❌ git {' '.join(args)} 失败：{r.stderr.strip()}")
    return r.stdout


def load_local_rules():
    path = os.path.join(SKILL_DIR, "patterns.local")
    rules = []
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                try:
                    rules.append((f"本地规则 patterns.local:{n}", re.compile(line), "warn"))
                except re.error as e:
                    print(f"🟡 patterns.local:{n} 正则无效，已跳过：{e}")
    return rules


def unquote(p):
    """git 对含引号 / 反斜杠 / 控制字符的路径输出 "..." C 风格转义（\\" \\\\ \\t \\n \\ooo），还原成原路径。"""
    if not (len(p) >= 2 and p[0] == p[-1] == '"'):
        return p
    out, i, body = bytearray(), 0, p[1:-1]
    simple = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13, '"': 34, "\\": 92}
    while i < len(body):
        ch = body[i]
        if ch == "\\" and i + 1 < len(body):
            nxt = body[i + 1]
            oct3 = body[i + 1:i + 4]
            if len(oct3) == 3 and all(c in "01234567" for c in oct3):
                out.append(int(body[i + 1:i + 4], 8)); i += 4; continue
            if nxt in simple:
                out.append(simple[nxt]); i += 2; continue
        out += ch.encode("utf-8"); i += 1
    return out.decode("utf-8", "replace")


def added_lines():
    """逐行产出 (文件, 行号, 内容)，只含新增行。"""
    diff = git("diff", "--cached", "-U0", "--no-color", "--no-ext-diff", "--diff-filter=ACMR")
    path, lineno, in_header = None, 0, False
    for raw in diff.splitlines():
        if raw.startswith("diff --git "):
            path, in_header = None, True
        elif in_header and raw.startswith("+++ "):
            p = unquote(raw[4:].rstrip("\t"))  # 路径含空格时 git 会在末尾加 TAB
            path = None if p == "/dev/null" else (p[2:] if p.startswith("b/") else p)
        elif raw.startswith("@@"):
            in_header = False
            m = re.search(r"\+(\d+)", raw)
            lineno = int(m.group(1)) if m else 0
        elif not in_header and raw.startswith("+") and path:
            yield path, lineno, raw[1:]
            lineno += 1


def check_msg(msg, report):
    first = msg.strip().splitlines()[0] if msg.strip() else ""
    if not CONV_RE.match(first):
        report("err", "commit message", f"首行不符合 Conventional Commits：{first!r}")
    elif len(first) > 72:
        report("warn", "commit message", f"首行 {len(first)} 字符，建议不超过 72")
    if re.search(r"(?im)^co-authored-by:", msg):
        report("err", "commit message", "包含 Co-Authored-By（约定不加）")
    if re.search(r"(?i)generated with \[?claude|🤖", msg):
        report("err", "commit message", "包含 Claude 署名（约定不加）")
    if re.search(r"[\U0001F300-\U0001FAFF\u2600-\u26FF\u2705\u274C\u274E\u2728\u2753-\u2757\u2B50]", msg):
        report("warn", "commit message", "包含 emoji（约定 commit message 不用 emoji）")


def main():
    ap = argparse.ArgumentParser(description="提交前只读扫描暂存区")
    ap.add_argument("--msg", help="顺便检查拟用的 commit message")
    ap.add_argument("-C", dest="repo", help="仓库目录，默认当前目录")
    a = ap.parse_args()
    if a.repo:
        os.chdir(a.repo)
    git("rev-parse", "--git-dir")

    counts = {"err": 0, "warn": 0}
    seen = set()

    def report(level, where, what):
        key = (level, where, what)
        if key in seen:
            return
        seen.add(key)
        counts[level] += 1
        print(f"{'❌' if level == 'err' else '🟡'} {where}  {what}")

    # -z：状态和路径以 NUL 分隔，路径不转义
    parts = git("diff", "--cached", "--name-status", "--no-renames", "-z").split("\0")
    staged = [(parts[i], parts[i + 1]) for i in range(0, len(parts) - 1, 2) if parts[i]]
    if not staged:
        print("❌ 暂存区为空，先 git add")
        return 1
    files = [f for _, f in staged]
    added_or_modified = [f for st, f in staged if st != "D"]
    print(f"📊 暂存 {len(files)} 个文件")

    # 文件级检查
    for f in added_or_modified:
        if SENSITIVE_FILE_RE.search(f) and not ENV_EXAMPLE_RE.search(f):
            report("err", f, "疑似凭据 / 本地配置文件")
        if JUNK_FILE_RE.search(f):
            report("warn", f, "临时文件、日志或缓存")
        size = git("cat-file", "-s", f":{f}", check=False).strip()
        if size.isdigit() and int(size) > LARGE_BYTES:
            report("warn", f, f"大文件 {int(size) / 1024 / 1024:.1f} MB")

    # 生成文件与源码是否同步（kubebuilder / code-generator 常见布局）
    gen = [f for f in files if re.search(r"(^|/)zz_generated\.[^/]+\.go$|(^|/)config/crd/|/clientset/|/listers/|/informers/", f)]
    types = [f for f in files if re.search(r"_types\.go$", f)]
    if gen and not types:
        report("warn", "生成文件", f"改了生成文件（{gen[0]} 等）却没改 *_types.go，确认是重新生成而不是手改")
    if types and not gen:
        report("warn", "生成文件", f"改了 {types[0]} 等，却没有生成文件变化，确认是否需要 make generate manifests")

    # 行级检查
    rules = SECRET_RULES + PRIVATE_NET_RULES + DEBUG_RULES + load_local_rules()
    compiled = [(n, r if isinstance(r, re.Pattern) else re.compile(r), lv) for n, r, lv in rules]
    conflict_files = set()
    for path, n, text in added_lines():
        if CONFLICT_START_RE.match(text):
            conflict_files.add(path)
            report("err", f"{path}:{n}", "合并冲突标记")
        elif path in conflict_files and CONFLICT_REST_RE.match(text):
            report("err", f"{path}:{n}", "合并冲突标记")
        for name, rx, level in compiled:
            if rx.search(text):
                report(level, f"{path}:{n}", name)

    ws = git("diff", "--cached", "--check", check=False).strip()
    for line in ws.splitlines():
        # 形如 "path:12: trailing whitespace."；内容行以 + 开头，跳过
        m = re.match(r"^(.+?:\d+): (.+)$", line)
        if m and "conflict marker" not in m.group(2):  # 冲突标记上面已按 ❌ 报过
            report("warn", m.group(1), f"空白问题：{m.group(2)}")

    if a.msg is not None:
        check_msg(a.msg, report)

    if counts["err"] == 0 and counts["warn"] == 0:
        print("✅ 没有发现问题（仍需按清单人工确认改动范围和逻辑）")
    else:
        print(f"📊 ❌ {counts['err']} 项必须处理，🟡 {counts['warn']} 项需要确认")
    return 1 if counts["err"] else 0


if __name__ == "__main__":
    sys.exit(main())
