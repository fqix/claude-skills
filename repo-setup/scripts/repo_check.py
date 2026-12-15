#!/usr/bin/env python3
"""只读检查 GitHub 仓库的合并 / Actions / 保护配置是否符合约定，输出对照表。

用法：repo_check.py [owner/repo ...]
不带参数时检查当前账号名下所有未归档、非 fork 的公开仓库。
只调用 gh api 的 GET 接口，不修改任何东西。读不到的项（如没有管理员权限）标 ❓。
有 ❌ 项时退出码 1。
"""
import base64
import json
import subprocess
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor

SHARED_LGTM = "fqix/.github/.github/workflows/lgtm.yml@main"
RULESET = "main-protection"


def gh(path, jq=None, paginate=False):
    """GET 一个 API 路径，返回解析后的 JSON（给了 jq 时返回文本）；失败返回 None。"""
    cmd = ["gh", "api", path] + (["--paginate"] if paginate else [])
    if jq:
        cmd += ["--jq", jq]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        return None
    out = r.stdout.strip()
    if jq:
        return out
    return json.loads(out) if out else None


def file_text(repo, *paths):
    """返回第一个存在的文件内容，都不存在返回 None。"""
    for path in paths:
        b = gh(f"repos/{repo}/contents/{path}", ".content")
        if b:
            return base64.b64decode(b).decode()
    return None


def mark(value, ok):
    """读不到时 ❓，否则按 ok(value) 给 ✅ / ❌。"""
    if value is None:
        return "❓", "读不到"
    return ("✅" if ok(value) else "❌"), str(value).lower()


def check(repo):
    """返回 [(检查项, 状态 emoji, 说明)]。"""
    rows = []
    info = gh(f"repos/{repo}")
    if info is None:
        return [("仓库", "❌", "读不到")]

    keys = {"rebase": "allow_rebase_merge", "squash": "allow_squash_merge", "merge": "allow_merge_commit"}
    methods = [m for m, k in keys.items() if info.get(k)]
    rows.append(("合并方式", "✅" if "merge" in methods else "❌", "/".join(methods)))
    rows.append(("合并后删分支", "✅" if info.get("delete_branch_on_merge") else "🟡", str(info.get("delete_branch_on_merge")).lower()))
    rows.append(("allow_auto_merge", "✅" if not info.get("allow_auto_merge") else "🟡", str(info.get("allow_auto_merge")).lower()))

    perm = gh(f"repos/{repo}/actions/permissions/workflow") or {}
    rows.append(("默认 token 权限", *mark(perm.get("default_workflow_permissions"), lambda v: v == "read")))

    rulesets = gh(f"repos/{repo}/rulesets")
    if rulesets is None:
        rows.append(("规则集", "❓", "读不到"))
    else:
        active = [r["name"] for r in rulesets if r.get("enforcement") == "active"]
        names = [r["name"] + ("" if r["name"] in active else "（未启用）") for r in rulesets]
        rows.append(("规则集", "✅" if RULESET in active else "❌", ", ".join(names) or "无"))

    lgtm = file_text(repo, ".github/workflows/lgtm.yml")
    if lgtm is None:
        rows.append(("lgtm", "⏩", "未接入"))
    else:
        shared = SHARED_LGTM in lgtm
        rows.append(("lgtm", "✅" if shared else "🟡", "调用公共工作流" if shared else "本地副本，应改为调用 " + SHARED_LGTM))
        rows.append(("Actions 可批准 PR", *mark(perm.get("can_approve_pull_request_reviews"), bool)))
        secrets = gh(f"repos/{repo}/actions/secrets", ".secrets[].name", paginate=True)
        if secrets is None:
            rows.append(("MERGE_TOKEN", "❓", "读不到"))
        else:
            has = "MERGE_TOKEN" in secrets.split()
            rows.append(("MERGE_TOKEN", "✅" if has else "❌", "已设置" if has else "未设置"))

    dep = file_text(repo, ".github/dependabot.yml", ".github/dependabot.yaml")
    rows.append(("dependabot", "✅" if dep else "🟡", "有" if dep else "无"))

    topics = set(info.get("topics") or [])
    pkg = file_text(repo, "package.json")
    if pkg:
        try:
            kw = {k.lower() for k in json.loads(pkg).get("keywords", [])}
        except json.JSONDecodeError:
            kw = set()
        missing = sorted(kw - topics)
        rows.append(("topics", "✅" if not missing else "🟡", f"{len(topics)} 个" + (f"，缺 keywords: {', '.join(missing)}" if missing else "")))
    else:
        rows.append(("topics", "✅" if topics else "🟡", f"{len(topics)} 个"))
    return rows


def pad(text, width):
    """按终端显示宽度补空格：中文算两列。"""
    w = sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)
    return text + " " * max(width - w, 1)


def main():
    repos = sys.argv[1:]
    if not repos:
        out = gh("user/repos?per_page=100&affiliation=owner&visibility=public", ".[] | select(.fork|not) | select(.archived|not) | .full_name", paginate=True)
        if out is None:
            sys.exit("❌ 读不到仓库列表，先检查 gh auth status")
        repos = [r for r in (out or "").splitlines() if not r.endswith("/.github")]
    bad = False
    with ThreadPoolExecutor(max_workers=8) as pool:
        for repo, rows in zip(repos, pool.map(check, repos)):
            print(f"== {repo}")
            for name, mark, note in rows:
                bad |= mark == "❌"
                print(f"  {mark} {pad(name, 18)}{note}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
