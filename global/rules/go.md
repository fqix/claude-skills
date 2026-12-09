---
paths:
  - "**/*.go"
  - "**/go.mod"
---

# Go
- 格式化用 `gofmt` / `goimports`；项目有 golangci-lint 配置（`.golangci.yml` / `.golangci.yaml` / `.golangci.toml`）就跑一遍
- 错误用 `fmt.Errorf("...: %w", err)` 包装上下文
