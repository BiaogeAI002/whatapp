import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import {
  ApiError,
  api,
  type CampaignRecipientReportView,
  type QuotaView,
  type CampaignReportView,
  type CampaignView,
  type ConnectionView,
  type ContentPresetView,
  type MessageTemplateView,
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

const alternateTemplate: MessageTemplateView = {
  ...template,
  id: 'template-2',
  name: 'Alternate approved template',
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

const campaign: CampaignView = {
  id: 'campaign-1',
  connection_id: 'connection-1',
  message_template_id: 'template-1',
  name: 'Spring campaign',
  locale: 'zh-CN',
  variable_bindings: {
    first_name: {
      source: 'recipient.variables.first_name',
      fallback: 'customer',
    },
  },
  recipient_filter: { tags: ['vip'], contact_ids: [], import_id: null },
  content_preset_id: null,
  content_preset_version: null,
  content_preset_snapshot: null,
  config_hash: 'hash',
  scheduled_at: null,
  status: 'draft',
  version: 1,
}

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

const wrappers: ReturnType<typeof mount>[] = []

function button(text: string) {
  return Array.from(document.body.querySelectorAll('button')).find(
    item => item.textContent?.trim() === text,
  ) as HTMLButtonElement | undefined
}

function render() {
  const wrapper = mount(CampaignViewComponent, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, {
      status: 'authenticated',
      session: {
        permissions: [
          'connections.read',
          'message_templates.read',
          'message_templates.sync',
          'campaigns.read',
          'campaigns.edit',
          'contacts.read',
          'messages.read',
          'messages.send',
          'usage.read',
        ],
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
  vi.spyOn(api, 'listCampaigns').mockResolvedValue({
    data: [campaign],
    page: { limit: 100, next_cursor: null },
    trace_id: 'campaigns',
  })
  vi.spyOn(api, 'syncMessageTemplates').mockResolvedValue({
    data: {
      id: 'job-sync',
      kind: 'message_template_sync',
      status: 'failed',
      processed: 1,
      succeeded: 0,
      failed: 1,
      resource: { type: 'connection', id: 'connection-1', url: null },
      result_resource: null,
      error_code: 'PROVIDER_CAPABILITY_UNSUPPORTED',
      created_at: '2026-11-03T00:00:00Z',
      status_url: '/api/v1/jobs/job-sync',
      version: 1,
    },
    trace_id: 'sync',
  })
  vi.spyOn(api, 'listContentPresets').mockResolvedValue({
    data: [contentPreset],
    page: { limit: 100, next_cursor: null },
    trace_id: 'content-presets',
  })
  vi.spyOn(api, 'createCampaign').mockResolvedValue({
    data: campaign,
    trace_id: 'create',
  })
  vi.spyOn(api, 'updateCampaign').mockResolvedValue({
    data: campaign,
    trace_id: 'update',
  })
  vi.spyOn(api, 'validateCampaign').mockResolvedValue({
    data: {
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
      created_at: '2026-11-03T00:00:00Z',
      status_url: '/api/v1/jobs/job-validate',
      version: 1,
    },
    trace_id: 'validate',
  })
  vi.spyOn(api, 'getCampaignValidation').mockResolvedValue({
    data: {
      id: 'validation-1',
      campaign_id: 'campaign-1',
      campaign_version: 1,
      config_hash: 'hash',
      validation_token: 'signed-token',
      expires_at: '2026-11-03T00:15:00Z',
      eligible_count: 1,
      suppressed_count: 0,
      errors: [],
      campaign,
    },
    trace_id: 'validation',
  })
  vi.spyOn(api, 'getJob').mockResolvedValue({
    data: {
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
      created_at: '2026-11-03T00:00:00Z',
      status_url: '/api/v1/jobs/job-validate',
      version: 1,
    },
    trace_id: 'job',
  })
  vi.spyOn(api, 'listCampaignRecipientPreviews').mockResolvedValue({
    data: [
      {
        contact_id: 'contact-1',
        display_name: 'Alice',
        phone_masked: '+15****0001',
        eligibility: 'eligible',
        reason_code: null,
        variables: { first_name: 'Alice' },
        missing_variables: [],
        snapshot_hash: 'a'.repeat(64),
      },
    ],
    page: { limit: 20, next_cursor: 'preview-next' },
    trace_id: 'recipient-preview',
  })
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))
afterEach(() => vi.useRealTimers())

describe('CampaignView', () => {
  it('loads campaigns for a minimal reader without requesting connections or templates', async () => {
    vi.mocked(authStore.initialize).mockImplementationOnce(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: {
          permissions: ['campaigns.read'],
          member: { id: 'reader-1', organization_id: null },
        },
      })
    })
    const wrapper = render()
    await flushPromises()

    expect(api.listCampaigns).toHaveBeenCalledWith({ limit: 100 })
    expect(api.listConnections).not.toHaveBeenCalled()
    expect(api.listMessageTemplates).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('Spring campaign')
    expect(wrapper.text()).not.toContain('缺少连接读取权限')
    expect(wrapper.text()).not.toContain('缺少模板读取权限')
  })

  it('lists approved templates and draft campaigns without schedule/send controls', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listMessageTemplates).toHaveBeenCalled()
    expect(api.listCampaigns).toHaveBeenCalled()
    expect(wrapper.text()).toContain('Approved template')
    expect(wrapper.text()).toContain('Spring campaign')
    expect(wrapper.text()).not.toContain('计划发送')
    expect(wrapper.text()).not.toContain('立即发送')
  })

  it('shows the explicit unsupported template-sync error', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[data-test="sync-templates"]').trigger('click')
    await flushPromises()

    expect(api.syncMessageTemplates).toHaveBeenCalled()
    expect(wrapper.text()).toContain('PROVIDER_CAPABILITY_UNSUPPORTED')
  })

  it('creates a draft with recipient filter and variable bindings', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[data-test="new-campaign"]').trigger('click')
    await wrapper.find('[aria-label="活动名称"]').setValue('New campaign')
    await wrapper.find('[aria-label="收件人标签"]').setValue('vip')
    const save = Array.from(document.body.querySelectorAll('button')).find(
      button => button.textContent?.trim() === '保存活动',
    ) as HTMLButtonElement | undefined
    save?.click()
    await flushPromises()

    expect(api.createCampaign).toHaveBeenCalledWith(
      expect.objectContaining({
        name: 'New campaign',
        recipient_filter: expect.objectContaining({ tags: ['vip'] }),
      }),
      expect.stringMatching(/^[0-9a-f-]{36}$/),
    )
  })

  it('keeps the draft action usable after rejecting an empty audience', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[data-test="new-campaign"]').trigger('click')
    await wrapper.find('[aria-label="活动名称"]').setValue('Missing audience')
    const save = Array.from(document.body.querySelectorAll('button')).find(
      button => button.textContent?.trim() === '保存活动',
    ) as HTMLButtonElement | undefined
    save?.click()
    await flushPromises()

    expect(api.createCampaign).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('标签、联系人 ID、导入 ID 至少选择一项')
    expect(save?.disabled).toBe(false)
  })

  it('validates a draft and polls the immutable result', async () => {
    vi.useFakeTimers()
    vi.mocked(api.getJob)
      .mockResolvedValueOnce({
        data: {
          id: 'job-validate',
          kind: 'campaign_validate',
          status: 'running',
          processed: 0,
          succeeded: 0,
          failed: 0,
          resource: { type: 'campaign', id: 'campaign-1', url: null },
          result_resource: null,
          error_code: null,
          created_at: '2026-11-03T00:00:00Z',
          status_url: '/api/v1/jobs/job-validate',
          version: 1,
        },
        trace_id: 'job-running',
      })
      .mockResolvedValueOnce({
        data: {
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
            url: '/api/v1/opaque-validation-result/validation-1',
          },
          error_code: null,
          created_at: '2026-11-03T00:00:00Z',
          status_url: '/api/v1/jobs/job-validate',
          version: 1,
        },
        trace_id: 'job-done',
      })
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[data-test="validate-campaign"]').trigger('click')
    await vi.advanceTimersByTimeAsync(1000)
    await flushPromises()

    expect(api.validateCampaign).toHaveBeenCalledWith(
      'campaign-1',
      1,
      expect.stringMatching(/^[0-9a-f-]{36}$/),
    )
    expect(api.getJob).toHaveBeenCalledWith('job-validate')
    expect(api.getCampaignValidation).toHaveBeenCalledWith(
      'campaign-1',
      'validation-1',
    )
    expect(api.listCampaignRecipientPreviews).toHaveBeenCalledWith(
      'campaign-1',
      { limit: 20 },
    )
    expect(wrapper.text()).toContain('eligible_count')
    expect(wrapper.text()).toContain('Alice')
    expect(wrapper.text()).toContain('+15****0001')
  })

  it('loads the next recipient preview page with the server cursor', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[data-test="validate-campaign"]').trigger('click')
    await flushPromises()
    await wrapper.find('[data-test="preview-next"]').trigger('click')
    await flushPromises()

    expect(api.listCampaignRecipientPreviews).toHaveBeenLastCalledWith(
      'campaign-1',
      { limit: 20, cursor: 'preview-next' },
    )
  })

  it('renders contact-level validation errors', async () => {
    vi.mocked(api.getCampaignValidation).mockResolvedValueOnce({
      data: {
        id: 'validation-1',
        campaign_id: 'campaign-1',
        campaign_version: 1,
        config_hash: 'hash',
        validation_token: 'signed-token',
        expires_at: '2026-11-03T00:15:00Z',
        eligible_count: 0,
        suppressed_count: 0,
        errors: [
          {
            code: 'VARIABLE_MISSING',
            contact_id: 'contact-1',
            variables: ['first_name'],
          },
          {
            code: 'CONSENT_MISSING',
            contact_id: 'contact-2',
            variables: [],
          },
        ],
        campaign,
      },
      trace_id: 'validation-error',
    })
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[data-test="validate-campaign"]').trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('VARIABLE_MISSING')
    expect(wrapper.text()).toContain('contact-1')
    expect(wrapper.text()).toContain('first_name')
    expect(wrapper.text()).toContain('CONSENT_MISSING')
    expect(wrapper.text()).toContain('contact-2')
  })

  it('updates an existing draft with its current version', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[data-test="edit-campaign"]').trigger('click')
    const save = Array.from(document.body.querySelectorAll('button')).find(
      button => button.textContent?.trim() === '保存活动',
    ) as HTMLButtonElement | undefined
    save?.click()
    await flushPromises()

    expect(api.updateCampaign).toHaveBeenCalledWith(
      'campaign-1',
      expect.objectContaining({ name: 'Spring campaign' }),
      1,
    )
  })

  it('preserves existing variable bindings while opening an edit with another template', async () => {
    vi.mocked(api.listMessageTemplates).mockResolvedValue({
      data: [alternateTemplate, template],
      page: { limit: 100, next_cursor: null },
      trace_id: 'templates-with-alternate-first',
    })
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[data-test="edit-campaign"]').trigger('click')
    await flushPromises()

    button('保存活动')?.click()
    await flushPromises()

    expect(api.updateCampaign).toHaveBeenCalledWith(
      'campaign-1',
      expect.objectContaining({
        variable_bindings: {
          first_name: {
            source: 'recipient.variables.first_name',
            fallback: 'customer',
          },
        },
      }),
      1,
    )
  })

  it('copies the selected content preset id and version into the campaign draft', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[data-test="select-preset-1"]').trigger('click')
    await flushPromises()
    await wrapper.find('[aria-label="活动名称"]').setValue('Preset campaign')
    await wrapper.find('[aria-label="收件人标签"]').setValue('vip')
    button('保存活动')?.click()
    await flushPromises()

    expect(api.createCampaign).toHaveBeenCalledWith(
      expect.objectContaining({
        content_preset_id: 'preset-1',
        content_preset_version: 1,
      }),
      expect.any(String),
    )
  })

  it('preserves an existing campaign fixed preset version after preset edits', async () => {
    vi.mocked(api.listCampaigns).mockResolvedValueOnce({
      data: [
        {
          ...campaign,
          content_preset_id: contentPreset.id,
          content_preset_version: 1,
          content_preset_snapshot: {
            id: contentPreset.id,
            version: 1,
            name: contentPreset.name,
            body: 'Hello {{first_name}}',
            locale: 'zh-CN',
            variable_keys: ['first_name'],
            media_file_id: null,
          },
        },
      ],
      page: { limit: 100, next_cursor: null },
      trace_id: 'campaign-preset-v1',
    })
    vi.mocked(api.listContentPresets).mockResolvedValueOnce({
      data: [{ ...contentPreset, version: 2, body: 'Updated {{first_name}}' }],
      page: { limit: 100, next_cursor: null },
      trace_id: 'content-presets-v2',
    })
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[data-test="edit-campaign"]').trigger('click')
    expect(wrapper.text()).toContain('Welcome preset · v1')
    expect(
      (
        wrapper.find(
          '[aria-label="固定预设快照"]',
        ).element as HTMLTextAreaElement
      ).value,
    ).toBe('Hello {{first_name}}')
    button('保存活动')?.click()
    await flushPromises()

    expect(api.updateCampaign).toHaveBeenCalledWith(
      'campaign-1',
      expect.objectContaining({
        content_preset_id: contentPreset.id,
        content_preset_version: 1,
      }),
      1,
    )
  })

  it('keeps a campaign fixed preset visible after it leaves the first preset page', async () => {
    vi.mocked(api.listCampaigns).mockResolvedValueOnce({
      data: [
        {
          ...campaign,
          content_preset_id: contentPreset.id,
          content_preset_version: 1,
          content_preset_snapshot: {
            id: contentPreset.id,
            version: 1,
            name: contentPreset.name,
            body: 'Hello {{first_name}}',
            locale: 'zh-CN',
            variable_keys: ['first_name'],
            media_file_id: null,
          },
        },
      ],
      page: { limit: 100, next_cursor: null },
      trace_id: 'campaign-preset-outside-page',
    })
    vi.mocked(api.listContentPresets).mockResolvedValueOnce({
      data: [{ ...contentPreset, id: 'preset-2', name: 'Another preset' }],
      page: { limit: 20, next_cursor: 'next-page' },
      trace_id: 'content-presets-first-page',
    })
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[data-test="edit-campaign"]').trigger('click')

    expect(wrapper.text()).toContain('Welcome preset · v1 · 不在当前列表')
    expect(
      (
        wrapper.find(
          '[aria-label="固定预设快照"]',
        ).element as HTMLTextAreaElement
      ).value,
    ).toBe('Hello {{first_name}}')
  })

  it('does not show edit or validation actions to a read-only member', async () => {
    vi.mocked(authStore.initialize).mockImplementationOnce(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: {
          permissions: [
            'connections.read',
            'message_templates.read',
            'campaigns.read',
          ],
          member: { id: 'reader-1', organization_id: null },
        },
      })
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('[data-test="new-campaign"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="edit-campaign"]').exists()).toBe(false)
    expect(
      wrapper.find('[data-test="validate-campaign"]').attributes('disabled'),
    ).toBeDefined()
    expect(wrapper.find('[data-test="preview-next"]').exists()).toBe(false)
  })
})

describe('CampaignView 状态流转控制', () => {
  function campaignRow(overrides: Partial<CampaignView> = {}): CampaignView {
    return { ...campaign, ...overrides }
  }

  function campaignPage(rows: CampaignView[]) {
    return {
      data: rows,
      page: { limit: 100, next_cursor: null },
      trace_id: 'campaigns',
    }
  }

  function campaignRows(wrapper: ReturnType<typeof mount>) {
    return wrapper
      .get('[data-test="campaign-table"]')
      .findAll('tbody tr')
  }

  function mockControlResponse(row: CampaignView) {
    return vi
      .spyOn(api, 'request')
      .mockResolvedValue({ data: row, trace_id: 'campaign-control' } as never)
  }

  it('暂停 scheduled 活动：If-Match 带当前版本，成功后只替换该行', async () => {
    vi.mocked(api.listCampaigns).mockResolvedValueOnce(
      campaignPage([campaignRow({ status: 'scheduled', version: 5 })]),
    )
    const request = mockControlResponse(
      campaignRow({ status: 'paused', version: 6 }),
    )
    const wrapper = render()
    await flushPromises()
    const listCalls = vi.mocked(api.listCampaigns).mock.calls.length

    await wrapper.get('[data-test="pause-campaign"]').trigger('click')
    await flushPromises()

    expect(request).toHaveBeenCalledWith(
      '/api/v1/campaigns/campaign-1/pause',
      { method: 'POST' },
      { csrf: true, ifMatch: '"5"' },
    )
    const rowText = campaignRows(wrapper)[0]!.text()
    expect(rowText).toContain('paused')
    expect(rowText).toContain('6')
    expect(wrapper.find('[data-test="pause-campaign"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="resume-campaign"]').exists()).toBe(true)
    expect(api.listCampaigns).toHaveBeenCalledTimes(listCalls)
  })

  it('恢复 paused 活动：请求体带 scheduled_at 且 If-Match 用最新版本', async () => {
    vi.mocked(api.listCampaigns).mockResolvedValueOnce(
      campaignPage([campaignRow({ status: 'paused', version: 6 })]),
    )
    const request = mockControlResponse(
      campaignRow({ status: 'running', version: 7 }),
    )
    const wrapper = render()
    await flushPromises()

    const pausedRowText = campaignRows(wrapper)[0]!.text()
    expect(pausedRowText).toContain('按原计划时间恢复')

    await wrapper.get('[data-test="resume-campaign"]').trigger('click')
    await flushPromises()

    expect(request).toHaveBeenCalledWith(
      '/api/v1/campaigns/campaign-1/resume',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ scheduled_at: null }),
      },
      { csrf: true, ifMatch: '"6"' },
    )
    const rowText = campaignRows(wrapper)[0]!.text()
    expect(rowText).toContain('running')
    expect(rowText).toContain('7')
    expect(wrapper.find('[data-test="pause-campaign"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="resume-campaign"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="resume-hint"]').exists()).toBe(false)
  })

  it('任一操作进行中时，其他行的流转按钮同样禁用', async () => {
    vi.mocked(api.listCampaigns).mockResolvedValueOnce(
      campaignPage([
        campaignRow({ id: 'c-one', status: 'scheduled', version: 5 }),
        campaignRow({ id: 'c-two', status: 'scheduled', version: 6 }),
      ]),
    )
    let resolveRequest!: (value: unknown) => void
    const pending = new Promise(resolve => {
      resolveRequest = resolve
    })
    const request = vi.spyOn(api, 'request').mockReturnValue(pending as never)
    const wrapper = render()
    await flushPromises()

    await campaignRows(wrapper)[0]!
      .find('[data-test="pause-campaign"]')
      .trigger('click')
    await flushPromises()

    expect(request.mock.calls.filter(([path]) => String(path).includes('/campaigns/'))).toHaveLength(1)
    const firstRow = campaignRows(wrapper)[0]!
    const secondRow = campaignRows(wrapper)[1]!
    expect(
      firstRow.find('[data-test="pause-campaign"]').attributes('disabled'),
    ).toBeDefined()
    expect(
      secondRow.find('[data-test="pause-campaign"]').attributes('disabled'),
    ).toBeDefined()
    expect(
      secondRow.find('[data-test="cancel-campaign"]').attributes('disabled'),
    ).toBeDefined()

    resolveRequest({
      data: campaignRow({ id: 'c-one', status: 'paused', version: 6 }),
      trace_id: 'campaign-control',
    })
    await flushPromises()

    expect(
      campaignRows(wrapper)[1]!
        .find('[data-test="pause-campaign"]')
        .attributes('disabled'),
    ).toBeUndefined()
  })

  it('取消 scheduled 活动：成功回写 cancelled，终态不再显示任何流转按钮', async () => {
    vi.mocked(api.listCampaigns).mockResolvedValueOnce(
      campaignPage([campaignRow({ status: 'scheduled', version: 5 })]),
    )
    const request = mockControlResponse(
      campaignRow({ status: 'cancelled', version: 6 }),
    )
    const wrapper = render()
    await flushPromises()

    await wrapper.get('[data-test="cancel-campaign"]').trigger('click')
    await flushPromises()

    expect(request).toHaveBeenCalledWith(
      '/api/v1/campaigns/campaign-1/cancel',
      { method: 'POST' },
      { csrf: true, ifMatch: '"5"' },
    )
    const rowText = campaignRows(wrapper)[0]!.text()
    expect(rowText).toContain('cancelled')
    expect(rowText).toContain('6')
    expect(wrapper.find('[data-test="pause-campaign"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="resume-campaign"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="cancel-campaign"]').exists()).toBe(false)
  })

  it('版本陈旧 409：展示可读提示并自动刷新为服务端最新状态', async () => {
    vi.mocked(api.listCampaigns)
      .mockResolvedValueOnce(
        campaignPage([campaignRow({ status: 'scheduled', version: 5 })]),
      )
      .mockResolvedValueOnce(
        campaignPage([campaignRow({ status: 'running', version: 9 })]),
      )
    vi.spyOn(api, 'request').mockRejectedValue(
      new ApiError('VERSION_CONFLICT', '活动版本已变化', 409) as never,
    )
    const wrapper = render()
    await flushPromises()

    await wrapper.get('[data-test="pause-campaign"]').trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('活动版本已变化，正在刷新最新状态，请重试')
    expect(api.listCampaigns).toHaveBeenCalledTimes(2)
    const rowText = campaignRows(wrapper)[0]!.text()
    expect(rowText).toContain('running')
    expect(rowText).toContain('9')
    expect(wrapper.text()).toContain('营销活动')
  })

  it('非法状态 409：提示当前状态不允许，行数据保持服务端原值', async () => {
    vi.mocked(api.listCampaigns).mockResolvedValueOnce(
      campaignPage([campaignRow({ status: 'scheduled', version: 5 })]),
    )
    const request = vi
      .spyOn(api, 'request')
      .mockRejectedValue(
        new ApiError('STATE_CONFLICT', '只有已排期或发送中的活动可以暂停', 409) as never,
      )
    const wrapper = render()
    await flushPromises()

    await wrapper.get('[data-test="pause-campaign"]').trigger('click')
    await flushPromises()

    expect(request.mock.calls.filter(([path]) => String(path).includes('/campaigns/'))).toHaveLength(1)
    expect(wrapper.text()).toContain('当前状态不允许该操作，请刷新页面后重试')
    expect(api.listCampaigns).toHaveBeenCalledTimes(1)
    const rowText = campaignRows(wrapper)[0]!.text()
    expect(rowText).toContain('scheduled')
    expect(rowText).toContain('5')
  })

  it('缺少 If-Match 的 428：提示前置条件缺失且不重复提交', async () => {
    vi.mocked(api.listCampaigns).mockResolvedValueOnce(
      campaignPage([campaignRow({ status: 'scheduled', version: 5 })]),
    )
    const request = vi
      .spyOn(api, 'request')
      .mockRejectedValue(
        new ApiError('PRECONDITION_REQUIRED', '缺少 If-Match', 428) as never,
      )
    const wrapper = render()
    await flushPromises()

    await wrapper.get('[data-test="pause-campaign"]').trigger('click')
    await flushPromises()

    expect(request.mock.calls.filter(([path]) => String(path).includes('/campaigns/'))).toHaveLength(1)
    expect(wrapper.text()).toContain('缺少版本前置条件，操作未提交，请刷新后重试')
    expect(wrapper.text()).toContain('营销活动')
    expect(api.listCampaigns).toHaveBeenCalledTimes(1)
  })

  it('按状态只渲染允许的操作：终态无流转按钮，draft 只能取消', async () => {
    vi.mocked(api.listCampaigns).mockResolvedValueOnce(
      campaignPage([
        campaignRow({ id: 'c-draft', status: 'draft', version: 1 }),
        campaignRow({ id: 'c-validating', status: 'validating', version: 2 }),
        campaignRow({ id: 'c-scheduled', status: 'scheduled', version: 3 }),
        campaignRow({ id: 'c-running', status: 'running', version: 4 }),
        campaignRow({ id: 'c-paused', status: 'paused', version: 5 }),
        campaignRow({ id: 'c-cancelled', status: 'cancelled', version: 6 }),
        campaignRow({ id: 'c-completed', status: 'completed', version: 7 }),
      ]),
    )
    const wrapper = render()
    await flushPromises()

    const rows = campaignRows(wrapper)
    const has = (index: number, test: string) =>
      rows[index]!.find(`[data-test="${test}"]`).exists()

    expect(has(0, 'pause-campaign')).toBe(false)
    expect(has(0, 'resume-campaign')).toBe(false)
    expect(has(0, 'cancel-campaign')).toBe(true)
    expect(has(1, 'pause-campaign')).toBe(false)
    expect(has(1, 'cancel-campaign')).toBe(true)
    expect(has(2, 'pause-campaign')).toBe(true)
    expect(has(2, 'resume-campaign')).toBe(false)
    expect(has(2, 'cancel-campaign')).toBe(true)
    expect(has(3, 'pause-campaign')).toBe(true)
    expect(has(3, 'cancel-campaign')).toBe(true)
    expect(has(4, 'resume-campaign')).toBe(true)
    expect(has(4, 'pause-campaign')).toBe(false)
    expect(has(4, 'cancel-campaign')).toBe(true)
    expect(has(5, 'pause-campaign')).toBe(false)
    expect(has(5, 'resume-campaign')).toBe(false)
    expect(has(5, 'cancel-campaign')).toBe(false)
    expect(has(6, 'pause-campaign')).toBe(false)
    expect(has(6, 'cancel-campaign')).toBe(false)
  })

  it('只有 campaigns.read 的成员看不到任何流转按钮', async () => {
    vi.mocked(authStore.initialize).mockImplementationOnce(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: {
          permissions: ['campaigns.read'],
          member: { id: 'reader-1', organization_id: null },
        },
      })
    })
    vi.mocked(api.listCampaigns).mockResolvedValueOnce(
      campaignPage([campaignRow({ status: 'scheduled', version: 5 })]),
    )
    const wrapper = render()
    await flushPromises()

    const request = vi.spyOn(api, 'request')
    expect(wrapper.text()).toContain('Spring campaign')
    expect(wrapper.find('[data-test="pause-campaign"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="resume-campaign"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="cancel-campaign"]').exists()).toBe(false)
    expect(request).not.toHaveBeenCalled()
  })

  it('resume 成功后行内 scheduled_at 跟随响应更新（naive UTC 按北京时间展示）', async () => {
    // 宿主机可能是 UTC；固定 TZ 让页面渲染与期望值都落在北京时间。
    vi.stubEnv('TZ', 'Asia/Shanghai')
    try {
    // 后端返回 naive UTC（不带时区后缀）；期望值在测试里用同款 Intl 从同一时刻独立算出。
    const original = '2026-12-02T09:00:00'
    const updated = '2026-12-03T10:30:00'
    const formatted = (naiveUtc: string) =>
      new Intl.DateTimeFormat('zh-CN', {
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        timeZoneName: 'short',
      }).format(new Date(`${naiveUtc}Z`))
    const originalText = formatted(original)
    const updatedText = formatted(updated)
    // 09:00 UTC 在 Asia/Shanghai 是 17:00；独立断言时区换算不是原样输出。
    expect(originalText).toContain('17:00:00')
    expect(originalText).toContain('GMT+8')
    expect(originalText).not.toContain('09:00')
    expect(originalText).toBe('2026/12/02 GMT+8 17:00:00')
    expect(updatedText).toBe('2026/12/03 GMT+8 18:30:00')
    expect(originalText).not.toBe(original)

    vi.mocked(api.listCampaigns).mockResolvedValueOnce(
      campaignPage([
        campaignRow({ status: 'paused', version: 6, scheduled_at: original }),
      ]),
    )
    const request = mockControlResponse(
      campaignRow({ status: 'running', version: 7, scheduled_at: updated }),
    )
    const wrapper = render()
    await flushPromises()

    const firstRow = () => campaignRows(wrapper)[0]!
    expect(
      firstRow().find('[data-test="campaign-scheduled-at"]').text(),
    ).toBe(originalText)
    expect(firstRow().find('[data-test="resume-hint"]').text()).toContain(
      originalText,
    )

    await wrapper.get('[data-test="resume-campaign"]').trigger('click')
    await flushPromises()

    expect(request).toHaveBeenCalledWith(
      '/api/v1/campaigns/campaign-1/resume',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ scheduled_at: null }),
      },
      { csrf: true, ifMatch: '"6"' },
    )
    expect(
      firstRow().find('[data-test="campaign-scheduled-at"]').text(),
    ).toBe(updatedText)
    expect(wrapper.text()).not.toContain(originalText)
    } finally {
      vi.unstubAllEnvs()
    }
  })

  it('缺少 messages.send 时 paused 行不渲染恢复按钮与提示', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: {
          permissions: ['campaigns.read', 'campaigns.edit'],
          member: { id: 'editor-1', organization_id: null },
        },
      })
    })
    vi.mocked(api.listCampaigns).mockResolvedValueOnce(
      campaignPage([campaignRow({ status: 'paused', version: 3 })]),
    )
    const request = vi.spyOn(api, 'request')
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('Spring campaign')
    expect(wrapper.find('[data-test="resume-campaign"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="resume-hint"]').exists()).toBe(false)
    expect(request).not.toHaveBeenCalled()
  })

  it('scheduled_at 为 null 时不渲染空占位，仅保留通用恢复提示', async () => {
    vi.mocked(api.listCampaigns).mockResolvedValueOnce(
      campaignPage([
        campaignRow({ status: 'paused', version: 3, scheduled_at: null }),
      ]),
    )
    const wrapper = render()
    await flushPromises()

    expect(
      wrapper.find('[data-test="campaign-scheduled-at"]').exists(),
    ).toBe(false)
    const hint = campaignRows(wrapper)[0]!.find('[data-test="resume-hint"]')
    expect(hint.text()).toBe('按原计划时间恢复')
    expect(campaignRows(wrapper)[0]!.text()).not.toContain('null')
  })
})

describe('CampaignView 报告区（F11.03）', () => {
  const counts: CampaignReportView['counts'] = {
    selected: 5, eligible: 4, suppressed: 1, pending: 1,
    queued: 1, submitting: 0, retry_wait: 0,
    accepted: 1, delivered: 2, read: 0, failed: 1, unknown: 1, cancelled: 0,
    delivered_total: 2,
  }

  function reportView(overrides: Partial<CampaignReportView> = {}): CampaignReportView {
    return {
      campaign_id: 'campaign-1',
      campaign_status: 'running',
      scheduled_at: null,
      completed: false,
      counts,
      timeline: [{ kind: 'campaign_dispatch', attempt: 1, status: 'succeeded', job_id: 'job-1', error_code: null, created_at: '2026-11-30T00:00:00Z', updated_at: '2026-11-30T00:00:00Z' }],
      timeline_truncated: false,
      ...overrides,
    }
  }

  function recipient(status: CampaignRecipientReportView['status'], contactId: string): CampaignRecipientReportView {
    return {
      contact_id: contactId,
      status,
      eligibility: 'eligible',
      message_id: null,
      occurred_at: '2026-11-30T00:00:00Z',
      reason_code: null,
      status_updated_at: '2026-11-30T00:00:00Z',
      step: 1,
    }
  }

  function mockReport(view = reportView()) {
    vi.spyOn(api, 'getCampaignReport').mockResolvedValue({ data: view, trace_id: 'report' } as never)
  }

  function mockRecipients(pages: Array<{ data: CampaignRecipientReportView[]; next: string | null }>) {
    let index = 0
    vi.spyOn(api, 'listCampaignRecipients').mockImplementation(async () => {
      const page = pages[Math.min(index, pages.length - 1)]
      index += 1
      return { data: page.data, page: { limit: 50, next_cursor: page.next }, trace_id: 'recipients' } as never
    })
  }

  function buttonIn(wrapper: ReturnType<typeof mount>, label: string) {
    return wrapper.findAll('button').find(item => item.text().trim() === label)
  }

  async function openReport(wrapper: ReturnType<typeof mount>) {
    await flushPromises()
    buttonIn(wrapper, '报告')?.trigger('click')
    await flushPromises()
  }

  it('labels accepted / unknown / completed so none reads as delivered', async () => {
    mockReport()
    mockRecipients([{ data: [recipient('delivered', 'contact-1')], next: null }])
    const wrapper = render()
    await openReport(wrapper)

    expect(wrapper.find('[data-test="count-accepted"]').text()).toContain('非已送达')
    expect(wrapper.find('[data-test="count-unknown"]').text()).toContain('不并入失败')
    expect(wrapper.find('[data-test="report-completed"]').text()).toBe('投递进行中')
    expect(wrapper.text()).not.toContain('全部送达。')
    // delivered_total 是派生值，不作为桶出现
    expect(wrapper.find('[data-test="report-delivered-total"]').text()).toContain('派生值')
    expect(wrapper.findAll('[data-test="count-delivered_total"]')).toHaveLength(0)
  })

  it('never calls a cancelled campaign 投递进行中', async () => {
    mockReport(reportView({ campaign_status: 'cancelled', completed: false }))
    mockRecipients([{ data: [], next: null }])
    const wrapper = render()
    await openReport(wrapper)

    const title = wrapper.find('[data-test="report-completed"]')
    expect(title.text()).not.toContain('投递进行中')
    expect(title.text()).toContain('已取消')
    expect(title.text()).toContain('未完成')
  })

  it('renders an unknown campaign_status with a conservative label instead of crashing', async () => {
    mockReport(reportView({ campaign_status: 'archived' as never, completed: false }))
    mockRecipients([{ data: [], next: null }])
    const wrapper = render()
    await openReport(wrapper)

    const title = wrapper.find('[data-test="report-completed"]')
    expect(title.exists()).toBe(true)
    expect(title.text()).toContain('状态未知')
    expect(title.text()).not.toContain('投递进行中')
    // 报告区其余部分照常渲染，不白屏
    expect(wrapper.find('[data-test="report-delivered-total"]').exists()).toBe(true)
    expect(wrapper.find('.report-groups').exists()).toBe(true)
  })

  it('says paused and not started instead of 投递进行中', async () => {
    mockReport(reportView({ campaign_status: 'paused', completed: false }))
    mockRecipients([{ data: [], next: null }])
    const paused = render()
    await openReport(paused)
    const pausedTitle = paused.find('[data-test="report-completed"]')
    expect(pausedTitle.text()).not.toContain('投递进行中')
    expect(pausedTitle.text()).toContain('已暂停')

    mockReport(reportView({ campaign_status: 'scheduled', completed: false }))
    const scheduled = render()
    await openReport(scheduled)
    const scheduledTitle = scheduled.find('[data-test="report-completed"]')
    expect(scheduledTitle.text()).not.toContain('投递进行中')
    expect(scheduledTitle.text()).toContain('尚未开始')
  })

  it('shows the completed explanation only as workflow completion', async () => {
    mockReport(reportView({ completed: true }))
    mockRecipients([{ data: [], next: null }])
    const wrapper = render()
    await openReport(wrapper)

    expect(wrapper.find('[data-test="report-completed"]').text()).toBe('已完成投递流程（不等于全部送达）')
  })

  it('accumulates recipient pages and reconciles every bucket with the report', async () => {
    mockReport()
    mockRecipients([
      { data: [recipient('delivered', 'contact-1'), recipient('accepted', 'contact-2')], next: 'cursor-2' },
      { data: [recipient('delivered', 'contact-3'), recipient('unknown', 'contact-4')], next: null },
    ])
    const wrapper = render()
    await openReport(wrapper)

    buttonIn(wrapper, '加载更多')?.trigger('click')
    await flushPromises()

    const rows = wrapper.findAll('[data-test="recipient-table"] .el-table__body tr')
    expect(rows).toHaveLength(4)
    expect(api.listCampaignRecipients).toHaveBeenLastCalledWith('campaign-1', {
      status: undefined,
      limit: 50,
      cursor: 'cursor-2',
    })

    const statuses = rows.map(row => row.findAll('td')[1].text())
    expect(statuses.filter(status => status === 'delivered')).toHaveLength(counts.delivered)
    expect(statuses.filter(status => status === 'accepted')).toHaveLength(counts.accepted)
    expect(statuses.filter(status => status === 'unknown')).toHaveLength(counts.unknown)
  })

  it('notes truncated timeline and no-data state', async () => {
    mockReport(reportView({ timeline_truncated: true }))
    mockRecipients([{ data: [], next: null }])
    const wrapper = render()
    await openReport(wrapper)
    expect(wrapper.find('[data-test="report-truncated"]').text()).toContain('只显示最近 50 条')

    const empty = render()
    mockReport(reportView({ counts: { ...counts, selected: 0, eligible: 0, suppressed: 0, pending: 0, queued: 0, accepted: 0, delivered: 0, failed: 0, unknown: 0, delivered_total: 0 }, timeline: [] }))
    mockRecipients([{ data: [], next: null }])
    await openReport(empty)
    expect(empty.find('.report-empty').text()).toContain('该活动暂无报告数据')
  })

  it('surfaces 404/422 instead of empty data', async () => {
    vi.spyOn(api, 'getCampaignReport').mockRejectedValueOnce(
      new ApiError('NOT_FOUND', '活动不存在或跨租户', 404),
    )
    mockRecipients([{ data: [], next: null }])
    const wrapper = render()
    await openReport(wrapper)
    expect(wrapper.find('.report-error').text()).toContain('HTTP 404 · NOT_FOUND')

    mockReport()
    vi.spyOn(api, 'listCampaignRecipients').mockRejectedValueOnce(
      new ApiError('VALIDATION_FAILED', '非法筛选值', 422),
    )
    const second = render()
    await openReport(second)
    expect(second.find('.report-recipients-error').text()).toContain('HTTP 422 · VALIDATION_FAILED')
  })

  it('hides the report entry without campaigns.read', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: { permissions: ['campaigns.edit'], member: { id: 'member-1', organization_id: null } },
      })
    })
    const wrapper = render()
    await flushPromises()

    const spy = vi.spyOn(api, 'getCampaignReport')
    expect(button('报告')).toBeUndefined()
    expect(spy).not.toHaveBeenCalled()
  })
})

describe('CampaignView 排期与媒体（F11.01-C）', () => {
  function rowWithMedia(): CampaignView {
    return {
      ...campaign,
      content_preset_id: contentPreset.id,
      content_preset_version: 1,
      content_preset_snapshot: {
        id: contentPreset.id,
        version: 1,
        name: contentPreset.name,
        body: 'Hello {{first_name}}',
        locale: 'zh-CN',
        variable_keys: ['first_name'],
        media_file_id: 'file-media-1',
      },
    }
  }

  function buttonIn(wrapper: ReturnType<typeof mount>, label: string) {
    return wrapper.findAll('button').find(item => item.text().trim() === label)
  }

  async function openSchedule(wrapper: ReturnType<typeof mount>) {
    await flushPromises()
    await wrapper.find('[data-test="validate-campaign"]').trigger('click')
    await vi.advanceTimersByTimeAsync(1000)
    await flushPromises()
    buttonIn(wrapper, '排期')?.trigger('click')
    await flushPromises()
    wrapper.findComponent({ name: 'ElDatePicker' }).vm.$emit('update:modelValue', '2026-12-02T10:00:00')
    await flushPromises()
  }

  it('shows a read-only media hint for the selected preset snapshot', async () => {
    vi.mocked(api.listCampaigns).mockResolvedValueOnce({
      data: [rowWithMedia()],
      page: { limit: 100, next_cursor: null },
      trace_id: 'campaigns',
    } as never)
    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('[data-test="campaign-media-hint"]').text()).toContain('含媒体附件')
  })

  it('turns 409 PROVIDER_CAPABILITY_UNSUPPORTED on schedule into a plain-language refusal', async () => {
    vi.useFakeTimers()
    vi.spyOn(api, 'scheduleCampaign').mockRejectedValueOnce(
      new ApiError('PROVIDER_CAPABILITY_UNSUPPORTED', 'send_media unsupported', 409),
    )
    const wrapper = render()
    await openSchedule(wrapper)

    wrapper.find('[data-test="confirm-schedule"]').trigger('click')
    await flushPromises()
    await vi.advanceTimersByTimeAsync(100)

    const text = wrapper.find('.schedule-error').text()
    expect(text).toContain('不支持自由格式媒体')
    expect(text).toContain('已审批模板')
    expect(text).toContain('不会自动改成纯文本')
    expect(text).not.toContain('send_media unsupported')
    expect(api.scheduleCampaign).toHaveBeenCalledTimes(1)
  })

  it('schedules with validation_token and If-Match version once validated', async () => {
    vi.useFakeTimers()
    vi.spyOn(api, 'scheduleCampaign').mockResolvedValueOnce({
      data: { ...campaign, status: 'scheduled', version: 2, scheduled_at: '2026-12-02T02:00:00Z' },
      trace_id: 'schedule',
    } as never)
    const wrapper = render()
    await openSchedule(wrapper)
    wrapper.find('[data-test="confirm-schedule"]').trigger('click')
    await flushPromises()

    expect(api.scheduleCampaign).toHaveBeenCalledWith(
      'campaign-1',
      { scheduled_at: '2026-12-02T02:00:00.000Z', validation_token: 'signed-token' },
      1,
    )
  })
})

describe('CampaignView 排期权限（F11.01-C）', () => {
  it('does not render the schedule entry for a member with campaigns.edit but no messages.send', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: {
          permissions: ['campaigns.read', 'campaigns.edit'],
          member: { id: 'member-1', organization_id: null },
        },
      })
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('[data-test="schedule-campaign"]').exists()).toBe(false)
    // 编辑入口仍在，说明只是少了 messages.send 这条判据
    expect(wrapper.find('[data-test="edit-campaign"]').exists()).toBe(true)
  })

  it('renders the schedule entry once messages.send is present', async () => {
    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('[data-test="schedule-campaign"]').exists()).toBe(true)
  })
})

describe('CampaignView 排期抽屉额度预检（AC17.06）', () => {
  function quota(overrides: Partial<QuotaView> = {}): QuotaView {
    return {
      configured: true,
      metric: 'messages',
      limit: 10,
      reserved: 4,
      consumed: 3,
      remaining: 3,
      period_start: '2026-11-01T00:00:00Z',
      ...overrides,
    }
  }

  function btn(wrapper: ReturnType<typeof mount>, label: string) {
    return wrapper.findAll('button').find(item => item.text().trim() === label)
  }

  async function openScheduleDrawer(wrapper: ReturnType<typeof mount>, validate = true) {
    await flushPromises()
    if (validate) {
      await wrapper.find('[data-test="validate-campaign"]').trigger('click')
      await vi.advanceTimersByTimeAsync(1000)
      await flushPromises()
    }
    btn(wrapper, '排期')?.trigger('click')
    await flushPromises()
  }

  function mockValidation(eligible: number) {
    vi.mocked(api.getCampaignValidation).mockResolvedValue({
      data: {
        id: 'validation-1',
        campaign_id: 'campaign-1',
        campaign_version: 1,
        config_hash: 'hash',
        validation_token: 'signed-token',
        expires_at: '2026-11-03T00:15:00Z',
        eligible_count: eligible,
        suppressed_count: 0,
        errors: [],
        campaign,
      },
      trace_id: 'validation',
    } as never)
  }

  it('shows the server limit and remaining without evaluating overrun', async () => {
    vi.useFakeTimers()
    vi.spyOn(api, 'getQuota').mockResolvedValue({ data: quota({ limit: 10, reserved: 4, consumed: 3, remaining: 3 }), trace_id: 'q' } as never)
    mockValidation(1)
    const wrapper = render()
    await openScheduleDrawer(wrapper)

    expect(wrapper.find('[data-test="schedule-quota-limit"]').text()).toBe('10')
    expect(wrapper.find('[data-test="schedule-quota-remaining"]').text()).toBe('3')
    expect(wrapper.find('[data-test="schedule-quota-overrun"]').exists()).toBe(false)
  })

  it('does not fetch quota before the drawer opens', async () => {
    vi.useFakeTimers()
    const spy = vi.spyOn(api, 'getQuota')
    const wrapper = render()
    await flushPromises()
    expect(spy).not.toHaveBeenCalled()
  })

  it('shows 未配置 for limit/remaining when configured=false and never evaluates overrun', async () => {
    vi.useFakeTimers()
    vi.spyOn(api, 'getQuota').mockResolvedValue({
      data: quota({ configured: false, limit: 0, reserved: 0, consumed: 0, remaining: 0 }),
      trace_id: 'q',
    } as never)
    mockValidation(12)
    const wrapper = render()
    await openScheduleDrawer(wrapper)

    expect(wrapper.find('[data-test="schedule-quota-limit"]').text()).toBe('未配置')
    expect(wrapper.find('[data-test="schedule-quota-remaining"]').text()).toBe('未配置')
    expect(wrapper.find('[data-test="schedule-quota-overrun"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="schedule-quota"]').text()).not.toContain('∞')
  })

  it('warns with both numbers when eligible_count exceeds remaining but keeps scheduling enabled', async () => {
    vi.useFakeTimers()
    vi.spyOn(api, 'getQuota').mockResolvedValue({ data: quota({ remaining: 5 }), trace_id: 'q' } as never)
    mockValidation(12)
    const wrapper = render()
    await openScheduleDrawer(wrapper)

    const warning = wrapper.find('[data-test="schedule-quota-overrun"]').text()
    expect(warning).toContain('12')
    expect(warning).toContain('5')
    expect(warning).toContain('上界')
    expect(wrapper.find('[data-test="confirm-schedule"]').attributes('disabled')).toBeUndefined()
  })

  it('shows only the quota and no overrun when there is no matching preflight', async () => {
    vi.useFakeTimers()
    vi.spyOn(api, 'getQuota').mockResolvedValue({ data: quota({ remaining: 5 }), trace_id: 'q' } as never)
    const wrapper = render()
    await openScheduleDrawer(wrapper, false)

    expect(wrapper.find('[data-test="schedule-quota-remaining"]').text()).toBe('5')
    expect(wrapper.find('[data-test="schedule-quota-overrun"]').exists()).toBe(false)
  })

  it('shows a loading state while quota is in flight', async () => {
    vi.useFakeTimers()
    let release!: (value: unknown) => void
    vi.spyOn(api, 'getQuota').mockReturnValue(new Promise(resolve => { release = resolve }) as never)
    mockValidation(1)
    const wrapper = render()
    await openScheduleDrawer(wrapper)

    expect(wrapper.find('[data-test="schedule-quota-loading"]').exists()).toBe(true)
    release({ data: quota(), trace_id: 'q' })
    await flushPromises()
    expect(wrapper.find('[data-test="schedule-quota-loading"]').exists()).toBe(false)
  })

  it('says 额度信息暂不可用 on failure without showing 0 and keeps scheduling enabled', async () => {
    vi.useFakeTimers()
    vi.spyOn(api, 'getQuota').mockRejectedValueOnce(new ApiError('INTERNAL', 'quota down', 500))
    mockValidation(1)
    const wrapper = render()
    await openScheduleDrawer(wrapper)

    expect(wrapper.find('[data-test="schedule-quota-unavailable"]').text()).toContain('额度信息暂不可用')
    expect(wrapper.find('[data-test="schedule-quota-remaining"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="confirm-schedule"]').attributes('disabled')).toBeUndefined()
  })

  it('does not reuse the previous quota after reopening the drawer', async () => {
    vi.useFakeTimers()
    const spy = vi.spyOn(api, 'getQuota').mockResolvedValueOnce({ data: quota({ remaining: 8 }), trace_id: 'q1' } as never)
    mockValidation(1)
    const wrapper = render()
    await openScheduleDrawer(wrapper)
    expect(wrapper.find('[data-test="schedule-quota-remaining"]').text()).toBe('8')

    btn(wrapper, '取消')?.trigger('click')
    await flushPromises()
    spy.mockRejectedValueOnce(new ApiError('INTERNAL', 'quota down', 500))
    btn(wrapper, '排期')?.trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-test="schedule-quota-remaining"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="schedule-quota-unavailable"]').text()).toContain('额度信息暂不可用')
  })

  it('treats missing usage.read as 额度信息暂不可用 and still allows scheduling', async () => {
    vi.useFakeTimers()
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: { permissions: ['campaigns.read', 'campaigns.edit', 'messages.send'], member: { id: 'member-1' } },
      })
    })
    const spy = vi.spyOn(api, 'getQuota')
    mockValidation(1)
    const wrapper = render()
    await openScheduleDrawer(wrapper)

    expect(spy).not.toHaveBeenCalled()
    expect(wrapper.find('[data-test="schedule-quota-unavailable"]').text()).toContain('额度信息暂不可用')
    expect(wrapper.find('[data-test="confirm-schedule"]').attributes('disabled')).toBeUndefined()
  })
})
