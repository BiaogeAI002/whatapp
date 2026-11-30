/**
 * AC11.03 前端独立验收（QA2）：活动报告页。
 *
 * 不 import 作者的 CampaignView.test.ts；自己喂 report/recipients 响应，逐桶对账。
 * 覆盖：桶文案与数值（accepted/unknown/completed/delivered_total）、分页累加对账、
 * 404/422 错误码、timeline 截断、权限入口与零请求（含 positive control）。
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import {
  ApiError,
  api,
  type CampaignRecipientReportView,
  type CampaignReportView,
  type CampaignView,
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

const campaign: CampaignView = {
  id: 'campaign-1',
  connection_id: 'connection-1',
  message_template_id: 'template-1',
  name: 'AC11.03 报告活动',
  locale: 'zh-CN',
  variable_bindings: {},
  recipient_filter: { tags: [], contact_ids: [], import_id: null },
  scheduled_at: null,
  content_preset_id: null,
  content_preset_version: null,
  content_preset_snapshot: null,
  config_hash: 'hash',
  status: 'running',
  version: 1,
}

const BUCKET_KEYS = [
  'selected',
  'eligible',
  'suppressed',
  'pending',
  'queued',
  'submitting',
  'retry_wait',
  'accepted',
  'delivered',
  'read',
  'failed',
  'unknown',
  'cancelled',
] as const

// 混合终态：accepted=2 与 delivered=1 数字不同；unknown 单列；completed 但非全送达。
const mixedCounts: CampaignReportView['counts'] = {
  selected: 9,
  eligible: 8,
  suppressed: 1,
  pending: 0,
  queued: 1,
  submitting: 0,
  retry_wait: 0,
  accepted: 2,
  delivered: 1,
  read: 1,
  failed: 1,
  unknown: 1,
  cancelled: 1,
  delivered_total: 2,
}

function reportView(overrides: Partial<CampaignReportView> = {}): CampaignReportView {
  return {
    campaign_id: 'campaign-1',
    campaign_status: 'running',
    scheduled_at: null,
    completed: false,
    counts: mixedCounts,
    timeline: [
      {
        job_id: 'job-1',
        kind: 'campaign_dispatch',
        status: 'succeeded',
        attempt: 1,
        created_at: '2026-11-30T00:00:00Z',
        updated_at: '2026-11-30T00:00:00Z',
        error_code: null,
      },
    ],
    timeline_truncated: false,
    ...overrides,
  }
}

function recipient(
  status: CampaignRecipientReportView['status'],
  contactId: string,
): CampaignRecipientReportView {
  return {
    contact_id: contactId,
    step: 1,
    eligibility: 'eligible',
    status,
    reason_code: null,
    message_id: null,
    occurred_at: '2026-11-30T00:00:00Z',
    status_updated_at: '2026-11-30T00:00:00Z',
  }
}

const wrappers: ReturnType<typeof mount>[] = []

function render(permissions: string[] = ['campaigns.read']) {
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, {
      status: 'authenticated',
      session: { permissions, member: { id: 'qa2-member', organization_id: null } },
    })
  })
  const wrapper = mount(CampaignViewComponent, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

function buttonIn(wrapper: ReturnType<typeof mount>, label: string) {
  return wrapper.findAll('button').find(item => item.text().trim() === label)
}

async function openReport(wrapper: ReturnType<typeof mount>) {
  await flushPromises()
  buttonIn(wrapper, '报告')?.trigger('click')
  await flushPromises()
}

function pageOf(data: CampaignRecipientReportView[], next: string | null) {
  return { data, page: { limit: 50, next_cursor: next }, trace_id: 'recipients' } as never
}

function mockReport(view: CampaignReportView) {
  vi.spyOn(api, 'getCampaignReport').mockResolvedValue({ data: view, trace_id: 'report' } as never)
}

function mockRecipientPages(
  pages: Array<{ data: CampaignRecipientReportView[]; next: string | null }>,
) {
  let index = 0
  vi.spyOn(api, 'listCampaignRecipients').mockImplementation(async () => {
    const page = pages[Math.min(index, pages.length - 1)]
    index += 1
    return pageOf(page.data, page.next)
  })
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.spyOn(api, 'listCampaigns').mockResolvedValue({
    data: [campaign],
    page: { limit: 100, next_cursor: null },
    trace_id: 'campaigns',
  } as never)
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('AC11.03 活动报告（QA2 独立验收）', () => {
  it('逐桶渲染文案与数值：accepted 非已送达、unknown 单列、completed 非全送达、delivered_total 非桶', async () => {
    mockReport(reportView({ completed: true }))
    mockRecipientPages([{ data: [recipient('delivered', 'c-1')], next: null }])
    const wrapper = render()
    await openReport(wrapper)

    // 13 个桶各一行，数值与喂入的计数逐个相等；delivered_total 不占桶位。
    expect(wrapper.findAll('[data-test^="count-"]')).toHaveLength(BUCKET_KEYS.length)
    for (const key of BUCKET_KEYS) {
      const row = wrapper.find(`[data-test="count-${key}"]`)
      expect(row.exists(), `缺少桶 ${key}`).toBe(true)
      expect(row.find('dd').text(), `桶 ${key} 数值不符`).toBe(String(mixedCounts[key]))
    }
    expect(wrapper.find('[data-test="count-delivered_total"]').exists()).toBe(false)
    const total = wrapper.find('[data-test="report-delivered-total"]')
    expect(total.text()).toContain('派生值')
    expect(total.text()).toContain(String(mixedCounts.delivered_total))

    // accepted 不能被当作已送达；出现「已送达」时只允许是否定式「非已送达」。
    const accepted = wrapper.find('[data-test="count-accepted"]').text()
    expect(accepted).toContain('已接受')
    expect(accepted).not.toContain('已送达 delivered')
    expect(accepted).not.toMatch(/(?<!非)已送达/)

    // unknown 独立成行且明确不并入 failed；failed 行不夹带 unknown。
    const unknown = wrapper.find('[data-test="count-unknown"]')
    expect(unknown.text()).toContain('不并入失败')
    expect(unknown.find('dd').text()).toBe('1')
    expect(unknown.element.closest('section')?.querySelector('h4')?.textContent).toBe('终态')
    const failed = wrapper.find('[data-test="count-failed"]')
    expect(failed.text()).not.toContain('unknown')
    expect(failed.find('dd').text()).toBe('1')

    // completed=true 只表示流程完成；任何「全部送达」出现都必须是否定式。
    const completed = wrapper.find('[data-test="report-completed"]').text()
    expect(completed).toContain('已完成投递流程')
    expect(completed).not.toMatch(/(?<!不等于)全部送达/)

    console.log(
      `PROBE buckets accepted=${mixedCounts.accepted} delivered=${mixedCounts.delivered} ` +
        `read=${mixedCounts.read} failed=${mixedCounts.failed} unknown=${mixedCounts.unknown} ` +
        `cancelled=${mixedCounts.cancelled} delivered_total=${mixedCounts.delivered_total} ` +
        `bucket_rows=${wrapper.findAll('[data-test^="count-"]').length} completed_tag="${completed}"`,
    )
  })

  it('分页累加后按 status 分组计数与 report 桶一致', async () => {
    const counts: CampaignReportView['counts'] = {
      selected: 5,
      eligible: 5,
      suppressed: 0,
      pending: 0,
      queued: 0,
      submitting: 0,
      retry_wait: 0,
      accepted: 0,
      delivered: 3,
      read: 1,
      failed: 0,
      unknown: 1,
      cancelled: 0,
      delivered_total: 4,
    }
    mockReport(reportView({ counts }))
    mockRecipientPages([
      {
        data: [recipient('delivered', 'c-1'), recipient('delivered', 'c-2'), recipient('read', 'c-3')],
        next: 'cursor-2',
      },
      { data: [recipient('delivered', 'c-4'), recipient('unknown', 'c-5')], next: null },
    ])
    const wrapper = render()
    await openReport(wrapper)

    buttonIn(wrapper, '加载更多')?.trigger('click')
    await flushPromises()

    expect(api.listCampaignRecipients).toHaveBeenCalledTimes(2)
    expect(api.listCampaignRecipients).toHaveBeenLastCalledWith('campaign-1', {
      status: undefined,
      limit: 50,
      cursor: 'cursor-2',
    })

    const rows = wrapper.findAll('[data-test="recipient-table"] .el-table__body tr')
    expect(rows).toHaveLength(5) // 2+3 累加，不是覆盖成 2
    const statuses = rows.map(row => row.findAll('td')[1].text())
    const grouped: Record<string, number> = {}
    for (const status of statuses) grouped[status] = (grouped[status] ?? 0) + 1
    for (const status of ['delivered', 'read', 'unknown'] as const) {
      expect(grouped[status] ?? 0, `${status} 明细数`).toBe(counts[status])
    }

    console.log(
      `PROBE paging rows=${rows.length} grouped=${JSON.stringify(grouped)} ` +
        `report={delivered:${counts.delivered},read:${counts.read},unknown:${counts.unknown}} ` +
        `second_cursor=cursor-2`,
    )
  })

  it('404/422 显示真实错误码，timeline 截断显示提示', async () => {
    vi.spyOn(api, 'getCampaignReport').mockRejectedValueOnce(
      new ApiError('NOT_FOUND', '活动不存在或跨租户', 404),
    )
    mockRecipientPages([{ data: [], next: null }])
    const notFound = render()
    await openReport(notFound)
    const reportError = notFound.find('.report-error')
    expect(reportError.exists()).toBe(true)
    expect(reportError.text()).toContain('HTTP 404 · NOT_FOUND')
    expect(notFound.find('.report-empty').exists()).toBe(false)

    mockReport(reportView())
    vi.spyOn(api, 'listCampaignRecipients').mockRejectedValueOnce(
      new ApiError('VALIDATION_FAILED', '非法筛选值', 422),
    )
    const invalid = render()
    await openReport(invalid)
    const recipientsError = invalid.find('.report-recipients-error')
    expect(recipientsError.exists()).toBe(true)
    expect(recipientsError.text()).toContain('HTTP 422 · VALIDATION_FAILED')

    mockReport(reportView({ timeline_truncated: true }))
    mockRecipientPages([{ data: [], next: null }])
    const truncated = render()
    await openReport(truncated)
    expect(truncated.find('[data-test="report-truncated"]').text()).toContain('只显示最近 50 条')

    console.log(
      'PROBE errors report404="HTTP 404 · NOT_FOUND" detail422="HTTP 422 · VALIDATION_FAILED" ' +
        'truncated="只显示最近 50 条" empty_data_rendered=false',
    )
  })

  it('无 campaigns.read 不渲染入口且不发请求；加载后撤权入口消失（显式验守卫）', async () => {
    // 1) 新会话无权限：load() 直接 403，表格不渲染，报告请求零次。
    const reportSpy = vi.spyOn(api, 'getCampaignReport')
    const blocked = render(['campaigns.edit'])
    await flushPromises()

    expect(blocked.text()).toContain('缺少活动读取权限')
    expect(blocked.find('[data-test="open-report"]').exists()).toBe(false)
    expect(buttonIn(blocked, '报告')).toBeUndefined()
    expect(reportSpy).not.toHaveBeenCalled()

    // 2) 有权限加载出活动后再撤权：行仍在、入口必须消失（v-if 本身生效）。
    const allowed = render(['campaigns.read'])
    await flushPromises()
    expect(allowed.find('[data-test="open-report"]').exists()).toBe(true)
    expect(allowed.text()).toContain('AC11.03 报告活动')
    Object.assign(authStore, {
      session: { ...authStore.session, permissions: ['campaigns.edit'] },
    })
    await flushPromises()
    expect(allowed.text()).toContain('AC11.03 报告活动')
    expect(allowed.find('[data-test="open-report"]').exists()).toBe(false)

    // 3) positive control：同一 spy 在有权入口点击时必须计数 1，否则上面的 0 是空断言。
    mockRecipientPages([{ data: [], next: null }])
    vi.mocked(api.getCampaignReport).mockResolvedValue({
      data: reportView(),
      trace_id: 'report',
    } as never)
    vi.mocked(api.getCampaignReport).mockClear()
    const interactive = render(['campaigns.read'])
    await openReport(interactive)
    expect(reportSpy).toHaveBeenCalledTimes(1)

    console.log(
      'PROBE permission fresh_without_entry=false fresh_without_calls=0 ' +
        'after_revoke_entry=false row_still_rendered=true with_permission_calls=1',
    )
  })

  it('报告标题按 campaign_status 说真话：cancelled/paused/scheduled 不得写「投递进行中」', async () => {
    // positive control：running 必须仍然显示「投递进行中」，否则下面的负断言可能是空断言。
    mockReport(reportView({ campaign_status: 'running', completed: false }))
    mockRecipientPages([{ data: [], next: null }])
    const running = render()
    await openReport(running)
    const runningTitle = running.find('[data-test="report-completed"]')
    expect(runningTitle.exists()).toBe(true)
    expect(runningTitle.text()).toContain('投递进行中')

    const cases: Array<[CampaignReportView['campaign_status'], string]> = [
      ['cancelled', '已取消'],
      ['paused', '已暂停'],
      ['scheduled', '尚未开始'],
    ]
    const seen: string[] = [`running=${runningTitle.text()}`]
    for (const [status, mustContain] of cases) {
      mockReport(reportView({ campaign_status: status, completed: false }))
      mockRecipientPages([{ data: [], next: null }])
      const wrapper = render()
      await openReport(wrapper)
      const title = wrapper.find('[data-test="report-completed"]')
      expect(title.exists(), `${status} 标题缺失`).toBe(true)
      const text = title.text()
      expect(text, `${status} 不得写「投递进行中」`).not.toContain('投递进行中')
      expect(text, `${status} 文案应含 ${mustContain}`).toContain(mustContain)
      seen.push(`${status}=${text}`)
    }
    console.log(`PROBE report_title ${seen.join(' | ')}`)
  })

  it('契约外 campaign_status（archived）兜底：不得崩、不得写「投递进行中」', async () => {
    // archived 不在 CampaignReportView 契约的八个状态里；服务端若透出未知值，界面必须保守降级。
    mockReport(reportView({ campaign_status: 'archived' as never, completed: false }))
    mockRecipientPages([{ data: [], next: null }])
    const wrapper = render()
    let renderError: unknown
    try {
      await openReport(wrapper)
    } catch (error) {
      renderError = error
    }
    expect(renderError, `渲染抛错：${String(renderError)}`).toBeUndefined()
    const title = wrapper.find('[data-test="report-completed"]')
    expect(title.exists(), 'report-completed 未渲染（组件崩了）').toBe(true)
    const text = title.text()
    expect(text, '未知状态不得显示「投递进行中」').not.toContain('投递进行中')
    expect(text.trim().length, '未知状态兜底文案为空').toBeGreaterThan(0)
    console.log(`PROBE report_title_unknown status=archived text="${text}" crash=false`)
  })
})
