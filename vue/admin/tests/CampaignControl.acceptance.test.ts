import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api, type CampaignView, type ConnectionView, type MessageTemplateView } from '@wa/api-client'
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
  remote_delete: { state: 'not_requested', capability: 'unverified', job_id: null, attempted_at: null, finished_at: null, error_code: null },
  version: 1,
}

function campaignOf(
  status: CampaignView['status'],
  version: number,
  scheduledAt: string | null = null,
): CampaignView {
  return {
    id: `campaign-${status}`,
    connection_id: 'connection-1',
    message_template_id: 'template-1',
    name: `campaign ${status}`,
    locale: 'zh-CN',
    variable_bindings: {
      first_name: { source: 'recipient.variables.first_name', fallback: 'customer' },
    },
    recipient_filter: { tags: ['vip'], contact_ids: [], import_id: null },
    content_preset_id: null,
    content_preset_version: null,
    content_preset_snapshot: null,
    config_hash: 'hash',
    scheduled_at: scheduledAt,
    status,
    version,
  }
}

// 期望值换算：按「当前生效的进程时区」算，测试内用 vi.stubEnv('TZ','Asia/Shanghai')
// 钉死，避免跟随宿主机时区。formatter 必须在调用时构造，否则会缓存 stub 之前的时区。
function beijingOf(naiveUtc: string): string {
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    timeZoneName: 'short',
  }).format(new Date(naiveUtc.endsWith('Z') ? naiveUtc : `${naiveUtc}Z`))
}

const wrappers: ReturnType<typeof mount>[] = []
let listCallCount = 0

function controlButtons() {
  const query = (name: string) =>
    document.body.querySelectorAll(`[data-test="${name}"]`).length
  return {
    pause: query('pause-campaign'),
    resume: query('resume-campaign'),
    cancel: query('cancel-campaign'),
  }
}

async function render(permissions: string[], campaigns: CampaignView[]) {
  // 先卸载上一轮实例：旧实例若还有 pending 的 initialize()，会在本轮
  // Object.assign 之后把旧 session 写回去，造成「权限矩阵」用例随机变绿/变红。
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.body.innerHTML = ''
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, {
      status: 'authenticated',
      session: {
        permissions,
        member: { id: 'member-1', organization_id: null },
      },
    })
  })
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
  listCallCount = 0
  vi.spyOn(api, 'listCampaigns').mockImplementation(async () => {
    listCallCount += 1
    return {
      data: campaigns,
      page: { limit: 100, next_cursor: null },
      trace_id: 'campaigns',
    }
  })
  vi.spyOn(api, 'listContentPresets').mockResolvedValue({
    data: [],
    page: { limit: 100, next_cursor: null },
    trace_id: 'presets',
  })
  const wrapper = mount(CampaignViewComponent, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  await flushPromises()
  return wrapper
}

const editPerms = [
  'connections.read',
  'message_templates.read',
  'campaigns.read',
  'campaigns.edit',
  'contacts.read',
  'messages.read',
  'messages.send',
]

beforeEach(() => {
  vi.restoreAllMocks()
  document.body.innerHTML = ''
})

/** 只取活动控制请求：能力 GET 也走 api.request，但不能算控制动作。 */
function campaignRequest(spy: { mock: { calls: unknown[][] } }, optional = false) {
  const call = spy.mock.calls.find(args => String(args[0]).includes('/campaigns/'))
  return optional ? call : call
}

describe('QA AC11.02 前端控制接线', () => {
  it('按钮按状态渲染：pause 只给 scheduled/running，resume 只给 paused，cancel 给非终态', async () => {
    await render(editPerms, [
      campaignOf('running', 5),
      campaignOf('paused', 3),
      campaignOf('draft', 1),
      campaignOf('cancelled', 2),
    ])
    const counts = controlButtons()
    console.log('VISIBILITY_COUNTS=' + JSON.stringify(counts))
    expect(counts.pause).toBe(1)
    expect(counts.resume).toBe(1)
    expect(counts.cancel).toBe(3)
  })

  it('无 campaigns.edit 时三个控制按钮全部不渲染', async () => {
    await render(
      ['campaigns.read', 'connections.read', 'message_templates.read'],
      [campaignOf('running', 5), campaignOf('paused', 3)],
    )
    const counts = controlButtons()
    console.log('NO_EDIT_COUNTS=' + JSON.stringify(counts))
    expect(counts).toEqual({ pause: 0, resume: 0, cancel: 0 })
  })

  it('pause 请求带引号 If-Match 且成功后原地更新行，不整页刷新', async () => {
    const request = vi.spyOn(api, 'request').mockResolvedValue({
      data: { ...campaignOf('running', 5), status: 'paused', version: 6 },
      trace_id: 'ctl',
    } as never)
    await render(editPerms, [campaignOf('running', 5)])
    const listBefore = listCallCount
    ;(document.body.querySelector('[data-test="pause-campaign"]') as HTMLElement).click()
    await flushPromises()
    const [path, init, options] = campaignRequest(request) as [string, RequestInit, { ifMatch?: string }]
    console.log(
      'PAUSE_REQUEST=' +
        JSON.stringify({ path, method: init.method, ifMatch: options.ifMatch, listBefore, listAfter: listCallCount }),
    )
    expect(path).toContain('/api/v1/campaigns/campaign-running/pause')
    expect(init.method).toBe('POST')
    expect(options.ifMatch).toBe('"5"')
    expect(listCallCount).toBe(listBefore)
    const rowText = document.body.textContent ?? ''
    expect(rowText).toContain('paused')
    expect(rowText).toContain('6')
  })

  it('409 VERSION_CONFLICT 会重新拉取列表并给出提示', async () => {
    vi.spyOn(api, 'request').mockRejectedValue(
      new ApiError('VERSION_CONFLICT', 'version changed', 409),
    )
    await render(editPerms, [campaignOf('running', 5)])
    const listBefore = listCallCount
    ;(document.body.querySelector('[data-test="pause-campaign"]') as HTMLElement).click()
    await flushPromises()
    console.log(
      'CONFLICT_REFRESH=' +
        JSON.stringify({ listBefore, listAfter: listCallCount, hasHint: (document.body.textContent ?? '').includes('活动版本已变化') }),
    )
    expect(listCallCount).toBe(listBefore + 1)
    expect(document.body.textContent ?? '').toContain('活动版本已变化')
  })

  // --- F20B308：resume 权限收紧到 campaigns.edit + messages.send，展示 scheduled_at ---

  it('权限矩阵：paused 行有 messages.send 时渲染恢复', async () => {
    await render(editPerms, [campaignOf('paused', 3)])
    const withSend = controlButtons()
    console.log('RESUME_PERM_WITH_SEND=' + JSON.stringify(withSend))
    expect(withSend.resume).toBe(1)
  })

  it('权限矩阵：缺 messages.send 时不渲染恢复且不发请求', async () => {
    const withoutSend = editPerms.filter(code => code !== 'messages.send')
    const request = vi.spyOn(api, 'request')
    await render(withoutSend, [campaignOf('paused', 3)])
    const missing = controlButtons()
    console.log('RESUME_PERM_WITHOUT_SEND=' + JSON.stringify(missing))
    expect(missing.resume).toBe(0)
    expect(document.body.textContent ?? '').not.toContain('按原计划时间恢复')
    // 换连接会拉取 send_media 能力；这里只断言没有活动控制请求。
    expect(campaignRequest(request, true)).toBeUndefined()
  })

  it('权限矩阵：缺 messages.send 不扩大对 canPause/canCancel 的限制', async () => {
    const withoutSend = editPerms.filter(code => code !== 'messages.send')
    await render(withoutSend, [
      campaignOf('running', 5),
      campaignOf('scheduled', 2),
    ])
    const counts = controlButtons()
    console.log('PAUSE_CANCEL_WITHOUT_SEND=' + JSON.stringify(counts))
    expect(counts.pause).toBe(2)
    expect(counts.cancel).toBe(2)
    expect(counts.resume).toBe(0)
  })

  it('权限矩阵：paused 行缺 campaigns.edit 时即使有 messages.send 也不渲染恢复', async () => {
    const readOnly = editPerms.filter(code => code !== 'campaigns.edit')
    await render(readOnly, [campaignOf('paused', 3)])
    const counts = controlButtons()
    console.log('RESUME_PERM_NO_EDIT=' + JSON.stringify(counts))
    expect(counts.resume).toBe(0)
  })

  it('scheduled_at 有值按北京时间显示（17:00 GMT+8），null 不留空占位', async () => {
    vi.stubEnv('TZ', 'Asia/Shanghai')
    try {
    // 后端存 naive UTC（不带后缀），前端必须补 Z 再换算，否则会被当成本地 09:00。
    const at = '2026-12-02T09:00:00'
    await render(editPerms, [
      campaignOf('paused', 3, at),
      campaignOf('running', 4, null),
    ])
    const cells = document.body.querySelectorAll('[data-test="campaign-scheduled-at"]')
    const text = cells[0]?.textContent?.trim() ?? ''
    const hint = document.body.querySelector('[data-test="resume-hint"]')?.textContent ?? ''
    console.log(
      'SCHEDULED_AT_DISPLAY=' +
        JSON.stringify({
          cells: cells.length,
          text,
          expected: beijingOf(at),
          hint,
          nullRowHasCell: !!document.body
            .querySelectorAll('tbody tr')[1]
            ?.querySelector('[data-test="campaign-scheduled-at"]'),
        }),
    )
    expect(cells.length).toBe(1)
    // 三条硬卡：换算真的发生了，不是原样输出。
    expect(text).toContain('17:00')
    expect(text).toContain('GMT+8')
    expect(text).not.toContain('09:00')
    expect(text).toBe(beijingOf(at))
    expect(hint).toContain('17:00')
    expect(hint).not.toContain('09:00')
    expect(document.body.textContent ?? '').not.toContain('null')
    expect(document.body.textContent ?? '').not.toContain(at)
    } finally {
      vi.unstubAllEnvs()
    }
  })

  it('resume 成功后行内 scheduled_at 跟随响应更新', async () => {
    vi.stubEnv('TZ', 'Asia/Shanghai')
    try {
    const original = '2026-12-02T09:00:00'
    const updated = '2026-12-03T10:30:00'
    const request = vi.spyOn(api, 'request').mockResolvedValue({
      data: { ...campaignOf('paused', 3, original), status: 'running', version: 4, scheduled_at: updated },
      trace_id: 'ctl',
    } as never)
    await render(editPerms, [campaignOf('paused', 3, original)])
    const before = document.body.querySelector('[data-test="campaign-scheduled-at"]')?.textContent?.trim()
    ;(document.body.querySelector('[data-test="resume-campaign"]') as HTMLElement).click()
    await flushPromises()
    const after = document.body.querySelector('[data-test="campaign-scheduled-at"]')?.textContent?.trim()
    const [path, init, options] = campaignRequest(request) as [
      string,
      RequestInit,
      { ifMatch?: string },
    ]
    console.log(
      'RESUME_SCHEDULED_AT_UPDATE=' +
        JSON.stringify({ before, after, path, method: init.method, ifMatch: options.ifMatch, body: init.body }),
    )
    expect(init.method).toBe('POST')
    expect(options.ifMatch).toBe('"3"')
    expect(JSON.parse(String(init.body))).toEqual({ scheduled_at: null })
    expect(before).toBe(beijingOf(original))
    expect(after).toBe(beijingOf(updated))
    expect(after).toContain('18:30')
    expect(after).toContain('GMT+8')
    } finally {
      vi.unstubAllEnvs()
    }
  })
})
