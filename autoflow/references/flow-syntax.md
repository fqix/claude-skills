# 编排语法：条件、依赖图、步骤间传值、失败处理、handoff

完整字段见 autoflow 仓库 README 的「Configuration reference」。

- **条件（when）**：❗ `when` 是 [expr](https://expr-lang.org) 表达式，不是模板。
  - 结果必须是布尔值，按真值判断的要写成显式比较：`params.host != ""`，不是 `params.host`；`reg.x.rc == 0`，不是 `reg.x.rc`。
  - 可读 `vars.<名>`、`params.<名>`、`reg.<名>.rc` / `.out`、`steps.<id>.outcome` / `.rc` / `.outputs.<键>`，`on_fail` 里还有 `fail.step` / `fail.error`；id 带 `-` 写 `steps["my-id"]`。名字要直接写出，不能计算（`reg[params.x]` 过不了 lint）。
  - 常用运算符：`== != < <= > >=`、`&& || !`（或 `and or not`）、`contains`、`startsWith`、`endsWith`、`matches`（正则）、`in`。
  - 读不到秘密：sensitive register 的 `.out`、敏感输出、`pass` 都读不到。读一个没执行过的步骤的 register 会报错（不会当成 `rc == 0`），即使它在 `||` 的另一侧。
  - lint 会编译并检查类型、检查名字是否存在；在依赖图里，`when` 读到的步骤和 register 也必须在 `needs` 里。
  - `--dry-run` 只计算只读 `vars` / `params` 的 `when`，读了 `reg` / `steps` 的显示 ❓。

- **依赖图（needs）**：step 加 `id` 和 `needs: [id...]`，flow 就按依赖图执行。互不依赖的步骤并行（`max_parallel` 默认 4），出现失败立即取消其他步骤、再执行 `on_fail`。
  - 只有步骤之间真的互相独立时才用，例如多个集群 / 主机的只读检查；有先后关系的操作仍写成顺序步骤。
  - 步骤只能读取它（直接或间接）依赖的步骤的 register，lint 会检查；含 handoff / proxy 的 flow 不能用 needs。
  - 执行前会打印依赖图（每步一行：`L<层>  <id>  <- <needs>`）。先用 `autoflow run <flow> --dry-run` 看图和分层，再真实执行。模板见 autoflow 仓库的 `examples/dag.yaml`。

- **步骤间传值（outputs）**：同 GitHub Actions 的 `$GITHUB_OUTPUT`。
  - 带 `id` 的 run / interact 步骤往 `$AUTOFLOW_OUTPUT` 追加 `key=value`（多行用 `key<<EOF` ... `EOF`），并在 `outputs: [key]` 里声明；后面用 `{{.steps.<id>.outputs.<key>}}` 读取。
  - `{{.steps.<id>.outcome}}`（success / failure / cancelled / skipped）和 `.rc` 可用于 `when` 和 `on_fail`；`when` 里写 `steps.<id>.outcome == "failure"`。
  - 只需要一两个值时优先用 outputs，不要用 `register` 再在模板里切字符串。
  - 密码、token 放 `sensitive_outputs`，只能用 `send_reg: <id>.<key>` 发送；`$AUTOFLOW_OUTPUT` 是管道，不落盘。模板见 `examples/outputs.yaml`。

- **失败后分支**：`ignore_error: true` 的 step 失败后流程继续，`register` 仍会记下失败时的 `rc` 和输出。后面的 step 用 `when: 'reg.<名字>.rc != 0'` 只在失败时执行，用 `when: 'reg.<名字>.rc == 0'` 只在成功时执行。典型用法：先静默刷新 token，失败才走完整登录。

- **on_fail**：flow 失败（包括执行后 check 仍不满足）时按顺序执行的清理步骤。
  - 模板可用 `{{.fail.step}}` 和 `{{.fail.error}}`；`when` 里写 `fail.step` / `fail.error`（例如 `when: 'fail.error contains "timeout"'`）。
  - 每步独立执行，失败只记 🟡；返回的仍是原错误；Ctrl-C 后也会执行。
  - 写修改类 flow 时，优先把回滚写进 `on_fail`。
- **sensitive + send_reg**：用命令临时取到的值（一次性 token 等）不要写进模板。
  - 用 `register` 加 `sensitive: true` 保存，再用 interact 的 `send_reg` 发给提示。
  - lint 会拒绝模板里引用敏感 register 的 `.out`；执行时输出显示「sensitive：输出已隐藏」。
- **handoff**：interact 加 `handoff: true`，自动应答完（命中 `success`，或每条应答都用过）后把终端交还给用户。
  - 配了 `success` 的 interact 可以不写 `answers`，用来「启动程序、等某个提示出现、交还终端」，例如 `claude auth login`（模板见 `examples/claude-code.yaml`）。
  - 典型用法：自动过 OTP 后进入远程 shell。
  - 只能由用户在交互式终端里运行。Claude 的 Bash 工具没有终端，会报「handoff 需要在交互式终端里运行」：这时把命令给用户自己执行，不要尝试绕过。
  - 含 handoff 的 flow 不能批量执行。

## 报错对照

| 现象 | 处理 |
|---|---|
| lint 报 `when: expected bool, but got string` 之类 | 表达式结果不是布尔值，例如 `when: 'params.host'`。改成显式比较 `params.host != ""` |
| 某一步报 `when: register "x" has not been set` | `when` 读了一个没执行过（被跳过）的步骤的 register。改成先判断那一步的 `steps.<id>.outcome`，或让登记 register 的步骤总会执行 |
| lint 报 `shell syntax error at line N, column M: ...` | 字符串形式的命令有 shell 语法错误（行列号从命令第一行算起）。修正语法，或改成数组形式；靠模板拼出引号、`fi` 等语法的命令也会报错，要改成数组形式 |
| lint 报 `needs cycle: edge between 'x' and 'y' would create a loop` | `needs` 成环，报的是闭合环的那条依赖。`ensure dependency cycle: ...` 同理，是 flow 之间通过 `ensure` 成环 |
| `declared outputs not written to $AUTOFLOW_OUTPUT: x` | 命令没写出声明的键：检查是不是写到了 stdout（要 `>> "$AUTOFLOW_OUTPUT"`），或命令提前退出。只在部分情况下才有的值不要声明，或者总是写一个空值 `x=` |
| lint 报 `uses step "x", which has not run yet` / `which it does not need` | 引用了后面才执行的步骤，或依赖图里没 `needs` 它。调整顺序或补上 `needs`，不要删掉引用绕过 |
| lint 报 `cannot read an id with '-'` | 模板里写不了 `.steps.cluster-a`；要在模板里读输出的步骤，id 不要带 `-`（`send_reg: cluster-a.key` 不受影响） |
