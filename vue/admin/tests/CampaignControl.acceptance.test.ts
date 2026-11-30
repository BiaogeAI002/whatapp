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
  version: 1,
}

function campaignOf(status: CampaignView['status'], version: number): CampaignView {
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
    scheduled_at: null,
    status,
    version,
  }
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
    const [path, init, options] = request.mock.calls[0] as unknown as [string, RequestInit, { ifMatch?: string }]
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
})
