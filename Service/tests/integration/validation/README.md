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

## 附注：从扫描器取数时的三个现状（v4 代码，撰写时）

1. **输出不是纯 JSON**：`--json` 是把 payload **追加在人类可读输出之后**，程序取数要先从 `\n{\n` 处切掉前面前缀，否则 `json.loads` 直接抛错。人读和机读混在同一份 stdout 里不是稳定接口，修扫描器时建议拆开。
2. **`--json` 只覆盖 428 的归属**：payload 的键是 `METHOD /path`、值是 nodeid 集合，且只收 `status == "428"` 的标记；其它状态码没有等价输出。
3. **人类可读输出只列 428 的缺口**：`status declared covered uncovered` 那张表对六个目标码都打，但 `MISSING` 明细只对 428 展开。所以要按 422 的缺口生成用例，得先让扫描器对每个状态码都输出 missing 列表（本目录生成器的前置条件，尚未具备）。

两处已知盲区（v5 在修，不是本目录用例的问题）：

- `expr_segments` 的 `JoinedStr` 分支不剥 `?`，`f"/api/v1/x?limit={n}"` 拆段后与锁工件路径长度不等，直接匹配失败；
- `attr_urls` 只认同一函数内绑定的变量，断言写在 helper 里、`response` 走形参时拿不到 URL。

所以「本目录用例全绿但扫描器的 covered 没涨」在 v5 合并前是**可预期**的，不构成用例无效的证据；判断有效性看真 RED（摘掉校验后必须出现 `assert 201 == 422` 这类状态码实错）。
