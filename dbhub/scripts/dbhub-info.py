#!/usr/bin/env python3
"""DBHub 配置只读概览：数据源、对应的 MCP 工具名、只读 / 行数上限、风险提示。

从不输出密码；DSN 中的凭据会打码。用法：
    dbhub-info.py                 # 自动定位配置（DBHUB_CONFIG > ~/.claude.json 中 dbhub 的 --config > 默认路径）
    dbhub-info.py --config FILE   # 校验指定文件（如修改前的草稿）
"""

import argparse
import json
import os
import re
import stat
import subprocess
import sys
import tomllib
from pathlib import Path

DEFAULT_CONFIG = Path.home() / ".config/dbhub/dbhub.toml"
CLAUDE_JSON = Path.home() / ".claude.json"
BUILTIN = ("execute_sql", "search_objects", "explain_sql", "health_check")
# DBHub v2.1.0：没有声明任何 [[tools]] 的数据源，默认得到这两个工具（execute_sql 不带 readonly，即可写）
DEFAULT_TOOLS = ("execute_sql", "search_objects")


def find_mcp_servers():
    """返回 ~/.claude.json 中命令行包含 dbhub 的 MCP server：[(作用域, 名字, 配置)]。"""
    try:
        data = json.loads(CLAUDE_JSON.read_text())
    except (OSError, ValueError):
        return []
    found = []

    def collect(servers, scope):
        for name, cfg in (servers or {}).items():
            cmdline = " ".join([str(cfg.get("command", ""))] + [str(a) for a in cfg.get("args", [])])
            if "dbhub" in name.lower() or "dbhub" in cmdline.lower():
                found.append((scope, name, cfg))

    collect(data.get("mcpServers"), "user")
    for proj, pdata in (data.get("projects") or {}).items():
        collect((pdata or {}).get("mcpServers"), f"project:{proj}")
    return found


def config_from_args(cfg):
    args = [str(a) for a in cfg.get("args", [])]
    for i, a in enumerate(args):
        if a.startswith("--config="):
            return a.split("=", 1)[1]
        if a == "--config" and i + 1 < len(args):
            return args[i + 1]
    return None


# DSN 中的凭据：user:password@（密码可能含 @，取到最后一个 @），以及查询参数里的密码类字段
DSN_USERINFO = re.compile(r"(://[^:/@]+:)(.*)@")
DSN_SECRET_PARAM = re.compile(r"(?i)([?&;](?:password|pwd|pass|passwd|secret|token|sslpassword)=)([^&;]*)")


def mask_dsn(dsn):
    return DSN_SECRET_PARAM.sub(r"\1***", DSN_USERINFO.sub(r"\1***@", dsn))


def password_source(src):
    if "dsn" in src:
        dsn = str(src["dsn"])
        secrets = [m.group(2) for m in (DSN_USERINFO.search(dsn),) if m]
        secrets += [m.group(2) for m in DSN_SECRET_PARAM.finditer(dsn)]
        if not secrets:
            return "无"
        return "环境变量" if all("${" in s for s in secrets) else "明文"
    pw = src.get("password")
    if pw is None:
        return "无"
    return "环境变量" if "${" in str(pw) else "明文"


def git_status(path):
    """返回 (是否在 git 仓库中, 是否被忽略, 是否已被跟踪)。"""
    d = str(path.parent)
    try:
        subprocess.run(["git", "-C", d, "rev-parse"], check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return False, False, False
    ignored = subprocess.run(["git", "-C", d, "check-ignore", "-q", str(path)], capture_output=True).returncode == 0
    tracked = subprocess.run(["git", "-C", d, "ls-files", "--error-unmatch", str(path)], capture_output=True).returncode == 0
    return True, ignored, tracked


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", help="要检查的 dbhub.toml 路径")
    opts = ap.parse_args()

    warns, errors = [], []
    servers = find_mcp_servers()
    print("== MCP 注册（~/.claude.json）")
    if not servers:
        print("  未找到 dbhub MCP server")
    for scope, name, cfg in servers:
        args = [str(a) for a in cfg.get("args", [])]
        pkg = next((a for a in args if "@bytebase/dbhub" in a), "?")
        transport = next((args[i + 1] for i, a in enumerate(args) if a == "--transport" and i + 1 < len(args)), None)
        transport = transport or next((a.split("=", 1)[1] for a in args if a.startswith("--transport=")), "?")
        env_keys = sorted((cfg.get("env") or {}).keys())
        print(f"  [{scope}] {name}: {pkg} transport={transport} env={env_keys or '[]'}")
        if pkg.endswith("@latest") or pkg == "@bytebase/dbhub":
            warns.append(f"MCP {name} 未固定 DBHub 版本（{pkg}），行为可能随发布变化")

    path = opts.config or os.environ.get("DBHUB_CONFIG")
    if not path:
        path = next((config_from_args(c) for _, _, c in servers if config_from_args(c)), None)
    path = Path(os.path.expanduser(path)) if path else DEFAULT_CONFIG
    print(f"\n== 配置文件 {path}")
    if not path.exists():
        print("  不存在")
        return 1

    mode = stat.S_IMODE(path.stat().st_mode)
    print(f"  权限 {oct(mode)}")
    if mode & 0o077:
        warns.append(f"{path} 权限 {oct(mode)} 对组 / 其他用户开放了权限，应为 0o600（chmod 600）")
    in_git, ignored, tracked = git_status(path)
    if tracked:
        warns.append(f"{path} 已被 git 跟踪，其中的密码可能已进入提交历史")
    elif in_git and not ignored:
        warns.append(f"{path} 位于 git 仓库内且未被忽略，注意不要提交")

    try:
        conf = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        print(f"  TOML 解析失败：{e}")
        return 1

    sources = conf.get("sources") or []
    tools = conf.get("tools") or []
    if not sources:
        print("  缺少 [[sources]]")
        return 1

    for s in sources:
        if not isinstance(s.get("id"), str) or not s.get("id"):
            errors.append(f"数据源 id 必须是非空字符串（当前：{s.get('id')!r}）")
            s["id"] = str(s.get("id"))
    ids = [s["id"] for s in sources]
    for dup in sorted({i for i in ids if ids.count(i) > 1 and i}):
        warns.append(f"数据源 id 重复：{dup}")
    suffixes = {}
    for i in ids:
        if i:
            suffixes.setdefault(re.sub(r"[^a-zA-Z0-9]", "_", i), []).append(i)
    for suf, group in suffixes.items():
        if len(group) > 1:
            warns.append(f"数据源 {group} 规范化后工具名后缀相同（{suf}），工具名会冲突")

    # DBHub v2.1.0 src/config/toml-loader.ts 中会直接拒绝加载的源字段组合
    only_for = {
        "timezone": ("mysql", "mariadb"),
        "charset": ("mysql", "mariadb"),
        "collation": ("mysql", "mariadb"),
        "search_path": ("postgres",),
        "sslrootcert": ("postgres",),
        "session": ("mysql", "postgres", "clickhouse"),
    }
    for s in sources:
        sid, stype = s.get("id", "?"), s.get("type")
        for field, types in only_for.items():
            if field in s and stype not in types:
                errors.append(f"数据源 {sid}（{stype}）不支持 {field}，仅限 {'/'.join(types)}")
        for field in ("readonly", "max_rows"):
            if field in s:
                errors.append(f"数据源 {sid} 上写了 {field}，它只能写在 [[tools]] 上")
        if "sslrootcert" in s and s.get("sslmode") not in ("verify-ca", "verify-full"):
            errors.append(f"数据源 {sid} 设置了 sslrootcert，但 sslmode 不是 verify-ca / verify-full")

    by_source = {}
    for t in tools:
        by_source.setdefault(t.get("source"), []).append(t)
    for t in tools:
        if t.get("source") not in ids:
            # registry.ts 会抛 "references unknown source"
            errors.append(f"工具 {t.get('name')} 引用了不存在的数据源 {t.get('source')}")

    print(f"\n== 数据源（{len(sources)}）")
    for s in sources:
        sid = s.get("id", "?")
        suffix = re.sub(r"[^a-zA-Z0-9]", "_", sid)
        where = mask_dsn(str(s["dsn"])) if "dsn" in s else f"{s.get('host', '')}:{s.get('port', '')}/{s.get('database', '')}"
        extra = []
        for k in ("timezone", "connection_timeout", "query_timeout", "lazy", "sslmode", "ssh_host"):
            if k in s:
                extra.append(f"{k}={s[k]}")
        print(f"\n  [{sid}] {s.get('type', '?')} {where}")
        if s.get("description"):
            print(f"    说明：{s['description']}")
        print(f"    密码来源：{password_source(s)}" + (f"；{' '.join(extra)}" if extra else ""))
        if password_source(s) == "明文":
            warns.append(f"数据源 {sid} 的密码以明文写在配置文件中")

        stools = by_source.get(sid)
        if stools is None:
            stools = [{"name": n, "source": sid, "_default": True} for n in DEFAULT_TOOLS]
            warns.append(f"数据源 {sid} 没有声明 [[tools]]，DBHub 默认给它可写的 execute_sql")
        for t in stools:
            name = t.get("name", "?")
            mcp_name = f"{name}_{suffix}" if name in BUILTIN else name
            attrs = []
            if name == "execute_sql" or name not in BUILTIN:
                ro = t.get("readonly") is True
                attrs.append("只读" if ro else "可写")
                attrs.append(f"max_rows={t.get('max_rows', '不限')}")
                if not ro:
                    warns.append(f"{mcp_name} 未设置 readonly = true，可以执行写操作和 DDL")
                if "max_rows" not in t:
                    warns.append(f"{mcp_name} 未设置 max_rows，大查询会整表返回")
            if t.get("_default"):
                attrs.append("默认工具")
            print(f"    工具 {mcp_name}" + (f"（{'，'.join(attrs)}）" if attrs else ""))

    print("\n== 提示")
    for e in errors:
        print(f"  ❌ {e}（DBHub 会拒绝加载该配置）")
    for w in warns:
        print(f"  🟡 {w}")
    if not errors and not warns:
        print("  ✅ 无")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
