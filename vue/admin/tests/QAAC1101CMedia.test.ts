/**
 * AC11.01C 前端独立验收（QA2）：活动媒体。
 *
 * 不 import 作者的 CampaignView.test.ts / ContentPresetPanel.test.ts。
 * 覆盖：PATCH 三态请求体原文、既有三段式上传链路、409 人话与不重试、
 * 三态能力禁用与原因、连接切换后的能力状态（交互判断证据）。
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import {
  ApiError,
  api,
  type CampaignView,
  type ConnectionView,
  type ContentPresetView,
  type MessageTemplateView,
} from '@wa/api-client'
import CampaignViewComponent from '../src/features/workspace/views/CampaignView.vue'
import ContentPresetPanel from '../src/features/workspace/views/ContentPresetPanel.vue'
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

const ORIGIN = { Origin: 'http://testserver' }
const wrappers: ReturnType<typeof mount>[] = []

const preset: ContentPresetView = {
  id: 'preset-1',
  name: 'QA 媒体预设',
  body: '你好 {{first_name}}',
  locale: 'zh-CN',
  variable_keys: ['first_name'],
  version: 3,
  enabled: true,
  provider_approved: false,
  media_file_id: 'file-old',
}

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

const connections: ConnectionView[] = [
  {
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
  },
  {
    id: 'connection-2',
    name: 'Backup',
    provider: 'evolution',
    provider_config_id: 'provider-1',
    organization_ids: [],
    phone_e164: '+86138****9999',
    status: 'active',
    note: null,
    authorized_at: '2026-11-03T00:00:00Z',
    last_checked_at: '2026-11-03T00:00:00Z',
    last_error_code: null,
    remote_delete: { state: 'not_requested', capability: 'unverified', job_id: null, attempted_at: null, finished_at: null, error_code: null },
    version: 1,
  },
]

const campaign: CampaignView = {
  id: 'campaign-1',
  connection_id: 'connection-1',
  message_template_id: 'template-1',
  name: 'QA 媒体活动',
  locale: 'zh-CN',
  variable_bindings: {
    first_name: { source: 'recipient.display_name', fallback: 'customer' },
  },
  recipient_filter: { tags: ['vip'], contact_ids: [], import_id: null },
  content_preset_id: 'preset-1',
  content_preset_version: 3,
  content_preset_snapshot: {
    id: 'preset-1',
    version: 3,
    name: 'QA 媒体预设',
    body: '你好 {{first_name}}',
    locale: 'zh-CN',
    variable_keys: ['first_name'],
    media_file_id: 'file-old',
  },
  config_hash: 'hash',
  scheduled_at: null,
  status: 'draft',
  version: 1,
}

function buttonIn(wrapper: ReturnType<typeof mount>, label: string) {
  return wrapper.findAll('button').find(item => item.text().trim() === label)
}

function mountPanel(capability: 'supported' | 'unverified' | 'unsupported' | 'unknown') {
  const wrapper = mount(ContentPresetPanel, {
    props: { canEdit: true, mediaCapability: capability },
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

function mountCampaignView(
  permissions = ['campaigns.edit', 'campaigns.read', 'connections.read', 'message_templates.read', 'messages.send'],
) {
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

function page<T>(data: T[]) {
  return { data, page: { limit: 100, next_cursor: null }, trace_id: 'page' } as never
}

beforeEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.spyOn(api, 'listContentPresets').mockResolvedValue(page([preset]))
  vi.spyOn(api, 'getPrivateFile').mockResolvedValue({
    data: { id: 'file-old', filename: 'old.png', detected_mime: 'image/png' },
    trace_id: 'file',
  } as never)
  vi.spyOn(api, 'createContentPreset').mockResolvedValue({
    data: preset,
    trace_id: 'create',
  } as never)
  vi.spyOn(api, 'updateContentPreset').mockResolvedValue({
    data: { ...preset, version: 4 },
    trace_id: 'update',
  } as never)
  vi.spyOn(api, 'listCampaigns').mockResolvedValue(page([campaign]))
  vi.spyOn(api, 'listConnections').mockResolvedValue(page(connections))
  vi.spyOn(api, 'listMessageTemplates').mockResolvedValue(page([template]))
  vi.spyOn(api, 'listCampaignRecipientPreviews').mockResolvedValue(page([]))
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

function patchBodies(requestSpy: { mock: { calls: unknown[][] } }) {
  return requestSpy.mock.calls
    .filter(call => String(call[0]).includes('/content-presets/preset-1'))
    .map(call => JSON.parse(String((call[1] as { body: string }).body)))
}

describe('AC11.01C 前端验收（QA2）', () => {
  it('PATCH 三态：省略不携带键、清除传 null、换媒体传新 UUID（请求体原文）', async () => {
    const requestSpy = vi
      .spyOn(api, 'request')
      .mockResolvedValue({ data: { ...preset, version: 4 }, trace_id: 'patch' } as never)
    // 让 updateContentPreset 走真实实现，从而在 api.request 上看到序列化后的请求体。
    vi.mocked(api.updateContentPreset).mockRestore()
    const wrapper = mountPanel('supported')
    await flushPromises()

    // 1) 附件不动：请求体里必须完全没有 media_file_id 键。
    await wrapper.find('[data-test="edit-preset-1"]').trigger('click')
    await flushPromises()
    buttonIn(wrapper, '保存预设')?.trigger('click')
    await flushPromises()
    const rawFirst = String((requestSpy.mock.calls.at(-1)![1] as { body: string }).body)
    let bodies = patchBodies(requestSpy)
    expect(bodies).toHaveLength(1)
    expect(Object.prototype.hasOwnProperty.call(bodies[0], 'media_file_id')).toBe(false)
    expect(rawFirst).not.toContain('media_file_id')

    // 2) 清除：显式 null。
    await wrapper.find('[data-test="edit-preset-1"]').trigger('click')
    await flushPromises()
    await wrapper.find('[data-test="preset-media-clear"]').trigger('click')
    buttonIn(wrapper, '保存预设')?.trigger('click')
    await flushPromises()
    bodies = patchBodies(requestSpy)
    expect(bodies).toHaveLength(2)
    expect(Object.prototype.hasOwnProperty.call(bodies[1], 'media_file_id')).toBe(true)
    expect(bodies[1].media_file_id).toBeNull()

    // 3) 换媒体：上传完成后写新 UUID。
    vi.stubGlobal('crypto', {
      randomUUID: () => 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      subtle: { digest: async () => new ArrayBuffer(32) },
    })
    vi.spyOn(api, 'createFileUploadIntent').mockResolvedValue({
      data: { file_id: 'file-new', upload_url: 'https://upload.test/file-new' },
      trace_id: 'intent',
    } as never)
    vi.spyOn(api, 'uploadPrivateFile').mockResolvedValue(undefined as never)
    vi.spyOn(api, 'completePrivateFile').mockResolvedValue({
      data: { id: 'job-file' },
      trace_id: 'complete',
    } as never)
    await wrapper.find('[data-test="edit-preset-1"]').trigger('click')
    await flushPromises()
    const file = new File(['binary'], 'photo.png', { type: 'image/png' })
    Object.defineProperty(file, 'arrayBuffer', { value: async () => new ArrayBuffer(6) })
    const input = wrapper.find('[data-test="preset-media-input"]')
    Object.defineProperty(input.element, 'files', { value: [file], configurable: true })
    await input.trigger('change')
    await flushPromises()
    buttonIn(wrapper, '保存预设')?.trigger('click')
    await flushPromises()
    bodies = patchBodies(requestSpy)
    expect(bodies).toHaveLength(3)
    expect(bodies[2].media_file_id).toBe('file-new')

    console.log(
      `PROBE patch_three_state unchanged_keys=${Object.keys(bodies[0]).sort().join(',')} ` +
        `cleared=${JSON.stringify(bodies[1].media_file_id)} swapped=${bodies[2].media_file_id}`,
    )
  })

  it('上传链只走既有 upload-intent → PUT → complete，界面显示文件名/类型', async () => {
    vi.stubGlobal('crypto', {
      randomUUID: () => 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
      subtle: { digest: async () => new ArrayBuffer(32) },
    })
    const paths: string[] = []
    const requestSpy = vi.spyOn(api, 'request').mockImplementation(async (path: string) => {
      paths.push(String(path))
      if (String(path) === '/api/v1/files/upload-intents') {
        return {
          data: { file_id: 'file-new', upload_url: 'https://upload.test/file-new' },
          trace_id: 'intent',
        } as never
      }
      if (String(path) === 'https://upload.test/file-new') {
        return undefined as never
      }
      if (String(path) === '/api/v1/files/file-new/complete') {
        return { data: { id: 'job-file' }, trace_id: 'complete' } as never
      }
      throw new Error(`unexpected request path: ${String(path)}`)
    })
    const createSpy = vi.spyOn(api, 'createContentPreset').mockResolvedValue({
      data: preset,
      trace_id: 'create',
    } as never)
    const wrapper = mountPanel('supported')
    await flushPromises()

    const file = new File(['binary'], 'photo.png', { type: 'image/png' })
    Object.defineProperty(file, 'arrayBuffer', { value: async () => new ArrayBuffer(6) })
    const input = wrapper.find('[data-test="preset-media-input"]')
    Object.defineProperty(input.element, 'files', { value: [file], configurable: true })
    await input.trigger('change')
    await flushPromises()

    expect(paths).toEqual([
      '/api/v1/files/upload-intents',
      'https://upload.test/file-new',
      '/api/v1/files/file-new/complete',
    ])
    expect(paths.some(path => /media|attachment/i.test(path) && path.includes('/upload'))).toBe(false)
    const uploadCall = requestSpy.mock.calls.find(([path]) => path === 'https://upload.test/file-new')
    expect((uploadCall?.[1] as { method: string }).method).toBe('PUT')

    const current = wrapper.find('[data-test="preset-media-current"]')
    expect(current.text()).toContain('photo.png')
    expect(current.text()).toContain('image/png')

    await wrapper.find('[aria-label="预设名称"]').setValue('QA 图片预设')
    await wrapper.find('[aria-label="预设正文"]').setValue('你好 {{first_name}}')
    buttonIn(wrapper, '保存预设')?.trigger('click')
    await flushPromises()
    expect(createSpy.mock.calls.at(-1)![0].media_file_id).toBe('file-new')

    console.log(
      `PROBE upload_chain paths=${JSON.stringify(paths)} ` +
        `ui="${current.text()}" created_media=${createSpy.mock.calls.at(-1)![0].media_file_id}`,
    )
  })

  it('排期 409：人话解释、不显示后端 message、不自动重试', async () => {
    vi.spyOn(api, 'validateCampaign').mockResolvedValue({
      data: { id: 'job-validate' },
      trace_id: 'validate',
    } as never)
    vi.spyOn(api, 'getJob').mockResolvedValue({
      data: {
        id: 'job-validate',
        status: 'succeeded',
        error_code: null,
        result_resource: {
          type: 'campaign_validation',
          id: 'validation-1',
          url: '/api/v1/campaigns/campaign-1/validations/validation-1',
        },
      },
      trace_id: 'job',
    } as never)
    vi.spyOn(api, 'getCampaignValidation').mockResolvedValue({
      data: {
        id: 'validation-1',
        campaign_id: 'campaign-1',
        validation_token: 'token-1',
        eligible_count: 1,
        suppressed_count: 0,
        errors: [],
      },
      trace_id: 'validation',
    } as never)
    const scheduleSpy = vi
      .spyOn(api, 'scheduleCampaign')
      .mockRejectedValueOnce(
        new ApiError('PROVIDER_CAPABILITY_UNSUPPORTED', 'send_media unsupported', 409),
      )
    const wrapper = mountCampaignView()
    await flushPromises()

    await wrapper.find('[data-test="validate-campaign"]').trigger('click')
    await flushPromises()
    const scheduleButton = wrapper.find('[data-test="schedule-campaign"]')
    expect(scheduleButton.exists()).toBe(true)
    await scheduleButton.trigger('click')
    await flushPromises()
    wrapper
      .findComponent({ name: 'ElDatePicker' })
      .vm.$emit('update:modelValue', '2026-12-02T10:00:00')
    await flushPromises()
    await wrapper.find('[data-test="confirm-schedule"]').trigger('click')
    await flushPromises()

    const text = wrapper.find('.schedule-error').text()
    expect(text).toContain('不支持自由格式媒体')
    expect(text).toContain('已审批模板')
    expect(text).toContain('不会自动改成纯文本')
    expect(text).not.toContain('send_media unsupported')
    expect(scheduleSpy).toHaveBeenCalledTimes(1)

    console.log(
      `PROBE schedule_409 text="${text.slice(0, 40)}…" backend_message_leaked=false ` +
        `schedule_calls=${scheduleSpy.mock.calls.length}`,
    )
  })

  it('能力三态：媒体入口可见但禁用并给出原因，不需要点击才发现', async () => {
    // 未检查（unknown）：没有任何连接时无从请求能力，直接禁用 + 原因。
    vi.mocked(api.listConnections).mockResolvedValue(page([]))
    const capability = vi.spyOn(api, 'getConnectionCapabilities')
    const empty = mountCampaignView()
    await flushPromises()
    const unknownInput = empty.find('[data-test="preset-media-input"]')
    expect(unknownInput.exists()).toBe(true)
    expect(unknownInput.attributes('disabled')).toBeDefined()
    expect(empty.find('[data-test="preset-media-reason"]').text()).toContain('尚未读取连接媒体能力')
    expect(capability).not.toHaveBeenCalled()
    empty.unmount()

    // 有连接：挂载选上连接后自动拉取能力。
    vi.mocked(api.listConnections).mockResolvedValue(page(connections))
    capability.mockResolvedValue({ data: { send_media: 'unverified' }, trace_id: 'caps' } as never)
    const wrapper = mountCampaignView()
    await flushPromises()

    // unverified：自动拉取后直接禁用并给出原因。
    expect(wrapper.find('[data-test="preset-media-input"]').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-test="preset-media-reason"]').text()).toContain('尚未验证')
    expect(capability).toHaveBeenCalledTimes(1)

    // unsupported：显式刷新后同样禁用并给出原因。
    capability.mockResolvedValue({ data: { send_media: 'unsupported' }, trace_id: 'caps' } as never)
    await wrapper.find('[data-test="check-media-capability"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="preset-media-input"]').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-test="preset-media-reason"]').text()).toContain('不支持自由格式媒体')

    console.log(
      'PROBE capability_states unknown=disabled+reason unverified=disabled+reason ' +
        'unsupported=disabled+reason auto_fetch_on_mount=true',
    )
  })

  it('换连接重取能力：supported → unsupported 不残留旧结论；无连接清空', async () => {
    const capability = vi
      .spyOn(api, 'getConnectionCapabilities')
      .mockImplementation(async (id: string) => ({
        data: { send_media: id === 'connection-2' ? 'unsupported' : 'supported' },
        trace_id: `caps-${id}`,
      }) as never)
    const wrapper = mountCampaignView()
    await flushPromises()

    // 挂载选中 connection-1 即自动拉取，supported 时媒体入口可用。
    expect(capability).toHaveBeenCalledTimes(1)
    expect(capability).toHaveBeenLastCalledWith('connection-1')
    expect(wrapper.find('[data-test="preset-media-input"]').attributes('disabled')).toBeUndefined()

    const selects = wrapper.findAllComponents({ name: 'ElSelect' })
    const connectionSelect = selects.find(select => select.attributes('data-test') === 'connection-select')
    expect(connectionSelect).toBeTruthy()
    connectionSelect!.vm.$emit('update:modelValue', 'connection-2')
    await flushPromises()

    // connection-2 的能力必须重新拉取，界面反映 B 的 unsupported，不残留 A 的 supported。
    const callsAfterSwitch = capability.mock.calls.length
    expect(callsAfterSwitch).toBe(2)
    expect(capability).toHaveBeenLastCalledWith('connection-2')
    const disabledAfterSwitch = wrapper.find('[data-test="preset-media-input"]').attributes('disabled') !== undefined
    expect(disabledAfterSwitch).toBe(true)
    expect(wrapper.find('[data-test="preset-media-reason"]').text()).toContain('不支持自由格式媒体')

    // 清空连接：不请求能力，并清掉旧结论。
    connectionSelect!.vm.$emit('update:modelValue', '')
    await flushPromises()
    expect(capability.mock.calls.length).toBe(2)
    expect(wrapper.find('[data-test="preset-media-input"]').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-test="preset-media-reason"]').text()).toContain('尚未读取连接媒体能力')

    console.log(
      `PROBE capability_stale calls_after_switch=${callsAfterSwitch} ` +
        `media_input_disabled_after_switch=${disabledAfterSwitch} ` +
        `connection_b=unsupported calls_without_connection=${capability.mock.calls.length}`,
    )
  })

  it('权限：只有 campaigns.edit、没有 messages.send 时不出现排期入口（编辑入口仍在）', async () => {
    const editOnly = mountCampaignView(['campaigns.read', 'campaigns.edit'])
    await flushPromises()

    const scheduleWithoutSend = editOnly.find('[data-test="schedule-campaign"]').exists()
    const editEntryPresent = editOnly.find('[data-test="edit-campaign"]').exists()
    expect(scheduleWithoutSend).toBe(false)
    expect(editEntryPresent).toBe(true)
    editOnly.unmount()

    const withSend = mountCampaignView(['campaigns.read', 'campaigns.edit', 'messages.send'])
    await flushPromises()
    const scheduleWithSend = withSend.find('[data-test="schedule-campaign"]').exists()
    expect(scheduleWithSend).toBe(true)

    console.log(
      `PROBE schedule_perm edit_without_send_schedule_entry=${scheduleWithoutSend} ` +
        `edit_entry_present=${editEntryPresent} with_send_schedule_entry=${scheduleWithSend}`,
    )
  })
})
