---
name: repo-setup
description: 按统一约定检查和配置自己名下的 GitHub 仓库：合并方式、合并后删分支、Actions token 权限、main 分支规则集、Prow 风格的 /lgtm /approve 合并命令（调用 fqix/.github 的公共可复用工作流）、MERGE_TOKEN、Dependabot、topics。凡是新建或开源一个仓库、给仓库加 /lgtm 或分支保护、问「几个仓库配置一样吗」「哪个仓库还没接入」、要修改 fqix/.github 里的公共工作流、某个仓库的 /lgtm 不合并或报权限错误，都应使用，即使用户只说「把这个仓库也配上」。
---

# repo-setup：仓库约定的检查与接入

公共工作流放在 `fqix/.github`（本地 `~/github/my-work/.github`），各仓库只留调用文件，改一处全部生效。本 skill 分两部分：
1. **检查**：用脚本列出各仓库和约定不一致的地方。
2. **接入 / 修正**：逐项给出命令，等用户批准后执行。

脚本：`~/.claude/skills/repo-setup/scripts/repo_check.py`（下文简称 `repo_check.py`），只调用 `gh api` 的 GET 接口。

## 约定

| 项 | 期望 | 说明 |
|---|---|---|
| 合并方式 | 允许 merge commit | `/approve` 用 `gh pr merge --merge` 合并，标题用仓库默认的 merge commit 信息；规则集不能要求线性历史 |
| 合并后删分支 | `delete_branch_on_merge: true` | 🟡 级：用户还没决定统一打开 |
| `allow_auto_merge` | `false` | 合并只走 `/lgtm` + `/approve` |
| 默认 token 权限 | `read` | 各工作流按需声明 `permissions` |
| 规则集 `main-protection` | 默认分支禁止删除、禁止非快进推送，仓库管理员可绕过 | 照抄 `fqix/autoflow` 的规则集 |
| lgtm | `.github/workflows/lgtm.yml` 只调用公共工作流 | 见下文模板 |
| Actions 可批准 PR | `can_approve_pull_request_reviews: true` | `/lgtm` 以 github-actions 身份批准 |
| `MERGE_TOKEN` | 已设置 | 🔒 由用户自己创建和设置，见下文 |
| Dependabot | 有 `.github/dependabot.yml` | 按生态分组；commit 前缀依赖用 `build`、actions 用 `ci`，`include: scope`；不能自动升级的包写注释说明原因 |
| topics | 覆盖 `package.json` 的 keywords | 仅供参考，不强制 |

## 检查

```bash
~/.claude/skills/repo-setup/scripts/repo_check.py fqix/autoflow fqix/tapline   # 不带参数：当前账号名下所有公开、非 fork、未归档的仓库
```

每个仓库一段，每项 ✅ / 🟡 / ❌ / ⏩（未接入 lgtm）。有 ❌ 时退出码 1。把结果整理成表给用户，再问要修哪些。

## 接入 / 修正

以下都是修改仓库设置或推送，按全局约定：先列出完整命令和作用的仓库，用户批准后才执行，每次批准只管当次。

**规则集**：从 autoflow 复制。
```bash
gh api repos/fqix/autoflow/rulesets --jq '.[] | select(.name=="main-protection") | .id'   # 取 id
gh api repos/fqix/autoflow/rulesets/<id> | jq '{name,target,enforcement,conditions,bypass_actors,rules:[.rules[]|{type}]}' > /tmp/ruleset.json
gh api -X POST repos/<owner>/<repo>/rulesets --input /tmp/ruleset.json
```

**仓库和 Actions 设置**：
```bash
gh api -X PATCH repos/<owner>/<repo> -F delete_branch_on_merge=true -F allow_auto_merge=false
gh api -X PUT repos/<owner>/<repo>/actions/permissions/workflow -f default_workflow_permissions=read -F can_approve_pull_request_reviews=true
```

**lgtm 调用文件**：放在 `.github/workflows/lgtm.yml`，走 PR。合并这个 PR 时用的还是默认分支上的旧版本（`issue_comment` 总是读默认分支的工作流），合并后的下一个 PR 才会用到新的。
```yaml
name: lgtm

on:
  issue_comment:
    types: [created]
  pull_request:
    types: [synchronize]

permissions:
  contents: read
  checks: read
  issues: write
  pull-requests: write

jobs:
  lgtm:
    uses: fqix/.github/.github/workflows/lgtm.yml@main
    secrets:
      MERGE_TOKEN: ${{ secrets.MERGE_TOKEN }}
```
- `permissions` 必须写在调用方：被调用的工作流不能提升权限。
- secret 按名字显式传入：GitHub 文档只说 `secrets: inherit` 适用于同一组织或企业，没提个人账号。
- 调用方的 job 不要设 `concurrency`：公共工作流里已经有 `lgtm-<PR 号>` 这个 group，两边用同一个 group 会互相取消。

**MERGE_TOKEN**：👉 由用户在 GitHub 网页上创建 fine-grained token（只授权这个仓库，Contents、Pull requests、Workflows 都给 read/write；没有 Workflows 权限时，改了工作流的 PR 合并不了），然后自己执行 `gh secret set MERGE_TOKEN -R <owner>/<repo>`。不要替用户输入或保存 token。

**Dependabot**：参考已接入仓库的 `dependabot.yml`（Go 看 autoflow，npm 看 mac-container / tapline），按这个仓库实际的生态写，不照抄。

接入后再跑一次 `repo_check.py <仓库>`，确认都是 ✅。

## 修改公共工作流

- 本地仓库在 `~/github/my-work/.github`，各仓库引用 `@main`，推上去就对所有仓库生效。
- 先在一个仓库开测试 PR，跑通 `/lgtm`、推送后自动去掉 lgtm、`/lgtm` + `/approve` 合并，再告诉用户已生效。
- 改完用 `actionlint` 校验。`fqix/.github` 有 `main-protection` 规则集。
- 文件头部的注释说明了命令和调用方式；行为有变化时同步更新它，以及接入仓库里描述 `/lgtm` 的 README 和 CLAUDE.md 段落（例如 autoflow 的 CLAUDE.md 和两份 README）。

## 排障

- `/lgtm` 没反应：命令要单独占一行（一条评论可写多行命令，按顺序执行；有一行写错整条都不执行），评论人要有 write 权限（`author_association` 对只读协作者也显示 COLLABORATOR，工作流会再查一次权限）；看仓库 Actions 页里的 `lgtm` 运行。
- 评论上的 reaction 表示结果：👀 处理中，👍 完成（改了标签或已合并），😕 失败（PR 里还会有一条 ❌ 评论附运行链接）。
- 报 `the MERGE_TOKEN secret is not set`：调用文件没传 secret，或仓库没设置。
- 批准失败（`could not approve`）：仓库的 Actions 设置没打开「允许 GitHub Actions 创建和批准 PR」。
- 改了工作流的 PR 合并时报权限错误：MERGE_TOKEN 缺 Workflows 权限。
