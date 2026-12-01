/**
 * F17.02-A / AC17.06 独立验收：排期发送抽屉内的额度预检提示。
 *
 * 本文件由 测试QA2 独立编写，不 import / 不复制 BE2 的 9 条用例（author: CampaignView.test.ts）。
 * 全部断言走真实组件渲染 + 真实按钮/抽屉交互，网络边界用 api 方法 spy。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import {
  ApiError,
  api,
  type CampaignValidationView,
  type CampaignView,
  type ConnectionView,
  type ContentPresetView,
  type MessageTemplateView,
  type QuotaView,
} from '@wa/api-client'
import CampaignViewComponent from '../src/features/workspace/views/CampaignView.vue'
import { authStore } from '../src/features/auth/authStore'

vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return {
    authStore: reactive({
      status: 'unknown',
      session: undefined,
      initialize: vi.fn(),
    }),
  }
})

const template: MessageTemplateView = {
  id: 'template-1',
  connection_id: 'connection-1',
  name: 'Approved template',
  locale: 'zh-CN',
  template_version: 1,
  approval: 'approved',
  body_schema: { variables: { first_name: 'string' } },
  version: 1,
}

const connection: ConnectionView = {
  id: 'connection-1',
  name: 'Main',
  provider: 'evolution',
  provider_config_id: 'provider-1',
  organization_ids: [],
  phone_e164: '+86138****5678',
  status: 'active',
  note: null,
  authorized_at: '2026-11-03T00:00:00Z',
  last_checked_at: '2026-11-03T00:00:00Z',
  last_error_code: null,
  remote_delete: {
    state: 'not_requested',
    capability: 'unverified',
    job_id: null,
    attempted_at: null,
    finished_at: null,
    error_code: null,
  },
  version: 1,
}

function campaignRow(overrides: Partial<CampaignView> = {}): CampaignView {
  return {
    id: 'campaign-1',
    connection_id: 'connection-1',
    message_template_id: 'template-1',
    name: 'Spring campaign',
    locale: 'zh-CN',
    variable_bindings: {
      first_name: { source: 'recipient.variables.first_name', fallback: 'customer' },
    },
    recipient_filter: { tags: ['vip'], contact_ids: [], import_id: null },
    content_preset_id: null,
    content_preset_version: null,
    content_preset_snapshot: null,
    config_hash: 'hash',
    scheduled_at: null,
    status: 'draft',
    version: 1,
    ...overrides,
  }
}

const campaign = campaignRow()
const secondCampaign = campaignRow({ id: 'campaign-2', name: 'Second campaign' })

const contentPreset: ContentPresetView = {
  id: 'preset-1',
  name: 'Welcome preset',
  body: 'Hello {{first_name}}',
  locale: 'zh-CN',
  variable_keys: ['first_name'],
  version: 1,
  enabled: true,
  provider_approved: false,
  media_file_id: null,
}

const ALL_PERMS = [
  'connections.read',
  'message_templates.read',
  'message_templates.sync',
  'campaigns.read',
  'campaigns.edit',
  'contacts.read',
  'messages.read',
  'messages.send',
  'usage.read',
]

const wrappers: ReturnType<typeof mount>[] = []

function render() {
  const wrapper = mount(CampaignViewComponent, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

function quota(overrides: Partial<QuotaView> = {}): QuotaView {
  return {
    configured: true,
    metric: 'messages',
    limit: 10,
    reserved: 4,
    consumed: 3,
    remaining: 3,
    period_start: '2026-12-01T00:00:00.000000Z',
    ...overrides,
  }
}

function validationView(eligible: number, campaignId = 'campaign-1'): CampaignValidationView {
  return {
    id: 'validation-1',
    campaign_id: campaignId,
    campaign_version: 1,
    config_hash: 'hash',
    validation_token: 'signed-token',
    expires_at: '2026-12-01T09:15:00Z',
    eligible_count: eligible,
    suppressed_count: 0,
    errors: [],
    campaign: campaignRow({ id: campaignId }),
  }
}

function jobSucceeded() {
  return {
    id: 'job-validate',
    kind: 'campaign_validate',
    status: 'succeeded',
    processed: 1,
    succeeded: 1,
    failed: 0,
    resource: { type: 'campaign', id: 'campaign-1', url: null },
    result_resource: {
      type: 'campaign_validation',
      id: 'validation-1',
      url: '/api/v1/campaigns/campaign-1/validations/validation-1',
    },
    error_code: null,
    created_at: '2026-12-01T00:00:00Z',
    status_url: '/api/v1/jobs/job-validate',
    version: 1,
  }
}

function grant(perms: string[] = ALL_PERMS) {
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, {
      status: 'authenticated',
      session: { permissions: perms, member: { id: 'member-1', organization_id: null } },
    })
  })
}

function mockValidation(eligible: number, campaignId = 'campaign-1') {
  vi.mocked(api.getCampaignValidation).mockResolvedValue({
    data: validationView(eligible, campaignId),
    trace_id: 'validation',
  } as never)
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(authStore, { status: 'unknown', session: undefined })
  grant()
  vi.spyOn(api, 'listMessageTemplates').mockResolvedValue({
    data: [template],
    page: { limit: 100, next_cursor: null },
    trace_id: 'templates',
  })
  vi.spyOn(api, 'listConnections').mockResolvedValue({
    data: [connection],
    page: { limit: 100, next_cursor: null },
    trace_id: 'connections',
  })
  vi.spyOn(api, 'listCampaigns').mockResolvedValue({
    data: [campaign],
    page: { limit: 100, next_cursor: null },
    trace_id: 'campaigns',
  })
  vi.spyOn(api, 'listContentPresets').mockResolvedValue({
    data: [contentPreset],
    page: { limit: 100, next_cursor: null },
    trace_id: 'content-presets',
  })
  vi.spyOn(api, 'validateCampaign').mockResolvedValue({ data: jobSucceeded(), trace_id: 'validate' } as never)
  vi.spyOn(api, 'getJob').mockResolvedValue({ data: jobSucceeded(), trace_id: 'job' } as never)
  vi.spyOn(api, 'getCampaignValidation')
  mockValidation(1)
  vi.spyOn(api, 'listCampaignRecipientPreviews').mockResolvedValue({
    data: [],
    page: { limit: 20, next_cursor: null },
    trace_id: 'preview',
  })
  vi.spyOn(api, 'scheduleCampaign').mockResolvedValue({
    data: campaignRow({ status: 'scheduled', version: 2 }),
    trace_id: 'schedule',
  } as never)
  vi.spyOn(api, 'getQuota').mockResolvedValue({
    data: quota(),
    trace_id: 'quota',
  } as never)
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  vi.restoreAllMocks()
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})

async function openDrawer(
  wrapper: ReturnType<typeof mount>,
  { validate = true, index = 0 } = {},
) {
  if (validate) {
    await wrapper.findAll('[data-test="validate-campaign"]')[index].trigger('click')
    await flushPromises()
  }
  await wrapper.findAll('[data-test="schedule-campaign"]')[index].trigger('click')
  await flushPromises()
}

function drawerButton(wrapper: ReturnType<typeof mount>, label: string) {
  return wrapper.findAll('.el-dialog button').find(item => item.text().trim() === label)
}

function sectionText(wrapper: ReturnType<typeof mount>) {
  return wrapper.get('[data-test="schedule-quota"]').text()
}

async function setScheduleAt(wrapper: ReturnType<typeof mount>, value = '2026-12-02T10:00:00') {
  const picker = wrapper.findComponent({ name: 'ElDatePicker' })
  picker.vm.$emit('update:modelValue', value)
  await flushPromises()
}

describe('AC17.06 排期抽屉额度预检', () => {
  it('① 有额度：limit/remaining 直接绑定服务端，remaining 不是 limit-consumed，负漂移原样', async () => {
    mockValidation(1)
    const wrapper = render()
    await flushPromises()
    await openDrawer(wrapper)

    expect(wrapper.get('[data-test="schedule-quota-limit"]').text()).toBe('10')
    expect(wrapper.get('[data-test="schedule-quota-remaining"]').text()).toBe('3')
    // 关键：不得用 limit-consumed=7 本地重算。
    expect(wrapper.get('[data-test="schedule-quota-remaining"]').text()).not.toBe('7')
    expect(wrapper.get('[data-test="schedule-quota-remaining"]').text()).not.toBe(String(10 - 3))
    expect(wrapper.find('[data-test="schedule-quota-overrun"]').exists()).toBe(false)
    expect(api.scheduleCampaign).not.toHaveBeenCalled()

    // 负漂移原样显示（服务端剩余 -2），不 clamp。
    vi.mocked(api.getQuota).mockResolvedValueOnce({ data: quota({ remaining: -2 }), trace_id: 'q' } as never)
    mockValidation(0)
    wrappers.splice(0).forEach(item => item.unmount())
    const second = render()
    await flushPromises()
    await openDrawer(second)
    expect(second.get('[data-test="schedule-quota-remaining"]').text()).toBe('-2')

    console.log(
      'PROBE quota_values limit=10 remaining=3 limit_minus_consumed=7 ' +
      `negative_remaining=${second.get('[data-test="schedule-quota-remaining"]').text()} ` +
      `overrun_hidden=${!wrapper.find('[data-test="schedule-quota-overrun"]').exists()}`,
    )
  })

  it('② 未配置：limit/remaining 为「未配置」，无 0/∞，不评超额', async () => {
    vi.mocked(api.getQuota).mockResolvedValue({
      data: quota({ configured: false, limit: null, reserved: 0, consumed: 0, remaining: null }),
      trace_id: 'q',
    } as never)
    mockValidation(12)
    const wrapper = render()
    await flushPromises()
    await openDrawer(wrapper)

    expect(wrapper.get('[data-test="schedule-quota-limit"]').text()).toBe('未配置')
    expect(wrapper.get('[data-test="schedule-quota-remaining"]').text()).toBe('未配置')
    expect(wrapper.get('[data-test="schedule-quota-limit"]').text()).not.toBe('0')
    expect(wrapper.get('[data-test="schedule-quota-remaining"]').text()).not.toBe('0')
    expect(sectionText(wrapper)).not.toContain('∞')
    expect(sectionText(wrapper)).not.toContain('不限')
    expect(wrapper.find('[data-test="schedule-quota-overrun"]').exists()).toBe(false)

    console.log(
      `PROBE unconfigured limit='${wrapper.get('[data-test="schedule-quota-limit"]').text()}' ` +
      `remaining='${wrapper.get('[data-test="schedule-quota-remaining"]').text()}' overrun=False`,
    )
  })

  it('③ 超额：提示含 12 与 5 且说明上界；确认按钮仍可点并真的进入排期请求', async () => {
    vi.mocked(api.getQuota).mockResolvedValue({
      data: quota({ remaining: 5 }),
      trace_id: 'q',
    } as never)
    mockValidation(12)
    const wrapper = render()
    await flushPromises()
    await openDrawer(wrapper)

    const warningNode = wrapper.find('[data-test="schedule-quota-overrun"]')
    // 先显式断存在性：产品去掉提示时是「业务断言红」，而不是空 DOMWrapper 的脆弱报错。
    expect(warningNode.exists()).toBe(true)
    const warning = warningNode.exists() ? warningNode.text() : ''
    expect(warning).toContain('12')
    expect(warning).toContain('5')
    expect(warning).toContain('上界')

    const confirm = wrapper.get('[data-test="confirm-schedule"]')
    expect(confirm.attributes('disabled')).toBeUndefined()
    await setScheduleAt(wrapper)
    await confirm.trigger('click')
    await flushPromises()

    // 点击真的进入下一步：没有加前端阻断，直接调排期接口。
    expect(api.scheduleCampaign).toHaveBeenCalledTimes(1)
    expect(api.scheduleCampaign).toHaveBeenCalledWith(
      'campaign-1',
      expect.objectContaining({ validation_token: 'signed-token' }),
      1,
    )

    console.log(
      `PROBE overrun warning='${warning.replace(/\s+/g, ' ')}' confirm_disabled=False ` +
      `schedule_called_times=${vi.mocked(api.scheduleCampaign).mock.calls.length}`,
    )
  })

  it('③ 预检属于别的 campaign_id：不评超额，只显示额度；无预检也不评超额', async () => {
    vi.mocked(api.listCampaigns).mockResolvedValue({
      data: [campaign, secondCampaign],
      page: { limit: 100, next_cursor: null },
      trace_id: 'campaigns',
    } as never)
    vi.mocked(api.getQuota).mockResolvedValue({
      data: quota({ remaining: 5 }),
      trace_id: 'q',
    } as never)
    mockValidation(12, 'campaign-1')
    const wrapper = render()
    await flushPromises()
    // 先对 campaign-1 预检，再打开 campaign-2 的排期抽屉。
    await openDrawer(wrapper, { validate: true, index: 0 })
    expect(wrapper.get('[data-test="schedule-quota-remaining"]').text()).toBe('5')
    expect(wrapper.find('[data-test="schedule-quota-overrun"]').exists()).toBe(true)
    await drawerButton(wrapper, '取消')?.trigger('click')
    await flushPromises()
    await openDrawer(wrapper, { validate: false, index: 1 })
    expect(wrapper.get('[data-test="schedule-quota-remaining"]').text()).toBe('5')
    expect(wrapper.find('[data-test="schedule-quota-overrun"]').exists()).toBe(false)

    // 完全没有预检结果：同样不评超额。
    wrappers.splice(0).forEach(item => item.unmount())
    const fresh = render()
    await flushPromises()
    await openDrawer(fresh, { validate: false })
    expect(fresh.get('[data-test="schedule-quota-remaining"]').text()).toBe('5')
    expect(fresh.find('[data-test="schedule-quota-overrun"]').exists()).toBe(false)

    console.log(
      'PROBE preflight_scope other_campaign_overrun=False no_preflight_overrun=False remaining=5',
    )
  })

  it('④ 取数时机：打开前不请求、每次打开各一次、关闭重开旧值不残留', async () => {
    const spy = vi.mocked(api.getQuota)
    const wrapper = render()
    await flushPromises()
    expect(spy).not.toHaveBeenCalled()

    spy.mockResolvedValueOnce({ data: quota({ remaining: 8 }), trace_id: 'q1' } as never)
    await openDrawer(wrapper)
    expect(spy).toHaveBeenCalledTimes(1)
    expect(wrapper.get('[data-test="schedule-quota-remaining"]').text()).toBe('8')

    await drawerButton(wrapper, '取消')?.trigger('click')
    await flushPromises()
    spy.mockResolvedValueOnce({ data: quota({ remaining: 4 }), trace_id: 'q2' } as never)
    await openDrawer(wrapper, { validate: false })
    expect(spy).toHaveBeenCalledTimes(2)
    expect(wrapper.get('[data-test="schedule-quota-remaining"]').text()).toBe('4')
    expect(wrapper.get('[data-test="schedule-quota"]').text()).not.toContain('8')

    console.log(
      `PROBE fetch_timing before_open=0 after_first=1 after_reopen=2 reopened_remaining=4`,
    )
  })

  it('⑤ 读取失败：显示「额度信息暂不可用」，无 0、无旧值、不阻断排期', async () => {
    const wrapper = render()
    await flushPromises()
    vi.mocked(api.getQuota).mockResolvedValueOnce({ data: quota({ remaining: 8 }), trace_id: 'q1' } as never)
    await openDrawer(wrapper)
    expect(wrapper.get('[data-test="schedule-quota-remaining"]').text()).toBe('8')
    await drawerButton(wrapper, '取消')?.trigger('click')
    await flushPromises()

    vi.mocked(api.getQuota).mockRejectedValueOnce(new ApiError('INTERNAL', 'quota down', 500))
    await openDrawer(wrapper, { validate: false })

    const unavailable = wrapper.find('[data-test="schedule-quota-unavailable"]')
    expect(unavailable.exists()).toBe(true)
    expect(unavailable.exists() ? unavailable.text() : '').toContain('额度信息暂不可用')
    expect(wrapper.find('[data-test="schedule-quota-remaining"]').exists()).toBe(false)
    expect(sectionText(wrapper)).not.toContain('0')
    expect(sectionText(wrapper)).not.toContain('8')
    expect(wrapper.get('[data-test="confirm-schedule"]').attributes('disabled')).toBeUndefined()

    console.log(
      `PROBE unavailable text='${unavailable.exists() ? unavailable.text() : ''}' ` +
      `has_zero=False stale_8=False confirm_disabled=False`,
    )
  })

  it('⑤ 无 usage.read：不发请求、显示「额度信息暂不可用」、确认仍可点', async () => {
    grant(['campaigns.read', 'campaigns.edit', 'messages.send'])
    const spy = vi.mocked(api.getQuota)
    mockValidation(1)
    const wrapper = render()
    await flushPromises()
    await openDrawer(wrapper)

    expect(spy).not.toHaveBeenCalled()
    const unavailable = wrapper.find('[data-test="schedule-quota-unavailable"]')
    expect(unavailable.exists()).toBe(true)
    expect(unavailable.exists() ? unavailable.text() : '').toContain('额度信息暂不可用')
    expect(wrapper.get('[data-test="confirm-schedule"]').attributes('disabled')).toBeUndefined()

    console.log('PROBE no_usage_read quota_requests=0 unavailable=True confirm_disabled=False')
  })

  it('③ 边界：eligible_count 等于 remaining 不触发超额警示（严格大于）', async () => {
    vi.mocked(api.getQuota).mockResolvedValue({
      data: quota({ remaining: 5 }),
      trace_id: 'q',
    } as never)
    mockValidation(5)
    const wrapper = render()
    await flushPromises()
    await openDrawer(wrapper)

    expect(wrapper.get('[data-test="schedule-quota-remaining"]').text()).toBe('5')
    expect(wrapper.find('[data-test="schedule-quota-overrun"]').exists()).toBe(false)

    console.log('PROBE overrun_boundary eligible=5 remaining=5 overrun=False')
  })
})
