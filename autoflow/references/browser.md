# 浏览器登录（browser step）

- 用途：自己或公司运维的 Web 系统（内部 Grafana、JumpServer Web、带 TOTP 的 SSO）。动作有 `goto`、`fill`（`text` / `send` / `send_reg`）、`click`、`press`、`wait_for`、`wait_url`，页面文字命中 `fail` 立即中止。另外还有 `select`（按 `value` 或 `label` 选下拉框选项）、`read`（把元素文字读成一个名字，同一步骤里用 `fill` 的 `from` 填回，声明成 `outputs` / `sensitive_outputs` 后传给后面的步骤；读到的值不进日志）、`frame`（进入 iframe，再写一个就进入它里面的 iframe，`frame: ''` 回到页面）、`window`（`new` 切到刚打开的新窗口，有好几个时取最先打开的那个，`{url: 正则}` 按地址选，`main` 切回），以及写在任意动作旁边的 `if: {read: 名字, match: 正则}`（读到的值匹配时才执行这个动作）。写法见 autoflow 仓库 README 的「Browser logins」一节，里面有一段完整的 Grafana 登录配置。`examples/authentication-test.yaml` 有 11 个对着公开练习站 Authentication Test 可以直接运行的例子（分页登录、慢响应、动态字段名、下拉框、页面上的验证码、安全问题、iframe、新窗口、TOTP 加会话复用），里面的密码和种子是对方公布的测试值，只作演示，真实的秘密仍然用密钥库来源。
- 会话保存在 `~/.local/state/autoflow/browser/<state>.json`（0600，含 cookie，按密码对待）；配 `check.browser` 后只有会话失效才重新登录。同一个 flow 用于多个主机时，`state` 写成模板（如 `web-{{.params.host}}`），每个主机一份会话，否则会互相覆盖。
- 首次使用要 `autoflow browser install`：会下载 Playwright 驱动和 Chromium（约 800 MB，Linux 实测：浏览器 681 MB + 驱动 135 MB，放在用户缓存目录）。这是下载操作，先告诉用户大小和位置，等批准；`autoflow browser status` 只读检查。
- 写选择器前先只读看页面：可以用 Claude 的浏览器工具打开登录页，读出表单字段的 `name` / `id` / `autocomplete`，不要猜。调试时可临时加 `headed: true` 让用户看到窗口。
- Go 正则（RE2）不支持 `(?!...)` 之类的环视，`wait_url` / `expect_url` 用白名单写法，例如 `'^https://grafana\.example\.com/(?:$|d/)'`；`autoflow lint` 会报出不支持的写法。
- 不写 `state` 时每次用全新的浏览器、不保存会话。适合每次都必须看到登录页的场景（如 OAuth 设备授权批准）。
- OAuth：对接自己的 IdP（Keycloak / Dex 等）的设备授权和客户端凭据。模板从旧标签取：`git show v0.6.1:examples/oauth.yaml`（Keycloak 版，当前的示例目录里没有）。按它的约定，token 存在 `~/.cache/autoflow/oauth/<名字>.json`（0600，含 access / refresh token，按密码对待，不要 cat 到对话里），check 输出 `expires_in`，`autoflow check` 会显示到期时间。换 IdP 时按页面实际字段改选择器。
- 不用于 Google、GitHub 等公共登录：它们会拦截自动化浏览器，也不要尝试伪装或绕过人机验证。这些场景用 token（`examples/github.yaml`、`examples/google-cloud.yaml`）。
