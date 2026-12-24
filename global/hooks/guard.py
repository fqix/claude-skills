#!/usr/bin/env python3
"""PreToolUse hook：在 Bash 命令执行前做两项兜底检查。

1. git commit：先跑 commit-check 的 staged-scan.py，有 ❌ 项就拦住（退出码 2）。
2. kubectl / oc / helm 变更：context 不是 kind- 开头，或判断不出 context 时，弹确认框（ask）。

从 stdin 读 hook 输入（JSON），只看 tool_input.command，其余命令不做决定。
autoflow exec <flow> -- 后面的命令按同样的规则检查。
脚本自身出错时退出码是 1，Claude Code 当作非阻塞错误，命令照常执行。

局限：只按字面解析命令。经 ssh、脚本文件、别名、带选项的 sudo / env（如 sudo -u x）
或引号里的 $(...) 间接执行的命令看不到；目录里带变量时不扫描提交；
git commit -a 或带路径提交时，扫描的仍是暂存区，不含未暂存的改动。
"""
import json
import os
import re
import shlex
import subprocess
import sys

SCAN = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                    "..", "..", "commit-check", "scripts", "staged-scan.py")

SEPARATORS = "();&|"
WRAPPERS = {"sudo", "env", "time", "nohup", "command"}

KUBECTL_MUTATING = {
    "apply", "create", "delete", "patch", "edit", "replace", "scale", "autoscale",
    "drain", "cordon", "uncordon", "taint", "label", "annotate", "set", "expose", "run",
}
# oc 兼容 kubectl 的子命令，另外还有这些会改集群的
OC_MUTATING = KUBECTL_MUTATING | {
    "adm", "policy", "new-app", "new-build", "new-project", "start-build", "cancel-build",
    "import-image", "tag", "rollback",
}
ROLLOUT_MUTATING = {"restart", "undo", "pause", "resume"}
HELM_MUTATING = {"install", "upgrade", "uninstall", "delete", "rollback"}

# 带值的选项：解析时要连同后面的值一起跳过。
# kubectl（oc 相同）/ helm 的列表取自 `kubectl options` 和 `helm --help` 里的非布尔全局选项。
GIT_VALUE_OPTS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}
KUBE_VALUE_OPTS = {
    "--as", "--as-group", "--as-uid", "--as-user-extra", "--cache-dir",
    "--certificate-authority", "--client-certificate", "--client-key", "--cluster",
    "--context", "--kubeconfig", "--kuberc", "--log-flush-frequency", "-n", "--namespace",
    "--password", "--profile", "--profile-output", "--proxy-url", "--request-timeout",
    "-s", "--server", "--tls-server-name", "--token", "--user", "--username",
    "-v", "--v", "--vmodule",
    "--burst-limit", "--color", "--colour", "--content-cache", "--kube-apiserver",
    "--kube-as-group", "--kube-as-user", "--kube-ca-file", "--kube-context",
    "--kube-tls-server-name", "--kube-token", "--qps", "--registry-config",
    "--repository-cache", "--repository-config",
}


def split_segments(command):
    """把一条 shell 命令按 && || ; | & ( ) 和换行拆成若干段，每段是一个词列表。"""
    try:
        lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=SEPARATORS)
        lexer.whitespace_split = True
        lexer.commenters = ""
        segments = [[]]
        for token in lexer:
            if token and set(token) <= set(SEPARATORS):
                segments.append([])
            else:
                segments[-1].append(token)
    except ValueError:
        # 引号不配对等解析不了的情况：退回到按分隔符和空白硬切
        segments = [s.split() for s in re.split(r"[();&|\n]+", command)]
    return [s for s in segments if s]


def strip_prefix(words):
    """去掉前导的 VAR=value 和 sudo / env 之类的包装命令，返回 (环境变量字典, 剩余词)。"""
    env = {}
    while words:
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
            key, _, value = words[0].partition("=")
            env[key] = value
        elif words[0] not in WRAPPERS:
            break
        words = words[1:]
    return env, words


def unwrap_exec(env, words):
    """autoflow exec <flow> -- <命令>：真正执行的是 -- 后面的命令，取出来检查，环境变量照样继承。"""
    while words and os.path.basename(words[0]) == "autoflow" and "exec" in words:
        rest = words[words.index("exec"):]
        if "--" not in rest:
            break
        inner, words = strip_prefix(rest[rest.index("--") + 1:])
        env = {**env, **inner}
    return env, words


def parse_options(args, value_opts, leading_only):
    """收集选项。leading_only 为真时只看子命令之前的；返回 (选项字典, 非选项词)。"""
    opts, rest = {}, []
    i = 0
    while i < len(args):
        if not args[i].startswith("-"):
            if leading_only:
                return opts, args[i:]
            rest.append(args[i])
        else:
            name, eq, value = args[i].partition("=")
            if not eq and name in value_opts and i + 1 < len(args):
                i += 1
                value = args[i]
            opts[name] = value
        i += 1
    return opts, rest


def check_commit(args, cwd):
    """git 命令是 commit 时跑暂存区扫描；返回要拦截的原因，或 None。"""
    opts, rest = parse_options(args, GIT_VALUE_OPTS, leading_only=True)
    if not rest or rest[0] != "commit" or "--dry-run" in rest:
        return None
    repo = os.path.join(cwd, opts.get("-C", ""))
    if not os.path.isdir(repo):
        # 目录里带变量等判断不出的情况，不做决定
        return None
    r = subprocess.run([sys.executable, SCAN, "-C", repo], capture_output=True, text=True)
    if r.returncode != 1:
        return None
    return "staged-scan 没有通过，提交已拦住：\n" + (r.stdout + r.stderr).strip()


def kube_context(opts, env, flag):
    """返回命令实际会用的 context；判断不出时返回 None。"""
    ctx = opts.get(flag)
    if ctx is None:
        cmd = ["kubectl", "config", "current-context"]
        if opts.get("--kubeconfig"):
            cmd += ["--kubeconfig", opts["--kubeconfig"]]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=5,
                               env={**os.environ, **env})
        except (OSError, subprocess.TimeoutExpired):
            return None
        ctx = r.stdout.strip() if r.returncode == 0 else ""
    if not ctx or "$" in ctx or "`" in ctx:
        return None
    return ctx


def check_kube(tool, args, env):
    """kubectl / oc / helm 变更命令落在非 kind 集群时返回要确认的原因，否则 None。"""
    opts, rest = parse_options(args, KUBE_VALUE_OPTS, leading_only=False)
    if not rest:
        return None
    sub = rest[0]
    if tool in ("kubectl", "oc"):
        mutating = sub in (OC_MUTATING if tool == "oc" else KUBECTL_MUTATING) or (
            sub == "rollout" and len(rest) > 1 and rest[1] in ROLLOUT_MUTATING)
        flag = "--context"
    else:
        mutating = sub in HELM_MUTATING
        flag = "--kube-context"
    if not mutating or opts.get("--dry-run", "none") != "none":
        return None
    ctx = kube_context(opts, env, flag)
    if ctx and ctx.startswith("kind-"):
        return None
    where = f"context={ctx}" if ctx else "判断不出 context"
    return f"{tool} {sub} 会修改非 kind 集群（{where}）"


def main():
    data = json.load(sys.stdin)
    command = (data.get("tool_input") or {}).get("command") or ""
    cwd = data.get("cwd") or os.getcwd()

    blocks, asks = [], []
    for words in split_segments(command):
        env, words = unwrap_exec(*strip_prefix(words))
        if not words:
            continue
        tool, args = os.path.basename(words[0]), words[1:]
        if tool == "cd" and args:
            cwd = os.path.join(cwd, os.path.expanduser(args[0]))
        elif tool == "git":
            reason = check_commit(args, cwd)
            if reason:
                blocks.append(reason)
        elif tool in ("kubectl", "oc", "helm"):
            reason = check_kube(tool, args, env)
            if reason:
                asks.append(reason)

    if blocks:
        print("\n".join(blocks), file=sys.stderr)
        return 2
    if asks:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": "；".join(asks),
        }}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
