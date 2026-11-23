# F11 Wave-1 流程纠正记录

日期：2026-11-23
关联审核：REV-050

## 事实

独立 `/message-templates` 页面在编码前没有单独的冻结逐任务 TDD 计划。它属于
已经存在的 F11.01-A、API11 和 T07 范围，没有新增 schedule、send、quota、
媒体或 provider 写能力，但仍违反了 `DEVELOPMENT-DIRECTION-GUARD.md` 对
“编码前必须有冻结逐任务计划”的流程门禁。

事后验收、全量 CI 或本纠正记录都不能倒推为事前计划批准，也不能扩大
F11.01-A 或 AC11.01 的产品范围。

## 纠正

- 将该页面保留为既有 F11.01-A/API11 契约下的实现，不据此开启新功能。
- 后续任何模板页、Campaign 或内容预设扩展必须先有包含文件、失败测试、
  运行命令、预期结果和提交边界的冻结 TDD 计划。
- REV-050 合并审核必须明确记录本流程例外；完整 T07/F11/AC11.01 仍为进行中。
- schedule/send/quota、带媒体预设和真实 provider 模板同步继续禁止，直到
  对应决策与外部能力证据获批准。

## 验证

合并后已在同一构建上完成 Campaign/validate、独立模板页、内容预设、
F19 Settings、F21 运行日志和在线成员的真实 Chrome/MySQL smoke；证据位于
`docs/delivery/artifacts/f11-wave1-merged/`。
