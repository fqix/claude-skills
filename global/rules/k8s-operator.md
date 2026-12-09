---
paths:
  - "**/PROJECT"
  - "**/api/**/*_types.go"
  - "**/internal/controller/**"
  - "**/controllers/**"
  - "**/config/{rbac,crd}/**"
---

# Operator / Controller
- 沿用项目已有框架（kubebuilder / operator-sdk / controller-runtime / client-go），不混用
- 修改 API types 或 kubebuilder marker 后运行 `make generate manifests`（或项目对应命令）；不手改生成文件（`zz_generated.*`、`config/crd/bases`、clientset / lister / informer）
- Reconcile 必须幂等；状态写 `status` 子资源；资源版本冲突时重新入队，不当作错误
- 正确设置 OwnerReference；需要清理外部资源时用 finalizer
- RBAC 用 kubebuilder marker 声明，按最小权限给
