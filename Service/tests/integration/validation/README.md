# Service/tests/integration/validation/

## 目录作用

契约负向覆盖里的「请求形状」一族：**合法会话 + 合法权限 + 非法请求体/非法查询参数 → `422` 且 `code == VALIDATION_FAILED`**。

与既有目录的分工：`contracts/` 守 OpenAPI 锁工件与生成物，各业务目录守自己的状态机与 CAS；本目录只补 422 这一维，用来消化 `openapi.lock.json` 里声明了 422、但静态扫描器在既有文件里认不出调用点的那些 op。

硬约束：

- 只在本目录新增文件，不改既有测试文件、不碰 `Service/app`（产品代码 diff 必须为 0 行）。
- 用例表由扫描器（`Service/scripts/check_negative_coverage_428.py`）的缺口输出加 `openapi.lock.json` 的必填字段生成，**不手抄**；写不出真实路径的 op 逐项点名记不可达，不许硬造状态去凑。
- 跑库流程与 `tests/integration/README.md` 一致：专库、唯一后缀、跑完自 DROP，报 `db_remaining=0`。

## 踩过的坑（两个都会静默出错，务必先读）

### ① 新目录拿不到别的目录的 conftest：要显式重新注册

pytest 的 conftest 按**目录树**作用域加载。`validation/` 是 `tests/integration/` 下的新目录，它看不到 `quick_replies/conftest.py` 里的 `quick_reply_setup`；而复制一份租户/成员/角色种子出去，两边必然漂移。

本目录的做法是一个 23 行的 `conftest.py`：按**文件路径**加载目标模块，再把其中的 fixture 对象重新注册进本目录的命名空间。

```python
_path = pathlib.Path(__file__).resolve().parent.parent / "quick_replies" / "conftest.py"
_spec = importlib.util.spec_from_file_location("_quick_replies_conftest", _path)
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)

for _name, _value in vars(_module).items():
    if _is_fixture(_value):
        globals()[_name] = _value
```

要点：

- 只搬 **fixture 对象**，不搬普通函数或常量；被搬 fixture 的依赖（`client`/`db_engine`/`make_tenant`…）来自上层 conftest，作用域本来覆盖本目录，不需要一起搬。
- 换成别的模块复用时只改 `_path` 一行；不要为了图省事把目标模块整个 `globals().update()`，那会把该模块的普通名字也带进来，后面人看不出哪些是真夹具。

### ② pytest 8 与 pytest 9 的 fixture 标记名不同

判断一个函数是不是 fixture，两个版本用的是**不同属性**：

| pytest | 属性名 |
| --- | --- |
| 8.x | `_pytestfixturefunction` |
| 9.x | `_fixture_function_marker` |

本机 `Service/.venv` 是 **pytest 9.1.1**（`_fixture_function_marker`），但只在 pytest 8 上写过这类代码的人会只判前者。

后果不是普通断言失败，而是**一个夹具都注册不上**，测试文件直接报 fixture not found（首次实现时一次跑出 3 errors），很容易被误读成「用例写错了」。所以两个属性都要认：

```python
if (
    getattr(_value, "_pytestfixturefunction", None) is not None
    or getattr(_value, "_fixture_function_marker", None) is not None
):
    globals()[_name] = _value
```

不要靠 `hasattr(value, "__wrapped__")` 之类的近似判断——普通装饰器函数也有，会把非夹具塞进命名空间。

### ③ 权限守卫写成路由依赖时，403 先于 422

「非法形状 → 422」只在**权限已经合法**时成立。有些路由把权限挂在 `dependencies=[...]` 上，
这类守卫由 FastAPI 在参数校验之前解析，于是同一个非法形状会先返回 403：

```
GET /api/v1/connections?limit=101
  用只有 quick_replies 权限的会话 → 403 FORBIDDEN（不是 422）
  换成持有 connections.read 的会话   → 422 VALIDATION_FAILED
```

所以每批用例的夹具要换成**该模块自己的 actor**（`announcements/conftest.py` 的 `writer`/`reader`、
`quick_replies/conftest.py` 的 `writer_a` 等），不能拿别的模块的会话凑。
新增模块时按需再建一个 `validation/<module>/conftest.py`，复用方式与 ① 相同。

### ④ 428 / 403 会抢在 422 前面：判据看 RED 的落点，不看「拿到了 422」

422 由**请求校验阶段**（FastAPI 解依赖与参数时）产生，handler 里的 403（CSRF/权限）、
428（缺 If-Match）、409 都排在它之后——前提是该路由的权限门写在 **handler 内**；
写成路由 `dependencies=` 的（见 ③）仍在参数校验之前。

```
DELETE /api/v1/quick-replies/not-a-uuid   不带 If-Match、不带 CSRF → 422
同一请求把 id 换成合法 UUID                                     → 428 PRECONDITION_REQUIRED
```

所以「拿到 422」只是必要条件。**要证明它走的是校验阶段，做一次放宽校验的 RED**：把
`limit` 的 `le` 调大（该格变 `PageMeta` 越界 500）、`id: UUID` 改成 `str`（PATCH 变
**428** 缺 If-Match、DELETE 变 **403** 缺 CSRF、其余变 `badly formed hexadecimal UUID`
的 500）、必填字段加默认值（缺失字段落进 service，变 **400**）。落点与「下一道门」对得上
才算测到 422；对不上说明测的是另一道门。

用例里因此**不要**为凑 422 去补 If-Match/CSRF——那会把「测 422」变成「测 428/403」。
要补的是另外三样：合法会话、该模块自己的权限 actor、合法 UUID 与 body 形状，让唯一缺失项
就是被校验的那一项。

### ⑤ 有一部分格子，422 是唯一防线——要单独标出来

放宽校验做 RED 时，多数格会落到下一道门（428/403/400/404/500）。但有一类会**直接成功**，
说明这个请求除了校验之外没有任何门挡着，422 就是它唯一的防线：

```
PUT  /settings/branding/{key}       body 的 value 加默认值  → 201（真的写进了一个空配置）
POST /contact-imports/manual        body 的 rows 加默认值   → 202（真的建了一个空导入）
```

2026-11-28 的 422 第二批 16 格里出现过 2 条这种。它们的价值高于另外 14 条：另外 14 条
证明「校验在链上排在前面」，这 2 条证明「校验是这条链上唯一的限制」。写回执时把这类单独
点名并给出落点状态码，不要混在「其余翻走」里一句话带过。

**响应里返回的 URL 也要还原成调用点字面量。** 有的端点把下一个要打的地址放在响应里
（例如 `job["result_resource"]["url"]`），直接把那个变量拼进请求，扫描器不认，covered 会
少算一格（2026-11-28 campaigns 的 validations 格实测：改字面量前 +9、改后 +10）。做法是取出
最后一段、在调用点写成 `f"/api/v1/campaigns/{cid}/validations/{vid}"`。这一条与「循环拼
URL 不认」「`+ str()` 会错绑」同族：**调用点必须能看出路径与方法**。

## 生成器

`scripts/gen_validation_422_cases.py`：读扫描器 `--json` 的 `missing` + `openapi.lock.json` 的
必填/约束，为每个缺口 op 推出最小非法形状。**只读**——只写显式 `--out`/`--md`（无默认值，
且拒绝仓库内路径），不建库、不联网，默认打 stdout。

## 附注：扫描器版本与取数口径（写用例前必读）

扫描器是 `Service/scripts/check_negative_coverage_428.py`，一次扫六个目标码（401/403/404/409/422/428）。它的版本更替直接决定「本目录用例全绿但 covered 没涨」是不是问题，所以按版本记：

| 版本 | 与本目录相关的改动 |
| --- | --- |
| v4 | 基线。两处盲区：`JoinedStr` 分支不剥 `?`、`attr_urls` 只认同函数内绑定变量 |
| v5 | 补齐上两处：`JoinedStr` 也 `split("?")[0]`；helper 形参断言按调用点实参回绑 URL。样板这三条用例因此从 0 可见变成可见 |
| v6 | `mark` 匹配加入请求方法；`--json` 对六个状态码都输出 missing 与 nodeid 归属 |

**覆盖率按 operation 计，不按用例条数计。** 一格是 `(method, path, status)`，所以三条用例落在两个 operation 上时，covered 只能涨 2：

```
GET  /api/v1/quick-replies   limit=0 / limit=101           → 1 格
POST /api/v1/quick-replies   缺 body / 带未知字段            → 1 格
三条用例 → 422 54 → 56
```

要再涨一格必须**多写一个 op**（同路径不同方法，或换路径），改扫描器涨不出来。这也意味着 v6 之前 `mark` 不带方法时，一条 GET 断言会给同路径的 POST 记覆盖——**v6 前的「同路径多方法」覆盖数只能当上界**；v6 之后 `428`/`409`/`422` 的数字要按新口径重读，别拿旧数对比。

**取数接口的现状**（截至 v5）：`--json` 的 payload **追加在人类可读输出之后**，程序要从 `\n{\n` 处切掉前缀才能 `json.loads`；且 payload 硬编码只收 `status == "428"`，人类可读输出里的 `MISSING` 明细也只对 428 展开。v6 的第 2 条改动正是为此——本目录的批量生成器需要「每个状态码的 missing + nodeid」，在那之前生成器无法工作，只有单个 op 手写这条路。

所以判断本目录用例是否有效，**看真 RED**（摘掉校验后必须出现 `assert 201 == 422` 这类状态码实错），不要看静态扫描器的 covered 有没有涨。
