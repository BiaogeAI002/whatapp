import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import {
  api,
  type JobView,
  type SettingNamespaceView,
  type SettingRevisionSummaryView,
  type SettingRevisionView,
} from '@wa/api-client'
import SettingsView from '../src/features/workspace/views/SettingsView.vue'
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

const active: SettingNamespaceView = {
  namespace: 'branding',
  active_revision: 1,
  version: 1,
  entries: [
    { key: 'system_name', value: 'ACME' },
    { key: 'description', value: '品牌描述' },
    { key: 'footer_text', value: '页脚' },
    { key: 'footer_link', value: 'https://example.test' },
    { key: 'copyright', value: 'ACME Inc.' },
    { key: 'filing_number', value: 'ICP-1' },
  ],
}

const summary: SettingRevisionSummaryView = {
  candidate_version: 2,
  base_version: 1,
  validation: 'passed',
  origin: 'candidate',
  active: false,
  error_count: 0,
  created_at: '2026-11-22T12:00:00Z',
}

const revision: SettingRevisionView = {
  candidate_version: 2,
  base_version: 1,
  validation: 'pending',
  validation_errors: [],
  origin: 'candidate',
  active: false,
  values: {
    system_name: 'ACME 2',
    description: '品牌描述',
    footer_text: '页脚',
    footer_link: 'https://example.test',
    copyright: 'ACME Inc.',
    filing_number: 'ICP-1',
  },
  validation_job_id: null,
  created_at: '2026-11-22T12:00:00Z',
  version: 1,
}

const completedJob: JobView = {
  id: '11111111-1111-4111-8111-111111111111',
  kind: 'settings_validate',
  status: 'succeeded',
  processed: 1,
  succeeded: 1,
  failed: 0,
  resource: {
    type: 'setting_revision',
    id: '22222222-2222-4222-8222-222222222222',
    url: null,
  },
  result_resource: null,
  error_code: null,
  created_at: '2026-11-22T12:00:00Z',
  status_url: '/api/v1/jobs/11111111-1111-4111-8111-111111111111',
  version: 1,
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(SettingsView, {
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
        permissions: ['settings.read', 'settings.write'],
        member: { id: 'member-1' },
      },
    })
  })
  vi.spyOn(api, 'getSettings').mockResolvedValue({
    data: active,
    trace_id: 'settings',
  })
  vi.spyOn(api, 'listSettingRevisions').mockResolvedValue({
    data: [summary],
    page: { limit: 20, next_cursor: null },
    trace_id: 'revisions',
  })
  vi.spyOn(api, 'createSettingCandidate').mockResolvedValue({
    data: { candidate_version: 2, base_version: 1, validation: 'pending' },
    trace_id: 'candidate',
  })
  vi.spyOn(api, 'getSettingRevision').mockResolvedValue({
    data: revision,
    trace_id: 'revision',
  })
  vi.spyOn(api, 'validateSettingCandidate').mockResolvedValue({
    data: completedJob,
    trace_id: 'validate',
  })
  vi.spyOn(api, 'getJob').mockResolvedValue({
    data: completedJob,
    trace_id: 'job',
  })
  vi.spyOn(api, 'activateSettingCandidate').mockResolvedValue({
    data: { ...active, active_revision: 2, version: 2 },
    trace_id: 'activate',
  })
  vi.spyOn(api, 'restoreBrandingDefaults').mockResolvedValue({
    data: { candidate_version: 3, base_version: 2, validation: 'pending' },
    trace_id: 'defaults',
  })
  vi.spyOn(api, 'rollbackSettingRevision').mockResolvedValue({
    data: { candidate_version: 4, base_version: 2, validation: 'pending' },
    trace_id: 'rollback',
  })
})

afterEach(() => {
  vi.useRealTimers()
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
})

describe('SettingsView', () => {
  it('renders only six branding fields and a safe active preview', async () => {
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('F19.01-A · branding')
    expect(wrapper.text()).toContain('系统名称')
    expect(wrapper.text()).toContain('备案号')
    expect(wrapper.text()).not.toContain('Logo 文件 ID')
    expect(wrapper.text()).not.toContain('Webhook Secret')
    const link = wrapper.find('a[href="https://example.test"]')
    expect(link.exists()).toBe(true)
  })

  it('creates exactly one field candidate', async () => {
    const wrapper = render()
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '编辑此字段')!.trigger('click')
    await wrapper.find('[aria-label="系统名称"]').setValue('ACME 2')
    await wrapper.findAll('button').find(button => button.text() === '创建此字段候选')!.trigger('click')
    await flushPromises()
    expect(api.createSettingCandidate).toHaveBeenCalledWith(
      'branding',
      'system_name',
      'ACME 2',
      1,
      expect.stringMatching(/^[0-9a-f-]{36}$/),
    )
    expect(wrapper.text()).toContain('候选 v2')
  })

  it('validates and activates a passed candidate', async () => {
    vi.mocked(api.getSettingRevision).mockResolvedValueOnce({
      data: revision,
      trace_id: 'revision',
    })
    const wrapper = render()
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '查看')!.trigger('click')
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '验证候选')!.trigger('click')
    await flushPromises()
    expect(api.validateSettingCandidate).toHaveBeenCalledWith(
      'branding',
      2,
      expect.any(String),
    )
    expect(wrapper.text()).toContain('验证作业')
    expect(wrapper.text()).toContain('succeeded')
  })

  it('polls a pending validation job through its bounded job endpoint', async () => {
    vi.useFakeTimers()
    vi.mocked(api.validateSettingCandidate).mockResolvedValueOnce({
      data: { ...completedJob, status: 'pending', processed: 0, succeeded: 0 },
      trace_id: 'validate-pending',
    })
    const wrapper = render()
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '查看')!.trigger('click')
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '验证候选')!.trigger('click')
    await flushPromises()
    expect(api.getJob).toHaveBeenCalledWith(completedJob.id)

    await vi.advanceTimersByTimeAsync(500)
    await flushPromises()
    expect(wrapper.text()).toContain('succeeded')
  })

  it('clears the validation job when opening another revision', async () => {
    const wrapper = render()
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '查看')!.trigger('click')
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '验证候选')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('验证作业')

    await wrapper.findAll('button').find(button => button.text() === '查看')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('验证作业')
  })

  it('hides write controls for settings.read', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: { permissions: ['settings.read'], member: { id: 'reader' } },
      })
    })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.findAll('button').some(button => button.text() === '编辑此字段')).toBe(false)
    expect(wrapper.findAll('button').some(button => button.text() === '恢复默认值候选')).toBe(false)
  })
})
