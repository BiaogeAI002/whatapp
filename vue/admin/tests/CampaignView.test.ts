import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import {
  api,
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
