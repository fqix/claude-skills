#!/usr/bin/env python3
"""DBX MCP 只读概览：MCP 注册和 dbx-mcp 版本、DBX 里的连接、MCP 权限，以及风险提示。

以只读方式打开 DBX 的本地库（dbx.db），从不读取或输出密码，只核对它是不是加密存储。用法：
    dbx-info.py                 # 默认目录：DBX_DATA_DIR > ~/Library/Application Support/com.dbx.app
    dbx-info.py --data-dir DIR  # 指定 dbx.db 所在目录
"""

import argparse
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

CLAUDE_JSON = Path.home() / ".claude.json"
MACOS_DATA_DIR = Path.home() / "Library/Application Support/com.dbx.app"
LINUX_DATA_DIR = Path.home() / ".local/share/com.dbx.app"
DEFAULT_BINARY = Path.home() / ".dbx/bin/dbx-mcp"
OFFICIAL_TEAM = "TVDM965TDL"
POLICY_KEY = "mcp_global_policy"
# 建议保留的只读工具；其余工具出现在白名单里就提示
READ_TOOLS = {
    "dbx_list_connections", "dbx_list_databases", "dbx_list_tables", "dbx_describe_table",
    "dbx_search_schema", "dbx_get_schema_context", "dbx_query", "dbx_explain_query",
}
TZ_KEYS = ("time_zone", "time-zone", "timezone")


def find_mcp_servers():
    """返回 ~/.claude.json 中命令行包含 dbx-mcp 的 MCP server：[(作用域, 名字, 配置)]。"""
    try:
        data = json.loads(CLAUDE_JSON.read_text())
    except (OSError, ValueError):
        return []
    found = []

    def collect(servers, scope):
        for name, cfg in (servers or {}).items():
            cmdline = " ".join([str(cfg.get("command", ""))] + [str(a) for a in cfg.get("args", [])])
            if "dbx-mcp" in cmdline or "@dbx-app/mcp-server" in cmdline:
                found.append((scope, name, cfg))

    collect(data.get("mcpServers"), "user")
    for proj, pdata in (data.get("projects") or {}).items():
        collect((pdata or {}).get("mcpServers"), f"project:{proj}")
    return found


def signing_team(path):
    """macOS 上返回二进制的签名团队 ID；取不到返回 None。"""
    try:
        out = subprocess.run(["codesign", "-dv", str(path)], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.stderr.splitlines():
        if line.startswith("TeamIdentifier="):
            return line.split("=", 1)[1]
    return None


def url_time_zone(params):
    """从连接参数（a=b&c=d 或 JSON 对象）里取 time_zone，没有返回 None。"""
    if isinstance(params, dict):
        items = params.items()
    else:
        items = (seg.split("=", 1) for seg in str(params or "").lstrip("?").split("&") if "=" in seg)
    for k, v in items:
        if str(k).strip().lower() in TZ_KEYS and str(v).strip():
            return str(v).strip()
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", help="dbx.db 所在目录")
    opts = ap.parse_args()
    warns = []

    print("== MCP 注册（~/.claude.json）")
    servers = find_mcp_servers()
    if not servers:
        print("  未找到 dbx-mcp 的 MCP server")
        warns.append("没有注册 dbx MCP server")
    for scope, name, cfg in servers:
        cmd = str(cfg.get("command", ""))
        args = [str(a) for a in cfg.get("args", [])]
        print(f"  [{scope}] {name}: {' '.join([cmd] + args)}")
        if cmd == "npx" or any("@dbx-app/mcp-server" in a for a in args):
            pinned = any(a.startswith("@dbx-app/mcp-server@") for a in args)
            warns.append(f"MCP {name} 用 npx 启动{'' if pinned else '且未固定版本'}，建议改用 DBX 安装的 {DEFAULT_BINARY}")
        if cfg.get("env"):
            print(f"    env: {', '.join(sorted(cfg['env']))}")

    binary = DEFAULT_BINARY
    for _, _, cfg in servers:
        if "dbx-mcp" in str(cfg.get("command", "")):
            binary = Path(os.path.expanduser(str(cfg["command"])))
            break
    print(f"\n== 二进制 {binary}")
    if binary.exists():
        ver_file = binary.parent / ".dbx-mcp-version"
        ver = ver_file.read_text().strip() if ver_file.exists() else "?"
        team = signing_team(binary) if sys.platform == "darwin" else None
        print(f"  版本 {ver}" + (f"，签名团队 {team}" if team else ""))
        if sys.platform == "darwin" and team != OFFICIAL_TEAM:
            warns.append(f"{binary} 的签名团队是 {team or '无'}，不是 DBX 官方的 {OFFICIAL_TEAM}")
    else:
        print("  不存在")

    if opts.data_dir:
        data_dir = Path(opts.data_dir).expanduser()
    elif os.environ.get("DBX_DATA_DIR"):
        data_dir = Path(os.environ["DBX_DATA_DIR"]).expanduser()
    else:
        data_dir = MACOS_DATA_DIR if sys.platform == "darwin" else LINUX_DATA_DIR
    db_path = data_dir / "dbx.db"
    print(f"\n== DBX 本地库 {db_path}")
    if not db_path.exists():
        print("  不存在：DBX 还没运行过，或目录不对（--data-dir / DBX_DATA_DIR）")
        return 1
    # mode=ro：只读打开，DBX 同时在写也不影响
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)

    names = {}
    print("\n== 连接")
    rows = conn.execute("SELECT id, config_json FROM connections").fetchall()
    if not rows:
        print("  （没有连接）")
    for cid, raw in rows:
        cfg = json.loads(raw or "{}")
        name = cfg.get("name") or cid
        names[cid] = name
        target = f"{cfg.get('host', '')}:{cfg.get('port', '')}/{cfg.get('database', '') or ''}"
        print(f"  [{name}] {cfg.get('db_type', '?')} {target}")
        # 密码应只以 dbxenc1 信封存在 connection_secrets.secret_enc；config_json 和明文列都应为空
        plain_cfg = bool(cfg.get("password")) or "password=" in str(cfg.get("connection_string") or "").lower()
        secrets = conn.execute(
            "SELECT key, length(coalesce(secret, '')), substr(cast(secret_enc AS text), 1, 7) "
            "FROM connection_secrets WHERE connection_id = ?", (cid,)).fetchall()
        plain_secret = any(n > 0 for _, n, _ in secrets)
        enc = any(prefix == "dbxenc1" for _, _, prefix in secrets)
        if plain_cfg or plain_secret:
            src = "明文"
            warns.append(f"连接 {name} 的密码有明文存储，在 DBX 里重新保存一次密码")
        elif enc:
            src = "加密（dbxenc1，密钥在系统钥匙串）"
        else:
            src = "未保存"
        tz = url_time_zone(cfg.get("url_params"))
        print(f"    密码：{src}；time_zone 参数：{tz or '未设置（会话时区以服务端为准）'}")

    print("\n== MCP 权限（DBX 设置 → MCP）")
    row = conn.execute(f"SELECT json_extract(settings_json, '$.{POLICY_KEY}') FROM app_settings WHERE id = 1").fetchone()
    policy = json.loads(row[0]) if row and row[0] else None
    if policy is None:
        print("  从未配置：默认可写（数据读写模式），所有连接、所有工具都开放")
        warns.append("MCP 权限从未配置，默认可写、全部开放：在 DBX 设置 → MCP 里设为只读并限定连接和工具")
    else:
        read_only = policy.get("readOnly", False)
        print(f"  模式：{'只读' if read_only else '可写'}"
              + ("，允许危险 SQL" if policy.get("allowDangerousSql") else ""))
        if not read_only:
            warns.append("MCP 全局模式不是只读")
        allowed = policy.get("allowedConnectionIds")
        groups = policy.get("allowedGroupIds") or []
        if allowed is None:
            print("  允许的连接：全部（未限定）")
            warns.append("允许的连接未限定：以后在 DBX 里新建的连接（包括生产库）会自动暴露给 MCP")
        else:
            shown = [names.get(i, f"{i}（已不存在）") for i in allowed]
            print(f"  允许的连接：{', '.join(shown) or '（无）'}" + (f"；分组 {', '.join(groups)}" if groups else ""))
        tools = policy.get("allowedToolNames")
        if tools is None:
            print("  工具：全部（未限定）")
            warns.append("工具未限定：dbx_execute_query / dbx_execute_batch 等可写路径也开放，只靠全局只读兜底")
        else:
            print(f"  工具：{', '.join(sorted(tools))}")
            extra = sorted(set(tools) - READ_TOOLS)
            if extra:
                warns.append(f"工具白名单里有只读查库用不到的工具：{', '.join(extra)}")
        # 连接、分组、数据库级规则都会影响实际权限（dbx-core ai/mcp_policy.rs）；
        # executionModeConfigured 缺省为 true（storage.rs default_mcp_connection_execution_mode_configured）
        for rule in policy.get("connectionPolicies") or []:
            name = names.get(rule.get("connectionId"), rule.get("connectionId"))
            mode = "只读" if rule.get("readOnly") else "可写"
            print(f"  连接规则 [{name}]：{mode}")
            if not rule.get("readOnly") and rule.get("executionModeConfigured", True):
                warns.append(f"连接 {name} 有单独的可写规则")
            for db_rule in rule.get("databasePolicies") or []:
                if not db_rule.get("readOnly"):
                    warns.append(f"连接 {name} 的数据库 {db_rule.get('databaseName', '?')} 有单独的可写规则")
        for rule in policy.get("groupPolicies") or []:
            mode = "只读" if rule.get("readOnly") else "可写"
            print(f"  分组规则 [{rule.get('groupId')}]：{mode}")
            if not rule.get("readOnly"):
                warns.append(f"分组 {rule.get('groupId')} 有可写规则，作用于分组下的所有连接")
        if policy.get("queryTimeoutSecs"):
            print(f"  查询超时：{policy['queryTimeoutSecs']} 秒")

    print("\n== 提示")
    if warns:
        for w in warns:
            print(f"  🟡 {w}")
    else:
        print("  ✅ 没有发现问题")
    return 0


if __name__ == "__main__":
    sys.exit(main())
