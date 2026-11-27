# 负向覆盖：状态码「验收可用性」口径

- 统计基准：`2448147`（本文件提交时的 base）；契约权威源 `Service/contracts/openapi.lock.json`；数据由文末脚本可复算。
- 目的：区分「契约里声明了某状态码」与「这个状态码在该 operation 上真的可达、且有用例钉住」，避免把样板继承当覆盖、把声明当事实。

## 0. 结论（先看这五条）

| 状态 | 声明 op | 可作操作级验收门禁？ | 条件 |
| --- | --- | --- | --- |
| 428 | 40 | **能**（唯一全部可达的码） | 缺 `If-Match`；已对账 40/40/0 |
| 401 | 203 | **能，但只算「认证守卫」一档** | 无会话/坏会话；共享依赖，不应按 op 数重复计分 |
| 403 | 203 | **能，op 级**（权限字符串各不同） | 用例用「有会话但缺该权限」的身份 |
| 404 | 203 | **只有 59 个 op 能** | 其余 139 个是共享样板继承，运行时不产生 404 |
| 409 | 203 | **只有 49 个 op 能** | 且必须写清是版本冲突还是业务冲突 |
| 422 | 205 | **能，但只当「请求形状」门禁** | 197 个由 FastAPI 自动生成，不证明业务校验 |

一句话：**L1 声明只是范围，不是证据。** 覆盖 = L2 可达 ∩ L3 断言；两者缺一，都不许写进覆盖率。

## 1. 三级证据模型

| 级 | 含义 | 判据来源 |
| --- | --- | --- |
| **L1 声明** | lock 里该 operation 的 `responses` 含该码 | `openapi.lock.json` |
| **L2 可达** | 该 operation 的运行路径真的会返回该码 | handler / 一跳 service 的 `status_code=N` 字面量；或框架行为（FastAPI 422、认证依赖 401、权限依赖 403） |
| **L3 断言** | 某测试函数里**同一函数**用该 op 的 URL 字面量 + 精确状态断言 | AST 扫描；`status_code == N` 才算，`in {…}` 不算 |

**只有 L2∩L3 计为覆盖。** L1 的继承噪音有多大：`AUTH_ERROR_RESPONSES` 把 `400/401/403/404/409/500/503`（外加 429）整套挂给所有引用它的路由；`428` 被刻意排除在共享集之外（`Service/app/modules/identity/api.py:66-73` 的 G10 注释），所以只有 428 是干净的 40/40。

## 2. 逐码判据

### 2.1 428 `PRECONDITION_REQUIRED`
- **可达类型**：APP_RAISE（唯一 raise 点 `identity/api.py:129`，被 19 个模块、38 处调用）。
- **门禁条件**：有效会话 + 写权限 + **不带** `If-Match` → 428；带上正确版本 → 非 428（对照）。
- **误判点**：`If-Match` 重复/格式错 → **400**，不是 428；`PATCH` 类用例必须用合法 body（FastAPI 先校验 body，否则先吃 422）。

### 2.2 401 `AUTH_REQUIRED`
- **可达类型**：GUARD（共享会话依赖 `M_SESSION`/`P_SESSION` + 少量 handler 内显式 raise）。
- **门禁条件**：请求不带有效会话 Cookie。
- **口径**：它是**共享依赖**，203 个 op 的 401 用的是同一段代码。因此：
  - 允许按 op 断言（证明该 op 确实挂了会话依赖）；
  - **不许**把 203 条 401 当成 203 个独立覆盖点计分——RED 只有一种破坏方式（摘掉会话依赖），所有 401 会一起红，说明它们不是独立证据。

### 2.3 403 `FORBIDDEN`
- **可达类型**：GUARD（`_require_permission` / `_guard` / `_member_context` 的权限串）。
- **门禁条件**：有效会话 + **缺该 op 所需的那个权限**。
- **口径**：op 级有效——每个 op 的权限串不同，去掉某 op 的权限检查只该红它自己。用例必须用「有会话、无该权限」的身份，不能用未登录（那是 401）。

### 2.4 404 `NOT_FOUND`
- **可达类型**：APP_RAISE（handler/service 的 `status_code=404`）。
- **门禁条件**：该 op 是「按 id 读/改/删」类，且用例指向不存在的 id。
- **不可达的 139 个**：list/create 类 op 在共享样板里声明了 404，但代码里没有 404 分支——**不许为它们写 404 用例**，那会写成一条永远绿或永远红的假测试。

### 2.5 409 `CONFLICT` / `VERSION_CONFLICT`
- **可达类型**：APP_RAISE。
- **门禁条件**：写清属于哪一类：
  - **版本冲突**：带过期 `If-Match` → `VERSION_CONFLICT`（先有 428 前置）；
  - **业务冲突**：唯一键/状态机/引用约束 → 各自的错误码。
- **不可达的 149 个**：禁止继承样板里的 409 当门禁；用例断言 409 前必须先证明该 op 有 409 分支。

### 2.6 422 `VALIDATION_FAILED`
- **可达类型**：AUTO_422（FastAPI 请求模型校验，197/205 自动生成）。
- **门禁条件**：合法会话 + 合法权限 + **非法请求体/参数**。
- **口径**：只证明「请求形状被校验」，不证明任何业务规则；业务 422（如未审批的 provider）需按 2.5 的方式单独定位 raise 点。

## 3. 可执行命令

### 3.1 声明清单（L1）
```bash
cd Service && python3 - <<'PY'
import json
d = json.load(open("contracts/openapi.lock.json"))
for st in ("401", "403", "404", "409", "422", "428"):
    ops = [f"{m.upper()} {p}" for p, ms in d["paths"].items() for m, op in ms.items() if st in op.get("responses", {})]
    print(st, len(ops))
PY
```

### 3.2 可达性分类（L2）—— 文末脚本
```bash
python3 negcov_probe.py 2>&1 | grep -v UNMATCHED
```
输出每码 `declared / app_raise / guard / auto422 / declared_only / unmatched`：
- `APP_RAISE`、`GUARD`（仅 401/403）、`AUTO_422`（仅 422）**可当门禁**；
- `DECLARED_ONLY` **一律不可当门禁**；
- `UNMATCHED`（本基准 5~7 个：list 型路由、`/health`、`/version`、`HEAD /file-downloads/{ticket}`）**必须人工判**，不计入自动统计。

### 3.3 断言有效性（L3）
判据：同一测试函数内，URL 字面量匹配该 op 路径，且 **精确** `status_code == N`。
- `status_code in {400, 428}` **不算覆盖**（反例：合并前 `files/test_file_delete_api.py:198`）。
- 动态拼出的 URL（`client.get(ticket_url)`）静态扫不到，只能按端点实跑或用 `--junitxml` 的失败身份补证；静态扫描的「未覆盖」永远是**上界**。

### 3.4 有效性复核（RED）
每条负向用例必须能通过「关掉产生该状态的分支」变红，且破坏点落在该分支上：
```bash
# 例：把 handler 的 _if_match_version(request) 换成常量 1，期望 428 变 200/409
# 跑完还原并确认产品面 0 行
git diff --stat -- Service/app
```
破坏点打在别的分支上（如 GET 侧或前置 404）不算 RED。

## 4. 现有批次怎么判

- **后端BE 的 409 批**：有效当且仅当每条都满足「该 op 是 APP_RAISE 的 409」+「RED 打在 409 raise 分支」。若断言的 409 来自共享样板而 handler 无 409 路径（`DECLARED_ONLY`），按本文**无效**，不计覆盖。
- **测试QA2 的 401 批**：有效，但按「共享守卫」计一档；把它们按 op 个数累加会虚增分母。判定方法：一次摘掉会话依赖，看是否全组一起红——若是，它们就是同一证据的多次采样。
- **428 批**：已按 40/40/0 对账，是唯一可当「操作级门禁」的状态。

## 5. 已知噪音与反例（写台账时直接引用）

1. `GET /api/v1/announcements` 声明了 404 和 409，但 list 端点不可能返回二者——样板继承的典型样本。
2. 共享集 `AUTH_ERROR_RESPONSES` 含 `400/401/403/404/409/500/503/429`；`428` 被 G10 注释明确排除，因此 428 的声明数（40）与可达数（40）相等，其余码不等。
3. `files` 的 `status_code in {400, 428}` 曾被当成覆盖，实际既没锁 428 也没断言错误码。
4. 本文件所有数字都由文末脚本在 `2448147` 上生成；换 base 后必须重跑，不许手改。

## 6. 附：negcov_probe.py（判据的可执行部分）

```python
import json, re
from pathlib import Path

ROOT = Path("Service/app")
lock = json.load(open("Service/contracts/openapi.lock.json"))
STATUSES = ("401", "403", "404", "409", "422", "428")


def routes():
    out = []
    for f in ROOT.rglob("*api.py"):
        lines = f.read_text().splitlines()
        for i, l in enumerate(lines):
            m = re.match(r'^@(\w+)\.(get|post|put|patch|delete)\(', l)
            if not m:
                continue
            rp = None
            for j in range(i, min(i + 40, len(lines))):
                mm = re.search(r'"([^"]+)"', lines[j])
                if mm:
                    rp = mm.group(1)
                    break
            k = i + 1
            while k < len(lines) and not lines[k].startswith("def "):
                k += 1
            if k >= len(lines):
                continue
            body = []
            for t in range(k, len(lines)):
                if t > k and (lines[t].startswith("@") or lines[t].startswith("def ")):
                    break
                body.append(lines[t])
            out.append(dict(method=m.group(2).upper(), path=rp, file=str(f), line=k + 1, src="\n".join(body)))
    return out


def func_body(text, name):
    m = re.search(rf'^def {re.escape(name)}\(', text, re.M)
    if not m:
        return ""
    lines = text.splitlines()
    start = text[:m.start()].count("\n")
    body = []
    for t in range(start, len(lines)):
        if t > start and (lines[t].startswith("def ") or lines[t].startswith("@")):
            break
        body.append(lines[t])
    return "\n".join(body)


R = routes()
print(f"# routes={len(R)}")
for st in STATUSES:
    ops = [(m.upper(), p) for p, ms in lock["paths"].items() for m, op in ms.items() if st in op.get("responses", {})]
    app_raise = guard = auto = unmatched = declared_only = 0
    for method, op_path in sorted(ops):
        norm = op_path.replace("/api/v1", "", 1)
        cands = [r for r in R if r["method"] == method and r["path"] and (norm == r["path"] or norm.endswith(r["path"]))]
        if not cands:
            unmatched += 1
            print(f"  UNMATCHED {method} {op_path}")
            continue
        r = cands[0]
        src = r["src"]
        ftext = Path(r["file"]).read_text()
        bodies = [src]
        for nm in set(re.findall(r'(?:service\.)?(\w+)\(', src)):
            if nm.startswith("_"):
                bodies.append(func_body(ftext, nm))
        svc = Path(r["file"]).parent / "service.py"
        if svc.exists():
            stext = svc.read_text()
            for nm in re.findall(r'service\.(\w+)\(', src):
                bodies.append(func_body(stext, nm))
        hit = any(f"status_code={st}" in b for b in bodies) or (
            st == "428" and "_if_match_version(" in "\n".join(bodies)
        )
        if hit:
            app_raise += 1
        elif st in ("401", "403") and any(
            s in src for s in ("_require_permission", "_guard(", "_member_context(", "p_actor(", "_actor(")
        ):
            guard += 1
        elif st == "422":
            auto += 1
        else:
            declared_only += 1
    print(f"{st}: declared={len(ops)} app_raise={app_raise} guard={guard} auto422={auto} declared_only={declared_only} unmatched={unmatched}")
```
