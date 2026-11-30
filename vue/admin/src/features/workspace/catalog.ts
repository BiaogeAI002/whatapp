export interface PageDefinition {
  id: string
  path: string
  title: string
  group: string
  feature: string
  description: string
  columns: string[]
  fields: string[]
  actions: string[]
  kind: 'resource' | 'conversation' | 'conversations' | 'quick-replies' | 'keyword-rules' | 'keyword-hits' | 'campaign' | 'message-templates' | 'settings' | 'public' | 'demo-shop' | 'tenants' | 'domains' | 'menus' | 'resource-grants' | 'support-access' | 'support-session' | 'auth' | 'organizations' | 'members' | 'roles' | 'contact-import' | 'contacts' | 'consents' | 'products' | 'provider-configs' | 'connections' | 'api-keys' | 'api-requests' | 'developer' | 'template-market' | 'publications' | 'analytics' | 'visitors' | 'plans' | 'subscription' | 'billing' | 'egress' | 'files' | 'announcements' | 'dictionaries' | 'audit-logs' | 'platform-audit-logs' | 'runtime-logs' | 'notification-logs' | 'jobs' | 'platform-jobs' | 'privacy' | 'translations'
  conditional?: boolean
  reason?: string
  platform?: boolean
}

function page(id: string, title: string, group: string, feature: string, description: string, fields: string[], actions: string[] = ['新增', '编辑', '归档'], kind: PageDefinition['kind'] = 'resource', extra: Partial<PageDefinition> = {}): PageDefinition {
  return { id, path: `/${id}`, title, group, feature, description, columns: ['名称', ...fields.slice(0, 3), '状态', '更新时间'], fields, actions, kind, ...extra }
}

export const pages: PageDefinition[] = [
  page('security', '账号与安全', '工作空间', 'F01', '密码重置、MFA绑定、会话与登录安全。', ['登录名', '邮箱', '认证方式'], ['修改密码', '绑定 MFA', '查看会话'], 'auth'),
  page('sessions', '登录会话', '工作空间', 'F01', '查看会话期限、最后活跃并撤销指定会话。', ['设备', '到期时间', '最后活跃'], ['撤销会话']),
  page('tenants', '租户管理', '组织与权限', 'F02', '企业租户、状态、期限及管理员邀请。', ['租户代码', '时区', '到期时间'], ['新增', '编辑', '停用'], 'tenants', { platform: true }),
  page('members', '成员与邀请', '组织与权限', 'F02', '成员列表、邀请、角色与所属组织。', ['邮箱', '组织', '角色'], ['邀请成员', '编辑', '停用'], 'members'),
  page('organizations', '组织与代理', '组织与权限', 'F02', '部门与内部代理层级；跨企业代理使用独立租户。', ['上级组织', '类型', '负责人'], ['新增', '编辑', '停用'], 'organizations'),
  page('domains', '域名验证', '组织与权限', 'F02', '域名、DNS挑战和验证状态；验证成功后才可发布。', ['域名', 'DNS记录', '验证时间'], ['新增', '验证', '停用'], 'domains'),
  page('roles', '角色与权限', '组织与权限', 'F03', '角色、动作权限及菜单展示；权限以服务端为准。', ['权限集合', '成员数', '说明'], ['新增', '编辑', '停用'], 'roles'),
  page('menus', '菜单与资源授权', '组织与权限', 'F03', '菜单树和成员/组织的资源范围。', ['路由', '权限代码', '资源范围'], ['详情'], 'menus'),
  page('support-access', '支持访问审批', '组织与权限', 'F03', '申请、审批和限时只读支持授权。', ['申请人', '资源范围', '到期时间'], ['申请', '批准', '撤销'], 'support-access'),
  page('resource-grants', '资源授权', '组织与权限', 'F03', '创建与撤销租户内资源授权。', ['主体', '资源', '动作'], ['新增', '撤销'], 'resource-grants'),
  page('support-session', 'S 支持会话', '组织与权限', 'F03', '独立只读支持会话和授权范围内资源。', ['租户', '动作范围', '到期时间'], ['退出会话'], 'support-session'),
  page('products', '功能目录', '工作空间', 'F04', '查看各业务能力的后端接入与可用状态。', ['能力', '可用性', '原因'], ['详情'], 'products'),
  page('connections', '企业连接', '连接与消息', 'F05', 'Evolution 企业账号扫码接入、连接状态、健康和撤销。', ['提供商', '所属组织', '能力'], ['新增', '扫码接入', '健康检查', '撤销'], 'connections'),
  page('provider-configs', '渠道配置', '连接与消息', 'F05', 'Evolution provider 配置与部署级密钥状态。', ['提供商', '秘密已配置', '能力'], ['新增', '删除'], 'provider-configs'),
  page('conversations', '消息工作台', '连接与消息', 'F06', '连接选择、搜索、未读、关注、归档与消息状态。', ['连接', '联系人', '未读'], [], 'conversations'),
  page('customer-service', '网站客服', '客户运营', 'F07', '访客咨询、接手、转交、关闭与本人已读。', ['负责人', '访客状态', '未读'], [], 'conversation'),
  page('quick-replies', '话术库', '客户运营', 'F07', '分类管理与插入草稿；选择话术不自动发送。', ['分类', '范围', '正文'], ['新建话术', '编辑', '停用'], 'quick-replies'),
  page('translations', '翻译任务', '客户运营', 'F07', '原文与译文对照，人工确认后才允许发送。', ['目标语言', '原文', '译文'], ['创建翻译', '详情'], 'translations'),
  page('api-keys', 'API 密钥', '开发者', 'F08', '创建最小权限、限定连接范围且可轮换的租户 API 密钥。', ['Scope', '资源范围', '到期时间'], ['创建密钥', '轮换', '吊销'], 'api-keys'),
  page('api-requests', '调用记录', '开发者', 'F08', '请求关联、路由、状态、时间和授权范围。', ['请求 ID', '路由', 'HTTP状态'], [], 'api-requests'),
  page('developer', '文档与只读测试', '开发者', 'F08', '下载评审契约和示例，并对已连接渠道运行固定只读测试。', ['场景', '连接', '任务状态'], ['下载契约', '运行只读测试'], 'developer'),
  page('keyword-rules', '关键词规则', '客户运营', 'F09', '精确/包含匹配、规则版本、启停与归档。', ['短语', '匹配方式', '版本'], ['新建规则', '编辑', '停用'], 'keyword-rules'),
  page('keyword-hits', '命中与扫描', '客户运营', 'F09', '本人新增基准、命中筛选、有限范围补扫和查询刷新。', ['规则', '对话', '命中时间'], ['立即扫描', '从现在起看新增', '详情'], 'keyword-hits'),
  page('contacts', '联系人', '客户运营', 'F10', '联系人、标签与合法来源；格式有效不代表账号注册。', ['号码（脱敏）', '标签', '来源'], ['新建联系人', '编辑'], 'contacts'),
  page('contact-imports', '联系人导入', '客户运营', 'F10', '手工行与扫描通过的 CSV/XLS/XLSX 共用校验、冲突选择和确认流程；错误导出仍属后续切片。', ['输入方式', '有效行', '错误行'], [], 'contact-import'),
  page('consents', '同意与退订', '客户运营', 'F10', '同意证据、目的、政策版本、退订及屏蔽。', ['目的', '证明引用', '政策版本'], ['登记证据', '退订'], 'consents'),
  page('campaigns', '营销活动', '营销与内容', 'F11', '模板、受众、逐人变量与不发送的异步预检；排期、发送和报告未实现。', ['模板', '受众', '预检结果'], [], 'campaign'),
  page('message-templates', '消息模板', '营销与内容', 'F11', '只读查看供应商模板、审批状态、语言、版本和变量；本地内容预设不在本切片。', ['连接', '语言', '审批状态', '变量'], ['同步审批状态'], 'message-templates'),
  page('template-market', '模板市场', '页面与发布', 'F12', '目录、版本、设备、语言、安装与无副作用预览。', ['设备', '语言', '版本'], [], 'template-market'),
  page('template-review', '模板审核', '页面与发布', 'F12', '上传、安全校验、许可和非自审审批流程。', ['作者', '包版本', '校验结果'], ['上传', '批准', '退回'], 'resource', { platform: true }),
  page('page-configs', '我的页面配置', '页面与发布', 'F13', '品牌、内容、地区与已保存版本预览。', ['模板', '语言', '服务地区'], ['新增', '编辑', '预览']),
  page('publications', '发布与版本', '页面与发布', 'F13', '当前发布位置、历史快照、停用、回滚与公开分享。', ['域名', '路径', '版本'], [], 'publications'),
  page('public-preview', '公开站点预览', '页面与发布', 'F14', '帮助、服务、画廊、隐私选择与本站咨询。', [], [], 'public'),
  page('analytics', '分析概览', '数据分析', 'F15', '日期、模板、设备、来源及定义明确的指标；数据均为演示。', ['指标', '日期范围', '数值'], [], 'analytics'),
  page('visit-records', '访问明细', '数据分析', 'F15', '同意后访问记录、脱敏网段、来源 origin 与有范围清理。', ['网段', '来源', '设备'], [], 'analytics'),
  page('pivot', '数据透视', '数据分析', 'F15', '有界行/列维度与指标配置。', ['行维度', '列维度', '指标'], [], 'analytics'),
  page('visitors', '实时访客', '数据分析', 'F16', '访客在线与管理订阅状态分开，邀请和终止仅限本站会话。', ['在线状态', '设备', '最后心跳'], [], 'visitors'),
  page('plans', '套餐与权益', '商业管理', 'F17', '不可变套餐版本、功能额度和菜单权益上限。', ['版本', '额度', '权益'], [], 'plans', { platform: true }),
  page('subscription', '订阅与用量', '商业管理', 'F17', '当前订阅、额度预留与不可变使用流水。', ['套餐', '使用量', '额度'], [], 'subscription'),
  page('billing', '费用与账单', '商业管理', 'F17', '币种分开、费用报表；真实支付未接入。', ['币种', '金额', '账期'], [], 'billing'),
  page('egress', '受控网络出口', '系统与运行', 'F18', '仅批准端点和固定健康目标，不接受任意代理地址。', ['批准端点', '类型', '健康'], ['查看配置'], 'egress', { conditional: true, reason: '网络出口供应商及策略待确认（DEC07）' }),
  page('settings', '品牌与系统设置', '系统与运行', 'F19', '租户文本品牌候选、验证、激活和历史回滚；其他系统配置尚未开放。', [], [], 'settings'),
  page('files', '文件资源', '系统与运行', 'F20', '上传、扫描、派生资源、引用与同身份私有下载。', ['用途', '大小', '扫描状态'], [], 'files'),
  page('announcements', '公告', '系统与运行', 'F20', '组织范围、有效期、草稿与发布。', ['范围', '正文', '有效期'], [], 'announcements'),
  page('dictionaries', '字典', '系统与运行', 'F20', '固定类别、代码、标签和启停。', ['类别', '代码', '标签'], [], 'dictionaries'),
  page('audit-logs', '审计日志', '日志与任务', 'F21', '追加式审计只读筛选、主体、动作、结果和请求关联。', ['主体', '动作', '请求 ID'], [], 'audit-logs'),
  page('platform-audit-logs', '平台认证失败审计', '日志与任务', 'F21', 'P 会话只读查询租户/P 登录、MFA 和限流失败；不保存原始身份或秘密。', ['事件类型', '阶段', '原因'], [], 'platform-audit-logs', { platform: true }),
  page('platform-jobs', '平台任务', '日志与任务', 'F21', 'P 会话查询全局平台作业；域名验证支持受控取消和安全重试，不显示发起人、租约或秘密，不提供通用创建或删除。', ['任务类型', '状态', '错误码'], [], 'platform-jobs', { platform: true }),
  page('runtime-logs', '运行日志', '日志与任务', 'F21', '平台 P 会话只读安全摘要；无原始秘密或异常正文。', ['等级', '事件', '请求 ID'], [], 'runtime-logs', { platform: true }),
  page('notification-logs', '通知记录', '日志与任务', 'F21', '邮件受理、明确失败与结果未知分开呈现；unknown 禁止通用重发。', ['渠道', '投递结果', '请求 ID'], [], 'notification-logs'),
  page('jobs', '任务调度', '日志与任务', 'F21', '任务进度、结果、重试、取消；演示不创建真实作业。', ['类型', '进度', '结果'], [], 'jobs'),
  page('privacy', '隐私与恢复', '日志与任务', 'F21', '隐私导出/擦除审批与备份恢复手册；不提供网页执行 shell。', ['主体', '申请目的', '审批人'], [], 'privacy'),
  page('demo-shop', '沙箱商店', '商业管理', 'F22', '虚构商品、订单金额快照、倒计时和模拟付款；不会收费或发货。', [], [], 'demo-shop', { reason: 'DEC06 未批准（pending）；当前沙箱仅前端 demo，不得据此推断业务范围已批；真实支付与履约另立规格' }),
]

export const groups = [...new Set(pages.map(item => item.group))]
