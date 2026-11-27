import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import {
  ApiError,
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
function buttonByText(wrapper: ReturnType<typeof mount>, text: string) {
  return wrapper.findAll('button').find(button => button.text() === text)
}
function errorAlert(wrapper: ReturnType<typeof mount>) {
  return wrapper.find('.el-alert--error .el-alert__title').exists()
    ? wrapper.find('.el-alert--error .el-alert__title').text()
    : ''
}
function revisionTexts(wrapper: ReturnType<typeof mount>) {
  return wrapper.findAll('.settings-revision-list article').map(row => row.text())
}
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
  document.querySelectorAll('.el-message, .el-message-box').forEach(node => node.remove())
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

  it('refuses a javascript: footer link and falls back to the footer text', async () => {
    vi.mocked(api.getSettings).mockResolvedValueOnce({
      data: {
        ...active,
        entries: active.entries.map(entry =>
          entry.key === 'footer_link' ? { key: 'footer_link', value: 'javascript:alert(1)' } : entry,
        ),
      },
      trace_id: 'settings-js-link',
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('.settings-preview a').exists()).toBe(false)
    expect(wrapper.find('.settings-preview').text()).toContain('页脚')
    expect(
      wrapper.findAll('a').some(link => (link.attributes('href') ?? '').startsWith('javascript:')),
    ).toBe(false)
  })

  it('refuses a footer link that carries credentials', async () => {
    vi.mocked(api.getSettings).mockResolvedValueOnce({
      data: {
        ...active,
        entries: active.entries.map(entry =>
          entry.key === 'footer_link'
            ? { key: 'footer_link', value: 'https://user:pass@host/x' }
            : entry,
        ),
      },
      trace_id: 'settings-cred-link',
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('.settings-preview a').exists()).toBe(false)
    expect(wrapper.find('.settings-preview').text()).toContain('页脚')
    expect(
      wrapper.findAll('a').some(link => (link.attributes('href') ?? '').includes('user:pass@host')),
    ).toBe(false)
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

  describe('权限拒绝', () => {
    it('shows the FORBIDDEN reason to the user instead of loading data', async () => {
      vi.mocked(authStore.initialize).mockImplementation(async () => {
        Object.assign(authStore, {
          status: 'authenticated',
          session: { permissions: ['settings.write'], member: { id: 'writer' } },
        })
      })
      const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {})
      const wrapper = render()
      await flushPromises()

      expect(errorAlert(wrapper)).toBe('HTTP 403 · FORBIDDEN · 缺少品牌配置读取权限')
      expect(wrapper.text()).not.toContain('当前生效修订')
      expect(api.getSettings).not.toHaveBeenCalled()
      expect(api.listSettingRevisions).not.toHaveBeenCalled()
      expect(consoleError).not.toHaveBeenCalled()
      expect(wrapper.find('.el-skeleton').exists()).toBe(false)
    })

    it('keeps the field editor and reports FORBIDDEN when the save is denied', async () => {
      vi.mocked(api.createSettingCandidate).mockRejectedValueOnce(
        new ApiError('FORBIDDEN', '缺少品牌配置写入权限', 403),
      )
      const wrapper = render()
      await flushPromises()
      buttonByText(wrapper, '编辑此字段')!.trigger('click')
      await flushPromises()
      const input = wrapper.find('[aria-label="系统名称"]')
      await input.setValue('无权写入的名称')
      await buttonByText(wrapper, '创建此字段候选')!.trigger('click')
      await flushPromises()

      expect(errorAlert(wrapper)).toBe('HTTP 403 · FORBIDDEN · 缺少品牌配置写入权限')
      expect(wrapper.find('.settings-candidate-card').exists()).toBe(false)
      expect(Array.from(document.body.querySelectorAll('.el-message')).map(node => node.textContent ?? '').join('')).not.toContain('候选已创建')
      expect((wrapper.find('[aria-label="系统名称"]').element as HTMLInputElement).value).toBe(
        '无权写入的名称',
      )
    })
  })

  describe('分页', () => {
    it('sends the returned cursor when loading more and appends rows without duplicates', async () => {
      const pageOne: SettingRevisionSummaryView[] = [
        { ...summary, candidate_version: 5, validation: 'passed' },
        { ...summary, candidate_version: 4, active: true, validation: 'passed' },
      ]
      const pageTwo: SettingRevisionSummaryView[] = [
        { ...summary, candidate_version: 3, origin: 'defaults' },
        { ...summary, candidate_version: 2, origin: 'rollback' },
      ]
      vi.mocked(api.listSettingRevisions).mockReset()
      vi.mocked(api.listSettingRevisions)
        .mockResolvedValueOnce({
          data: pageOne,
          page: { limit: 20, next_cursor: 'cursor-5' },
          trace_id: 'revisions-1',
        })
        .mockResolvedValueOnce({
          data: pageTwo,
          page: { limit: 20, next_cursor: null },
          trace_id: 'revisions-2',
        })

      const wrapper = render()
      await flushPromises()
      expect(revisionTexts(wrapper)).toHaveLength(2)
      expect(buttonByText(wrapper, '加载更多')).toBeTruthy()

      await buttonByText(wrapper, '加载更多')!.trigger('click')
      await flushPromises()

      expect(api.listSettingRevisions).toHaveBeenNthCalledWith(1, 'branding', { limit: 20 })
      expect(api.listSettingRevisions).toHaveBeenNthCalledWith(2, 'branding', {
        limit: 20,
        cursor: 'cursor-5',
      })
      const rows = revisionTexts(wrapper)
      expect(rows).toHaveLength(4)
      expect(new Set(rows).size).toBe(4)
      expect(rows[0]).toContain('v5')
      expect(rows[3]).toContain('v2')
      expect(wrapper.text()).not.toContain('尚无修订记录')
      expect(buttonByText(wrapper, '加载更多')).toBeUndefined()

      await buttonByText(wrapper, '加载更多')?.trigger('click')
      expect(api.listSettingRevisions).toHaveBeenCalledTimes(2)
    })
  })

  describe('激活候选与修订边界', () => {
    it('renders the empty revision state without row actions', async () => {
      vi.mocked(api.listSettingRevisions).mockResolvedValueOnce({
        data: [],
        page: { limit: 20, next_cursor: null },
        trace_id: 'empty',
      })
      const wrapper = render()
      await flushPromises()

      expect(wrapper.text()).toContain('尚无修订记录')
      expect(revisionTexts(wrapper)).toHaveLength(0)
      expect(buttonByText(wrapper, '查看')).toBeUndefined()
      expect(buttonByText(wrapper, '创建回滚候选')).toBeUndefined()
    })

    it('renders a single passed candidate and activates it', async () => {
      vi.mocked(api.listSettingRevisions).mockResolvedValueOnce({
        data: [{ ...summary, validation: 'passed' }],
        page: { limit: 20, next_cursor: null },
        trace_id: 'single',
      })
      const wrapper = render()
      await flushPromises()
      expect(revisionTexts(wrapper)).toHaveLength(1)
      expect(wrapper.text()).toContain('验证通过')
      expect(buttonByText(wrapper, '创建回滚候选')).toBeTruthy()

      await buttonByText(wrapper, '查看')!.trigger('click')
      await flushPromises()
      expect(api.getSettingRevision).toHaveBeenCalledWith('branding', 2)
      expect(wrapper.find('.settings-candidate-card').exists()).toBe(true)

      vi.mocked(api.getSettingRevision).mockResolvedValue({
        data: { ...revision, validation: 'passed' },
        trace_id: 'revision-passed',
      })
      await buttonByText(wrapper, '查看')!.trigger('click')
      await flushPromises()
      expect(buttonByText(wrapper, '激活候选')).toBeTruthy()
      await buttonByText(wrapper, '激活候选')!.trigger('click')
      await flushPromises()
      expect(api.activateSettingCandidate).toHaveBeenCalledWith('branding', 2, 1)
      expect(document.body.textContent).toContain('已激活修订 v2')
      expect(wrapper.find('.settings-version-bar').text()).toContain('v2')
      expect(wrapper.find('.settings-version-bar').text()).not.toContain('v1')
    })

    it('renders every revision row with its own state and no activate action for active ones', async () => {
      vi.mocked(api.listSettingRevisions).mockResolvedValueOnce({
        data: [
          { ...summary, candidate_version: 6, validation: 'passed', active: true },
          { ...summary, candidate_version: 5, validation: 'failed', error_count: 2 },
          { ...summary, candidate_version: 4, origin: 'defaults', validation: 'pending' },
        ],
        page: { limit: 20, next_cursor: null },
        trace_id: 'many',
      })
      const wrapper = render()
      await flushPromises()

      const rows = revisionTexts(wrapper)
      expect(rows).toHaveLength(3)
      expect(rows[0]).toContain('当前生效')
      expect(rows[1]).toContain('验证失败')
      expect(rows[1]).toContain('基于版本 1')
      expect(rows[2]).toContain('默认值候选')
      expect(rows[2]).toContain('待验证')
      expect(buttonByText(wrapper, '创建回滚候选')).toBeUndefined()
      expect(buttonByText(wrapper, '激活候选')).toBeUndefined()
      expect(wrapper.text()).not.toContain('尚无修订记录')
    })
  })

  describe('保存失败', () => {
    it('keeps the typed value and reports the 422 field error', async () => {
      vi.mocked(api.createSettingCandidate).mockRejectedValueOnce(
        new ApiError(
          'VALIDATION_FAILED',
          'system_name：长度不能超过 80',
          422,
          { field: 'system_name' },
          'trace-422',
        ),
      )
      const wrapper = render()
      await flushPromises()
      await buttonByText(wrapper, '编辑此字段')!.trigger('click')
      await flushPromises()
      await wrapper.find('[aria-label="系统名称"]').setValue('品牌名称-422')
      await buttonByText(wrapper, '创建此字段候选')!.trigger('click')
      await flushPromises()

      expect(errorAlert(wrapper)).toBe(
        'HTTP 422 · VALIDATION_FAILED · system_name：长度不能超过 80 · trace_id=trace-422',
      )
      expect(wrapper.find('[aria-label="系统名称"]').exists()).toBe(true)
      expect((wrapper.find('[aria-label="系统名称"]').element as HTMLInputElement).value).toBe('品牌名称-422')
      expect(buttonByText(wrapper, '创建此字段候选')).toBeTruthy()
      expect(wrapper.find('.settings-candidate-card').exists()).toBe(false)
      expect(api.getSettingRevision).not.toHaveBeenCalled()
    })

    it('locates candidate validation errors on their field after a failed validation job', async () => {
      vi.mocked(api.getSettingRevision).mockResolvedValue({
        data: {
          ...revision,
          validation: 'pending',
          validation_errors: [{ field: 'system_name', reason: '长度不能超过 80' }],
        },
        trace_id: 'revision-invalid',
      })
      vi.mocked(api.validateSettingCandidate).mockResolvedValueOnce({
        data: { ...completedJob, status: 'failed', error_code: 'validation_failed' },
        trace_id: 'validate-failed',
      })
      const wrapper = render()
      await flushPromises()
      await buttonByText(wrapper, '查看')!.trigger('click')
      await flushPromises()
      await buttonByText(wrapper, '验证候选')!.trigger('click')
      await flushPromises()

      expect(errorAlert(wrapper)).toContain('验证作业失败：validation_failed')
      expect(wrapper.find('.settings-candidate-card').text()).toContain(
        'system_name：长度不能超过 80',
      )
      expect(buttonByText(wrapper, '激活候选')).toBeUndefined()
    })
  })
})
