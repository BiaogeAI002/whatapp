# G5 · 仓外 SDK 兼容面（428 响应联合收窄）

状态：**开放（但影响面已量化，当前为 0）** · 基线 `main@4eaae0d` · 责任人 后端BE

本页回答 [DEBT-LEDGER](./DEBT-LEDGER.md) G5 行留的问题：可空性/兼容风险到底影响谁、多大、怎么发布。**不改任何契约与代码**，只做只读评估。

## 1. 结论

1. **当前影响面为 0。** `@wa/api-client` 是 `"private": true`、`exports` 只开 `"."`、仓内只有 `client.ts:1` 一处 import 生成文件、全仓 `responses[` 类型引用 0 处；且 `ApiError.status` 是 `number`，不受响应联合收窄影响。没有任何仓外消费者存在。
2. **风险要等「发布 SDK」才成立。** 那一天破坏面可以精确界定为「直接消费生成 `paths[...]["responses"]` 联合的消费者」，而不是「所有用 SDK 的人」。
3. **不需要回滚、不需要回填 428、不需要改运行时。** 回填反而会把 G10 已清的 73 条多报重新引回来。

## 2. 变更事实（绑 `dbbd0d0` → 合并 `af583eb`）

| 工件 | 428 声明数 | 变化 |
| --- | --- | --- |
| `Service/contracts/openapi.lock.json` | 113 → 40 | −73，diff +3/−733 |
| `docs/api/OPENAPI-31.json`（手写） | 101 → 40 | −61，diff +1/−597 |
| `packages/api-client/src/generated/schema.d.ts` | 113 → 40 | −73 块，diff +2/−659 |

契约总量不变：**205 operations / 168 paths**，全部在 `/api/v1/` 单一命名空间下（另有 `GET /health`、`GET /version` 两个根路径）。

被删的 73 条按方法：**GET 45 / POST 26 / DELETE 2**；按模块：

| 模块 | 条数 | 模块 | 条数 |
| --- | --- | --- | --- |
| contacts / conversations / privacy-requests / visitor-conversations | 各 6 | api-keys / dictionaries / exports / keyword-rules / message-templates / quick-replies | 各 3 |
| campaigns / contact-imports | 各 5 | keyword-scans / messages | 各 2 |
| announcements / content-presets / settings | 各 4 | api-requests / api-usage / keyword-hits / keyword-monitor / keyword-view-baselines | 各 1 |

保留的 40 条按方法：**POST 21 / PATCH 14 / DELETE 4 / PUT 1**。其中 `platform-*` 前缀**删除 0 条**、保留 2 条（`platform-jobs` 的 cancel / retry）——平台面的 428 声明完全没有动。

唯一 428 抛点是 `Service/app/modules/identity/api.py::_if_match_version`；收窄的依据是运行时可达性，不是 HTTP 方法猜测。

## 3. 生成物形状

`openapi-typescript` v7.4 按 `paths` 输出，428 是 `responses` 下的一个字面量键：

```ts
paths["/api/v1/api-keys"]["get"]["responses"]["428"]: {
  headers: { [name: string]: unknown };
  content: { "application/json": components["schemas"]["ErrorBody"] };
};
```

收窄后该键**不存在**。`components["schemas"]` 一个都没改，`ErrorBody` 形状不变。

## 4. 影响面矩阵

| 消费方式 | 会否编译失败 | 依据 |
| --- | --- | --- |
| `ApiClient` 方法 + `ApiError` | **否** | `ApiError.status: number`（`packages/api-client/src/client.ts:491`），`number === 428` 永远合法 |
| `import type { components }` / 导出的具名视图类型 | **否** | 所有 `components["schemas"]` 未改 |
| 从 `@wa/api-client` 子路径 deep-import 生成文件取 `paths` | **否（当前不可达）** | `"exports": { ".": "./src/index.ts" }`，生成文件不在导出面内 |
| 直接消费 `responses` 联合的自建客户端 | **是（仅当将来对外发布且绕过以上约束）** | 见下 |

若将来可达，失败形态是三类 TypeScript 错误：

- `type R = paths["/api/v1/contacts"]["get"]["responses"]["428"]` → **TS2339** 属性不存在
- `if (res.status === 428)`（`res` 取自 `responses` 联合）→ **TS2367** 比较无重叠
- `switch (res.status) { case 428: … }` → **TS2678** 不可比较

## 5. 为什么当前是 0：三个闸门

1. **不发布**：`packages/api-client/package.json` 的 `"private": true`，npm 不会发布。
2. **不暴露**：`exports` 只有 `"."`；`index.ts` 只 re-export `client` 里的具名类型，不 re-export `paths`/`components`。外部拿不到 `paths`。
3. **不引用**：除 `client.ts:1` 外，`vue/` 与 `packages/` 下 `generated/schema` import **0 处**、`responses[` 引用 **0 处**。

三个闸门任意一个被打开，才需要重新评估；见第 7 节。

## 6. 将来发布 SDK 时的升级建议

- **版本**：`0.1.0 → 0.2.0`。0.x 阶段里破坏性变更走 **minor**，不要只发 patch；等进入 1.x 后才按 major 走。
- **release note 必须写清三件事**（可直接抄）：
  1. 租户面 **73 个 operation 不再声明 428**；平台面未动，保留 40 个（其中含 `platform-jobs` 的 cancel/retry）。
  2. **用 `ApiError.status` 判断的不受影响**——它仍然是 `number`。
  3. 直接消费 `paths[...]["responses"]` 的生成客户端需要删掉 `428` 分支，否则报 TS2339 / TS2367 / TS2678；请按本页第 2 节的模块表逐个核对。
- **不建议**的做法：把 428 回填到共享响应里"兼容"——那会重新引入 G10 清掉的 73 条多报，且与运行时行为不符。
- **另算一笔**：如果将来把 `ApiError.status` 从 `number` 收紧成状态码字面量联合，那会是**另一个独立的破坏性变更**，必须与本次分开记录、分开发版说明。

## 7. 重新评估的触发条件

出现任意一条就要重跑第 2 节的清点并更新本页：

1. `@wa/api-client` 去掉 `"private": true` 或把 `exports` 扩到子路径。
2. 任何仓库内代码开始 deep-import `generated/schema`。
3. `ApiError.status` 的类型被收紧。
4. 新增 `/api/` 之外的命名空间或第二套 lock 工件。

## 8. 与台账其他行的关系

G2（组件改名 breaking）、G3（operationId 改名 breaking）、D1b（类型收窄 breaking）同属「声明层破坏性变更」。此前处理方式一致：记为已知破坏性变更，随版本说明与迁移映射发布，不回滚、不保留旧声明。本页沿用同一口径，因此 G5 与它们在发布时应当**合并成一份 SDK release note**，而不是各自单独说明。

## 9. 复现命令

```bash
# 428 数量（lock / 手写 / TS）
python3 - <<'PY'
import json
d = json.load(open('Service/contracts/openapi.lock.json'))
print(sum(1 for it in d['paths'].values() for m, op in it.items()
          if m in {'get','post','put','patch','delete','head','options','trace'}
          and '428' in (op.get('responses') or {})))
PY
grep -c '"428"' docs/api/OPENAPI-31.json
grep -c '        428:' packages/api-client/src/generated/schema.d.ts

# 三个闸门
python3 -c "import json;p=json.load(open('packages/api-client/package.json'));print(p['private'], p['exports'])"
grep -rn "generated/schema" vue/ packages/ --include="*.ts" | grep -v "api-client/src/client.ts"
grep -rn "responses\[" vue/ packages/ --include="*.ts"

# 唯一 428 抛点
grep -rn "status_code=428" Service/app
```
