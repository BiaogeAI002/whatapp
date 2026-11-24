# Agentflow Plan v1：直接源码审阅（2026-11-09）

## 结论

**BLOCKED / 不建议投入真实计划执行。** 已报告的材料来源保留和重复 JSON 键修复在导出源码中存在，但外层仍有执行安全和实际可用性问题。不要再把修复这些问题后的一轮单测等同于正式闭环成功。

本报告是当前对话助手对导出代码的直接审阅，不是 Ubuntu managed 独立审核收据，不可复制为 audit.py 所需的 PASS。未修改候选、产品或历史证据。

## 版本与覆盖范围

导出目录：`agentflow-plan-v1-review-20261109T072037Z`。

导出清单声明候选 manifest SHA256：
`1bf44918b1646e650507470588cf03e0e709ba066bfc6ab0f231a9194b934ab0`。

此值来自导出清单/证据，未通过原始字节访问独立重算 Windows 文件或 Ubuntu 安装树哈希；SOURCE-COPY-VERIFICATION.json 的逐字相同也是导出方记录，不冒充本次重新验证。

完整阅读：
- candidate/planflow.py 全文（562 行，包括末尾空行）；
- candidate/semantic.py 全文（275 行）；
- candidate/planning.py 全文（110 行）；
- candidate/tests 下全部八份 Python 测试；
- audit-support/audit.py 和 test_audit_parser.py 全文；
- REVIEW-ENTRY.md、README.md、DAILY-USE.md；
- candidate-manifest.json、EXPORT-SHA256.json、EXCLUSIONS.json、SOURCE-COPY-VERIFICATION.json、control-input-contracts.json；
- 练习 PLAN、machine policy、单元例子的 slice-config、最近 AUDIT-COVERAGE。

planflow.py 首次工具输出持久化且截断，已顺序分页读完其持久化输出 564/564 行（100%），并与按源码行范围读取交叉核对。

未完整阅读本包所有 diff/历史日志/示例 JSON/历史证据；未读取本包未包含的冻结 slice/managed/stages/capture 实现。不能声称全包或冻结执行器独立审计完成。相关依赖接口仍需在 Ubuntu 核实。

验证方式：静态控制流检查；另在隔离 Python 中复现三个小表达式的行为（禁止词正则、RED 计数条件、空 attempts 索引）。没有导入/运行候选，没有运行 Ubuntu 测试、模型、OCR 或 systemd；没有声称 123/11 项测试由本次独立重跑。

## 发现 F1：P1 准备阶段运行项目测试，但没有仓库占用和后代进程收尾

位置：
- planflow.py:45–46 `command()` 使用普通 subprocess.run；
- planflow.py:136–145 `pytest_run()`；
- planflow.py:190–245 `prepare()`；
- semantic.py:226–240：规划 managed 会话返回后才执行 prepare。

实际路径：正常语义规划会话结束并释放占用，然后 prepare 直接执行解释器检查、pytest collect、pytest RED 和最终 collect。prepare 没有取得原工作树 common-dir 生命周期占用。这不是 slice 内的验证阶段。

影响：
1. 准备与另一个编码/验证 run 可并发访问同一工作树；末尾 snapshot 比较只能发现部分持续变化，不能阻止测试与开发同时发生。
2. pytest 会导入 conftest/项目模块，可产生后台子进程。subprocess.run 的 timeout 不是整个后代进程组/systemd cgroup 清理保证；没有准备阶段 cleanup receipt，无法可靠声明无残留。
3. 超时可能只终止直接进程，或因后代继承管道而影响捕获输出的及时结束。

execute_prechecks=true 的可信机器策略授权执行固定测试，不会自动补上互斥和收尾。因此这不是要求防御任意恶意同用户，而是正常测试基础设施也应具备的运行隔离。

建议：复用现有正常 managed/lifecycle 边界，将准备阶段会执行项目代码的检查放入明确受管 payload；只在该阶段持有占用，完成并核验收尾后再独立预审/交给 slice，避免嵌套同仓库占用。不修改冻结执行器来迁就外层。

需要反例：准备阶段与同 common-dir run 互斥；pytest 启动后台子进程；超时/失败/中断后收尾；清理不明时不得 READY_FOR_APPROVAL。

## 发现 F2：P1/P2 真实常见测试文件无法通过准备门禁（要求全部用例 RED）

位置：planflow.py:232–236；semantic.py:171–174（只接受 .py 文件测试目标，不支持节点选择）。

prepare collect 得到 count 后，要求 RED stdout 含 `<count> failed`。一个文件若含两个测试，旧行为保护测试通过、新功能断言失败，输出 `1 failed, 1 passed`，count=2，就被拒绝。

隔离复现：用相同正则检查 collect=2、exit=1、`1 failed, 1 passed`、含 AssertionError 的输出，failed_count_match=False。

影响：当前候选只在人为把每个目标文件所有测试都写成失败的练习场景下适用。真实项目通常同文件包含既有成功测试和新增失败断言；目前又没有 pytest 节点目标，所以不只是测试报告措辞问题。

建议：准备验证应明确确认至少一个与本次需求关联的行为断言 RED、允许其余用例 PASS、所有实际 testcase 有身份且无 error/skip；优先使用已有结构化协议/可靠统计，不能依赖“整个文件全失败”。不要反向删除通过测试、改变产品测试或把 expected_tests 改小来凑通过。

需要反例：合法 1 failed+1 passed、全 PASS（不应当作待开发）、导入/收集错误、skip、无关失败、数量不符。

## 发现 F3：P2 禁止操作的负向条款被错误判成请求执行禁止操作

位置：planflow.py:230；semantic.py:178–181。

semantic.validate 会把原文禁止限制追加进 task.instruction；prepare 随后对整段 instruction 用不识别否定语境的关键词正则：
`(disable.*hook|unlock|git\s+(commit|push|merge|reset|clean)|sudo\s)`。

隔离复现：
- `Implement double; do not unlock or change tests.` → 被拒绝；
- `Implement double; never git commit.` → 被拒绝。

因此，忠实保留“不要解锁/不要 git commit”等限制的规划结果，会比省略这些限制更容易被门禁拒绝。这不代表可以删除原文负向限制，也不建议用另一组复杂正则当作命令安全边界。

建议：把不可变禁止策略与待编码任务说明分开；执行权限依赖固定 argv/结构化范围/独立审核，而不是对自然语言进行子串拦截。对于真正要求执行禁止操作的计划保留 BLOCKED，明确正/负语义审查职责，不能简单删掉安全检查换取通过。

需要反例：忠实禁止条款通过；真实请求禁用 Hook/解锁/提交仍不能获执行授权；原文限制在 prompt 中保留。

## 发现 F4：P2 无 attempt 的 Task 可使失败摘要崩溃

位置：planflow.py:460–461；execute:521–532；main:558–559。

`task.get('attempts',[{}])[-1]` 在 `attempts=[]` 时直接 IndexError。默认值只处理键不存在，不处理空列表。外层捕获列表也没有 IndexError。

隔离复现：`{'id':'task-1','attempts':[]}.get('attempts',[{}])[-1]` → IndexError。

影响：若 slice 返回了已登记但未开始/准备失败 Task（或错误证据含空 attempts），record 已写入第一份 progress 后崩溃，DELIVERY-REVIEW.md 可能未生成。即使冻结 runner 目前没有返回这种形状，结果消费者也应把缺失/非法 attempt 当成“证据不足”，不能自身崩溃。正式 runner 是否会产生该形状，需要 Ubuntu 核查，不把候选情形冒充已观察到的真实失败。

建议：显式验证 Task/attempt 形状；空/缺/非法 attempt 产生可解释失败摘要，无技术 PASS。不要只在最外层吞掉所有异常并写成功。

需要反例：空 attempts、缺 attempts、非字典 attempt、首次 Task 准备失败、部分后续 Task 未启动；摘要始终生成，明确未启动。

## 发现 F5：P2 编码提示只传路径，未落实显式读取正文

位置：planflow.py:163（generated_configuration）。

编码 argv 的最后一项是 `{prompt_file}` 本身。外层没有把正文读入 argv/stdin，也没有在外层调用处明确让新编码会话先读该文件。Codex CLI 的位置参数是文本提示，不是通用“读取此文件”选项。

风险：模型可能自行打开该路径，但不构成确定的提示传递保证。这是本项目之前已经要求修正的问题，生成器现在重新采用了路径字面量。被冻结 slice 可能提供其他包装机制，本包不含该实现，需在 Ubuntu 核实实际展开 argv；若已有机制保证读取，则不应重复修改。

建议：针对 generated encode 命令测试真实传递语义；至少有明确读取正文的启动指令或受控读取方式，不以“路径存在/模型大概会看”证明已加载批准材料。不要改冻结 core，只在外层生成配置的现有能力内解决。

## 已观察到的修复（不能冒充正式 PASS）

1. preparation-record.json 在规范位置保存原 mode、prepared_plan、snapshot、collections、configuration 和材料集合；validate_package:272–301 比较来源记录及语义 provenance。
2. strict_json 使用 object_pairs_hook 递归拒绝重复键，实际外部 audit.py 同样处理。
3. tests/test_source_json.py 包含同步更新计划/映射、去 semantic_binding、合法新 prepare、递归重复键反例。
4. 同用户能全部改写本地历史不在强防篡改保证内，代码/文档明确这一边界是合理的。不要继续扩大成签名平台。

## 不是本批应继续扩大处理的问题

- 新建文件、文档写集、TypeScript/混合验证仍未支持，是已承认的产品能力边界，不在本次安全修复里顺手扩建。
- 逐行 coverage 结构检查不能证明自然语言语义完整；仍需独立包预审。
- UNKNOWN 人工接纳/main 集成应保留，不能用 checkbox 猜。
- 计划中任务已实现不等于已交付，不自动重复开发。
- BINDING_UNSUPPORTED 仍需显式保留。

## 建议推进顺序

1. 不再原样启动 15 分钟全量审核。
2. 一次修复并覆盖 F1–F4，核实 F5 实际 argv，范围仅外层和对应夹具；不改产品/冻结内核。
3. 本地先用无模型、假外部会话的完整正常调用链演练 prepare→approve→preflight→execute→record，包括成功和失败分支；与单个函数单测分开标记。
4. 再对稳定新版本做针对性独立审核；本文不是可机器接受的审核凭证，不覆盖旧 NO_VALID_VERDICT。
5. 通过后仅一次真实两Task练习整链：真实计划规划、精确批准、包预审、冻结slice、OCR、自动progress与摘要。
6. 才报告“现有Python文件/pytest范围内计划驱动闭环通过”，不能宣称 AUD-04A 可执行或全项目全自动。

不建议用户继续人工转发零散缺陷；本报告应作为一次统一修复/核实清单，由Ubuntu接手者读源码后批量处理。若发现本文静态判断与真实依赖协议不符，先用可定位证据复核，不照抄为事实、不为通过而削弱门禁。
