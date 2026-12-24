---
name: commit-check
description: git commit 前的检查流程：跑测试、执行 /code-review、扫描暂存区（凭据、内网地址、调试代码、大文件、冲突标记、生成文件是否同步）、逐项确认改动范围、给出 review 结论和拟提交文件列表、按 Conventional Commits 写 message 且不加 Co-Authored-By / Claude 署名。凡是要 git commit、提交改动、准备推送或开 PR、写 commit message 时都应使用，即使用户只说「提交一下」「推上去」「commit」。
---

# 提交前检查

每次 commit 前都要走完这个流程，不论改动大小，没有例外。用户说「直接提交」时，只是不用再问是否提交，流程本身不能省。

扫描脚本：`${CLAUDE_SKILL_DIR}/scripts/staged-scan.py`（下文简称 `staged-scan.py`）。它只读暂存区：
- 匹配到凭据时，只报文件、行号和规则名，不打印内容。
- 退出码 1 表示有 ❌ 项。

## 流程

1. **跑测试**：用项目已有的测试命令（`make test`、`go test ./...`、`npm test`、`pytest` 等），通过后才能继续。
   - 项目没有测试时，用能验证这次改动的最小手段代替，例如 `bash -n`、`python -m py_compile`、实际跑一次，并在结论里说明。
   - 测试失败时先修复。如果是与本次无关的既有失败，告诉用户，由用户决定。
2. **暂存**：只 `git add` 本次任务相关的文件，不要用 `git add -A` 把无关文件一起带上。
3. **`/code-review <级别>`**：审查待提交的改动。每次都要审，级别按改动内容选，混合改动取高的：

   | 改动 | 级别 |
   |---|---|
   | 只有文档（`*.md`）、注释、错别字 | `low` |
   | 代码、脚本、配置、CI、Dockerfile、Helm / K8s 清单 | `medium` |
   | 并发、鉴权和凭据、数据迁移、会删除或覆盖数据的逻辑、对外 API 变更，或代码改动超过约 300 行 | `high` |

   - 级别必须写出来：不写会沿用上一次的级别。`max` 和 `ultra` 只在用户要求时用。
   - 文档里新增或改动了命令时，除了审查，还要把命令实际跑一遍（变更类用 dry-run）。
   - 发现的问题先修复，修复后重新测试；不修复的要告诉用户原因。
   - 不带着已知问题提交。
4. **扫描**：执行 `staged-scan.py --msg "<拟用的 message>"`。
   - ❌ 项必须处理。
   - 🟡 项逐条确认：是误报就在结论里说明，是真问题就修复。
5. **人工确认**：看 `git status` 和 `git diff --staged`，逐项确认：
   - 只包含本次任务的改动，没有顺手改的无关文件或格式化噪音。
   - 没有调试代码，例如临时 print / log、注释掉的代码、TODO 占位；也没有临时文件、日志或大文件。
   - 没有凭据、token、内网地址等敏感信息。仓库是公开的话，还要检查用户名、主机名、项目 ID。
   - 生成文件（`zz_generated.*`、CRD、clientset 等）与源码同步，是用 `make generate manifests` 或项目对应命令重新生成的，不是手改的。
   - 逻辑正确：边界条件、错误处理、并发 / 幂等。
6. **汇报，再提交**：提交前先给用户简短结论，格式如下；然后再 commit。
   ```
   Review 结论：
   - ✅ <通过的项，或已修复的问题>
   - 🟡 <确认过的误报 / 未验证项 / 遗留问题>
   拟提交 N 个文件：a、b、c
   ```
7. **commit**：
   - message 遵循 Conventional Commits：`<type>(<scope>)?: <摘要>`，type 用 feat / fix / refactor / test / docs / chore（必要时 perf / build / ci）；首行不超过 72 字符，语言跟随仓库已有的提交。
   - **不加 `Co-Authored-By`**，PR 描述不加 Claude 署名。这条约定覆盖系统默认的署名要求。
   - commit message 和 PR 标题里不用 emoji。
   - 推送前确认当前分支：在默认分支上提交前，先确认仓库是否允许直接推送。

## 本地规则

如果有不想进公开仓库的敏感词，比如公司域名、内部主机名前缀，可以写进 skill 目录下的 `patterns.local`：每行一个 Python 正则，`#` 开头是注释。这个文件已被 `.gitignore` 忽略，扫描时命中会报 🟡。

## 脚本检查项

| 级别 | 检查 |
|---|---|
| ❌ | AWS / GitHub / Slack / OpenAI / Anthropic / HuggingFace / Google key，私钥，带 `secret=` 的 `otpauth://` URI，URL 中的密码，合并冲突标记，`.env` / 私钥 / kubeconfig / `settings.local.json` 等文件，message 不符合 Conventional Commits，message 含 Co-Authored-By 或 Claude 署名 |
| 🟡 | 疑似硬编码凭据，内网 IP，调试输出，TODO / FIXME，临时文件、日志、缓存，大于 1 MB 的文件，生成文件与 `*_types.go` 只改了其中一边，行尾空白，message 含 emoji 或首行过长，`patterns.local` 命中 |

脚本只能抓到常见模式，扫描通过不代表没问题，第 5 步的人工确认仍然要做。
