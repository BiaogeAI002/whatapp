import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessage } from 'element-plus'
import {
  ApiError,
  api,
  type PlatformJobView,
} from '@wa/api-client'
import PlatformJobsView from '../src/features/workspace/views/PlatformJobsView.vue'
import { platformAuthStore } from '../src/features/auth/platformAuthStore'

vi.mock('../src/features/auth/platformAuthStore', async () => {
  const { reactive } = await import('vue')
  return {
    platformAuthStore: reactive({
      status: 'unknown',
      session: undefined,
      initialize: vi.fn(),
    }),
  }
})

const job: PlatformJobView = {
  id: '60000000-0000-4000-8000-000000000099',
  kind: 'template_validation',
  status: 'failed',
  processed: 1,
  succeeded: 0,
  failed: 1,
  resource: {
    type: 'template_version',
    id: '70000000-0000-4000-8000-000000000099',
    url: null,
  },
  result_resource: null,
  error_code: 'PROVIDER_REJECTED',
  created_at: '2026-10-29T10:00:00Z',
  status_url: '/api/v1/platform-jobs/60000000-0000-4000-8000-000000000099',
  version: 2,
  has_retry_child: false,
}

const pendingDomainJob: PlatformJobView = {
  ...job,
  id: '60000000-0000-4000-8000-000000000101',
  kind: 'domain_verification',
  status: 'pending',
  processed: 0,
  failed: 0,
  error_code: null,
  version: 1,
}

const failedDomainJob: PlatformJobView = {
  ...pendingDomainJob,
  id: '60000000-0000-4000-8000-000000000102',
  status: 'failed',
  processed: 1,
  failed: 1,
  error_code: 'DNS_RETRY_EXHAUSTED',
}

const unknownDomainJob: PlatformJobView = {
  ...failedDomainJob,
  id: '60000000-0000-4000-8000-000000000103',
  error_code: 'EXTERNAL_RESULT_UNKNOWN',
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(PlatformJobsView, {
    attachTo: document.body,
    global: {
      plugins: [ElementPlus],
      stubs: {
        PlatformAuthPanel: {
          template: '<button data-test="platform-login">平台登录</button>',
        },
      },
    },
  })
  wrappers.push(wrapper)
  return wrapper
}

function authenticate(permissions = ['platform.jobs.read']) {
  Object.assign(platformAuthStore, {
    status: 'authenticated',
    session: {
      platform_member_id: '50000000-0000-4000-8000-000000000001',
      display_name: '平台运维',
      permissions,
      authz_version: 1,
      expires_at: '2026-10-30T10:00:00Z',
    },
  })
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(platformAuthStore, {
    status: 'authenticated',
    session: undefined,
  })
  authenticate()
  vi.spyOn(api, 'listPlatformJobs').mockResolvedValue({
    data: [job],
    page: { limit: 20, next_cursor: null },
    trace_id: 'platform-job-list',
  })
  vi.spyOn(api, 'getPlatformJob').mockResolvedValue({
    data: job,
    trace_id: 'platform-job-detail',
  })
  vi.spyOn(api, 'cancelPlatformJob').mockResolvedValue({
    data: {
      ...pendingDomainJob,
      status: 'cancelled',
      processed: 1,
      failed: 1,
      cancel_requested_at: '2026-11-02T10:01:00Z',
      version: 2,
    },
    trace_id: 'platform-job-cancel',
  })
  vi.spyOn(api, 'retryPlatformJob').mockResolvedValue({
    data: {
      ...failedDomainJob,
      id: '60000000-0000-4000-8000-000000000202',
      status: 'pending',
      processed: 0,
      failed: 0,
      error_code: null,
      retry_of_job_id: failedDomainJob.id,
      version: 1,
    },
    trace_id: 'platform-job-retry',
  })
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('PlatformJobsView', () => {
  it('renders P-only platform jobs without mutation controls', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listPlatformJobs).toHaveBeenCalledWith({ limit: 20 })
    expect(wrapper.text()).toContain('F21.02-H1C ·')
    expect(wrapper.text()).toContain('template_validation')
    expect(wrapper.text()).toContain('PROVIDER_REJECTED')
    expect(wrapper.text()).toContain(job.id)
    expect(wrapper.text()).toContain('不提供通用创建或删除')
    expect(wrapper.text()).toContain('域名验证由独立 worker 执行真实 DNS TXT 查询')
    const labels = wrapper.findAll('button').map(button => button.text())
    expect(labels).not.toEqual(
      expect.arrayContaining(['新建任务', '取消任务', '重试任务', '删除']),
    )
  })

  it('requires a platform P session and never falls back to M jobs', async () => {
    Object.assign(platformAuthStore, {
      status: 'unauthenticated',
      session: undefined,
    })
    const wrapper = render()
    await flushPromises()

    expect(api.listPlatformJobs).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('请先建立平台 P 会话')
    expect(wrapper.text()).toContain('平台登录')
    expect(wrapper.text()).not.toContain('template_validation')
  })

  it('keeps the page empty without platform.jobs.read', async () => {
    authenticate([])
    const wrapper = render()
    await flushPromises()

    expect(api.listPlatformJobs).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('缺少 platform.jobs.read 权限')
    expect(wrapper.text()).not.toContain('template_validation')
  })

  it('sends exact filters and resumes with the bound cursor', async () => {
    const wrapper = render()
    await flushPromises()
    vi.mocked(api.listPlatformJobs).mockResolvedValueOnce({
      data: [job],
      page: { limit: 20, next_cursor: 'platform-job-next' },
      trace_id: 'platform-job-page-1',
    })

    wrapper.findComponent({ name: 'ElSelect' }).vm.$emit(
      'update:modelValue',
      'failed',
    )
    await wrapper.find('[aria-label="平台任务类型"]').setValue(
      'template_validation',
    )
    wrapper.findComponent({ name: 'ElDatePicker' }).vm.$emit(
      'update:modelValue',
      ['2026-10-01T00:00:00Z', '2026-10-31T23:59:59Z'],
    )
    await wrapper.findAll('button').find(button => button.text() === '查询')!.trigger('click')
    await flushPromises()

    expect(api.listPlatformJobs).toHaveBeenLastCalledWith({
      status: 'failed',
      kind: 'template_validation',
      from: '2026-10-01T00:00:00Z',
      to: '2026-10-31T23:59:59Z',
      limit: 20,
    })

    vi.mocked(api.listPlatformJobs).mockResolvedValueOnce({
      data: [job],
      page: { limit: 20, next_cursor: null },
      trace_id: 'platform-job-page-2',
    })
    await wrapper.findAll('button').find(button => button.text() === '下一页')!.trigger('click')
    await flushPromises()
    expect(api.listPlatformJobs).toHaveBeenLastCalledWith({
      status: 'failed',
      kind: 'template_validation',
      from: '2026-10-01T00:00:00Z',
      to: '2026-10-31T23:59:59Z',
      limit: 20,
      cursor: 'platform-job-next',
    })
  })

  it('loads detail on demand and keeps null resource URL non-clickable', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '详情')!.trigger('click')
    await flushPromises()

    expect(api.getPlatformJob).toHaveBeenCalledWith(job.id)
    expect(wrapper.text()).toContain('PROVIDER_REJECTED')
    expect(wrapper.text()).toContain('template_version')
    expect(
      wrapper.findAll('button, a').map(node => node.text()),
    ).not.toContain('打开资源')
  })

  it('shows backend trace errors without demo fallback', async () => {
    vi.mocked(api.listPlatformJobs).mockRejectedValueOnce(
      new ApiError(
        'FORBIDDEN',
        '权限不足',
        403,
        undefined,
        'trace-platform-jobs-denied',
      ),
    )
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain(
      'HTTP 403 · FORBIDDEN · 权限不足 · trace_id=trace-platform-jobs-denied',
    )
    expect(wrapper.text()).not.toContain('template_validation')
  })

  it('shows only domain cancel/retry actions allowed by permission and state', async () => {
    authenticate([
      'platform.jobs.read',
      'platform.jobs.cancel',
      'platform.jobs.retry',
    ])
    vi.mocked(api.listPlatformJobs).mockResolvedValueOnce({
      data: [pendingDomainJob, failedDomainJob, unknownDomainJob],
      page: { limit: 20, next_cursor: null },
      trace_id: 'platform-domain-actions',
    })
    const wrapper = render()
    await flushPromises()

    const labels = wrapper.findAll('button').map(button => button.text())
    expect(labels).toContain('取消任务')
    expect(labels).toContain('重试任务')
    expect(labels).not.toContain('新建任务')
    expect(labels).not.toContain('删除')
    expect(
      wrapper.findAll('tr').filter(row => row.text().includes(unknownDomainJob.id))[0]
        ?.findAll('button')
        .map(button => button.text()),
    ).not.toContain('重试任务')
  })

  it('cancels a domain Job after confirmation and refreshes from response', async () => {
    authenticate([
      'platform.jobs.read',
      'platform.jobs.cancel',
      'platform.jobs.retry',
    ])
    vi.mocked(api.listPlatformJobs).mockResolvedValueOnce({
      data: [pendingDomainJob],
      page: { limit: 20, next_cursor: null },
      trace_id: 'platform-domain-cancel',
    })
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '取消任务')!.trigger('click')
    expect(wrapper.text()).toContain('pending/retrying 会立即取消')
    await wrapper.findAll('button').find(button => button.text() === '确认取消')!.trigger('click')
    await flushPromises()

    expect(api.cancelPlatformJob).toHaveBeenCalledWith(pendingDomainJob.id, 1)
    expect(wrapper.text()).toContain('cancelled')
    expect(wrapper.text()).toContain('取消请求时间')
  })

  it('retries only DNS_RETRY_EXHAUSTED and reuses one idempotency key', async () => {
    authenticate([
      'platform.jobs.read',
      'platform.jobs.cancel',
      'platform.jobs.retry',
    ])
    vi.mocked(api.listPlatformJobs).mockResolvedValueOnce({
      data: [failedDomainJob],
      page: { limit: 20, next_cursor: null },
      trace_id: 'platform-domain-retry',
    })
    const wrapper = render()
    await flushPromises()

    vi.mocked(api.listPlatformJobs).mockResolvedValueOnce({
      data: [
        failedDomainJob,
        {
          ...failedDomainJob,
          id: '60000000-0000-4000-8000-000000000202',
          status: 'pending',
          processed: 0,
          failed: 0,
          error_code: null,
          retry_of_job_id: failedDomainJob.id,
          version: 1,
        },
      ],
      page: { limit: 20, next_cursor: null },
      trace_id: 'platform-domain-retry-list',
    })
    await wrapper.findAll('button').find(button => button.text() === '重试任务')!.trigger('click')
    expect(wrapper.text()).toContain('DNS_RETRY_EXHAUSTED')
    const success = vi.spyOn(ElMessage, 'success')
    await wrapper.findAll('button').find(button => button.text() === '确认重试')!.trigger('click')
    await flushPromises()

    expect(api.retryPlatformJob).toHaveBeenCalledWith(
      failedDomainJob.id,
      1,
      expect.any(String),
    )
    expect(vi.mocked(api.retryPlatformJob).mock.calls[0]?.[2]).toHaveLength(36)
    expect(success).toHaveBeenCalledWith(
      expect.stringContaining('已创建重试任务'),
    )
    const sourceRow = wrapper.findAll('tr').find(row => row.text().includes(failedDomainJob.id))
    expect(sourceRow?.findAll('button').map(button => button.text())).not.toContain(
      '重试任务',
    )
  })

  it('shows cancellation conflicts inside the open confirmation dialog', async () => {
    authenticate([
      'platform.jobs.read',
      'platform.jobs.cancel',
    ])
    vi.mocked(api.listPlatformJobs).mockResolvedValueOnce({
      data: [pendingDomainJob],
      page: { limit: 20, next_cursor: null },
      trace_id: 'platform-domain-cancel-conflict',
    })
    vi.mocked(api.cancelPlatformJob).mockRejectedValueOnce(
      new ApiError(
        'VERSION_CONFLICT',
        '平台任务版本已变化',
        409,
        undefined,
        'trace-platform-cancel-stale',
      ),
    )
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button')
      .find(button => button.text() === '取消任务')!
      .trigger('click')
    await wrapper.findAll('button')
      .find(button => button.text() === '确认取消')!
      .trigger('click')
    await flushPromises()

    expect(
      document.body.querySelector(
        '[data-test="platform-cancel-dialog-error"]',
      )?.textContent,
    ).toContain('平台任务版本已变化')
  })

  it('shows retry conflicts inside the open confirmation dialog', async () => {
    authenticate([
      'platform.jobs.read',
      'platform.jobs.retry',
    ])
    vi.mocked(api.listPlatformJobs).mockResolvedValueOnce({
      data: [failedDomainJob],
      page: { limit: 20, next_cursor: null },
      trace_id: 'platform-domain-retry-conflict',
    })
    vi.mocked(api.retryPlatformJob).mockRejectedValueOnce(
      new ApiError(
        'VERSION_CONFLICT',
        '源任务版本已变化',
        409,
        undefined,
        'trace-platform-retry-stale',
      ),
    )
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button')
      .find(button => button.text() === '重试任务')!
      .trigger('click')
    await wrapper.findAll('button')
      .find(button => button.text() === '确认重试')!
      .trigger('click')
    await flushPromises()

    expect(
      document.body.querySelector(
        '[data-test="platform-retry-dialog-error"]',
      )?.textContent,
    ).toContain('源任务版本已变化')
  })

  it('uses server retry-child state after a filtered reload', async () => {
    authenticate([
      'platform.jobs.read',
      'platform.jobs.cancel',
      'platform.jobs.retry',
    ])
    vi.mocked(api.listPlatformJobs).mockResolvedValueOnce({
      data: [{ ...failedDomainJob, has_retry_child: true }],
      page: { limit: 20, next_cursor: null },
      trace_id: 'platform-domain-retried-source',
    })
    const wrapper = render()
    await flushPromises()

    const sourceRow = wrapper
      .findAll('tr')
      .find(row => row.text().includes(failedDomainJob.id))
    expect(sourceRow?.findAll('button').map(button => button.text())).toEqual([
      '详情',
    ])
  })
})
