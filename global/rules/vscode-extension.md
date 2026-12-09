---
paths:
  - "**/extension.ts"
  - "**/.vscodeignore"
---

# VS Code 插件与远程开发
- 插件需考虑远程场景：明确 `extensionKind`（ui / workspace），区分代码运行在本地还是远程扩展宿主
- 文件访问用 `vscode.workspace.fs` 和 `Uri`，不直接用 Node `fs` 拼本地路径，保证 Remote-SSH / Dev Containers / WSL 下可用
- 远程主机上的修改同样遵循全局 CLAUDE.md「SSH 与远程主机」的批准规则
