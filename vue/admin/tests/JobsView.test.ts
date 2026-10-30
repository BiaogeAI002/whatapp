import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api, type JobView } from '@wa/api-client'
import JobsView from '../src/features/workspace/views/JobsView.vue'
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

const job: JobView = {
  id: '60000000-0000-4000-8000-000000000001',
  kind: 'member_invitation',
  status: 'succeeded',
  processed: 1,
  succeeded: 1,
  failed: 0,
  resource: {
    type: 'invitation',
    id: '70000000-0000-4000-8000-000000000001',
    url: '/api/v1/members/invitations/70000000-0000-4000-8000-000000000001',
  },
  result_resource: null,
  error_code: null,
  created_at: '2026-10-21T10:00:00Z',
  status_url: '/api/v1/jobs/60000000-0000-4000-8000-000000000001',
  version: 1,
  retry_of_job_id: null,
}
const pendingJob: JobView = {
  ...job,
  id: '60000000-0000-4000-8000-000000000002',
  kind: 'file_scan',
  status: 'pending',
  processed: 0,
  succeeded: 0,
  resource: {
    type: 'file',
    id: '70000000-0000-4000-8000-000000000002',
    url: '/api/v1/files/70000000-0000-4000-8000-000000000002',
  },
  status_url: '/api/v1/jobs/60000000-0000-4000-8000-000000000002',
  retry_of_job_id: null,
}
const failedJob: JobView = {
  ...job,
  id: '60000000-0000-4000-8000-000000000003',
  kind: 'file_scan',
  status: 'failed',
  processed: 1,
  succeeded: 0,
  failed: 1,
  error_code: 'FILE_SCAN_UNAVAILABLE',
  resource: {
    type: 'file',
    id: '70000000-0000-4000-8000-000000000003',
    url: '/api/v1/files/70000000-0000-4000-8000-000000000003',
  },
  status_url: '/api/v1/jobs/60000000-0000-4000-8000-000000000003',
}
const retryChild: JobView = {
  ...pendingJob,
  id: '60000000-0000-4000-8000-000000000004',
  retry_of_job_id: failedJob.id,
  status_url: '/api/v1/jobs/60000000-0000-4000-8000-000000000004',
}
const runningJob: JobView = {
  ...pendingJob,
  id: '60000000-0000-4000-8000-000000000005',
  kind: 'contact_import_apply',
  status: 'running',
  resource: {
    type: 'contact_import',
    id: '70000000-0000-4000-8000-000000000005',
    url: '/api/v1/contact-imports/70000000-0000-4000-8000-000000000005',
  },
  status_url: '/api/v1/jobs/60000000-0000-4000-8000-000000000005',
  cancel_requested_at: null,
}
const retryingJob: JobView = {
  ...runningJob,
  id: '60000000-0000-4000-8000-000000000006',
  status: 'retrying',
  status_url: '/api/v1/jobs/60000000-0000-4000-8000-000000000006',
}
const externalRunningJob: JobView = {
  ...runningJob,
  id: '60000000-0000-4000-8000-000000000007',
  kind: 'connection_check',
  resource: { type: 'connection', id: 'connection-7', url: null },
  status_url: '/api/v1/jobs/60000000-0000-4000-8000-000000000007',
}
const externalUnknownJob: JobView = {
  ...externalRunningJob,
  id: '60000000-0000-4000-8000-000000000008',
  kind: 'connection_revoke',
  status: 'failed',
  processed: 1,
  succeeded: 0,
  failed: 1,
  error_code: 'EXTERNAL_RESULT_UNKNOWN',
  status_url: '/api/v1/jobs/60000000-0000-4000-8000-000000000008',
}
const requestedJob: JobView = {
  ...runningJob,
  cancel_requested_at: '2026-10-29T02:30:00Z',
  version: 2,
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(JobsView, {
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
        permissions: ['jobs.read', 'jobs.cancel', 'jobs.retry'],
        member: { id: 'member-jobs' },
      },
    })
  })
  vi.spyOn(api, 'listJobs').mockResolvedValue({
    data: [job],
    page: { limit: 20, next_cursor: null },
    trace_id: 'job-list',
  })
  vi.spyOn(api, 'getJob').mockResolvedValue({
    data: job,
    trace_id: 'job-detail',
  })
  vi.spyOn(api, 'cancelJob').mockResolvedValue({
    data: { ...pendingJob, status: 'cancelled', version: 2 },
    trace_id: 'job-cancel',
  })
  vi.spyOn(api, 'retryJob').mockResolvedValue({
    data: retryChild,
    trace_id: 'job-retry',
  })
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('JobsView', () => {
  it('renders real jobs without demo totals, progress or mutations', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listJobs).toHaveBeenCalledWith({ limit: 20 })
    expect(wrapper.text()).toContain('F21.02-A/B · connected')
    expect(wrapper.text()).toContain('F21.02-C · connected')
    expect(wrapper.text()).toContain('F21.02-D · connected')
    expect(wrapper.text()).toContain('F21.02-G · connected')
    expect(wrapper.text()).toContain('member_invitation')
    expect(wrapper.text()).toContain('succeeded')
    expect(wrapper.text()).toContain(job.id)
    expect(wrapper.text()).toContain('pending/retrying 立即取消')
    expect(wrapper.text()).toContain('running 请求取消并返回 202')
    expect(wrapper.text()).toContain(
      'jobs.retry 只对五类安全本地 failed Job 创建新子 Job',
    )
    expect(wrapper.text()).toContain('外部 revoke 的 unknown 不会自动重放')
    expect(wrapper.text()).not.toContain('Job 列表与详情只读。取消、重试')
    expect(wrapper.text()).not.toContain('活动任务')
    expect(wrapper.text()).not.toContain('模拟领取')
    const labels = wrapper.findAll('button').map(button => button.text())
    expect(labels).not.toEqual(
      expect.arrayContaining(['取消', '重试', '删除', '清空']),
    )
  })

  it('filters, paginates and loads detail only on demand', async () => {
    const wrapper = render()
    await flushPromises()
    vi.mocked(api.listJobs).mockResolvedValueOnce({
      data: [job],
      page: { limit: 20, next_cursor: 'job-next' },
      trace_id: 'job-list-page-1',
    })

    await wrapper.find('[aria-label="任务类型"]').setValue('member_invitation')
    wrapper.findAllComponents({ name: 'ElSelect' })[0]!.vm.$emit(
      'update:modelValue',
      'succeeded',
    )
    wrapper.findComponent({ name: 'ElDatePicker' }).vm.$emit(
      'update:modelValue',
      ['2026-10-01T00:00:00Z', '2026-10-31T23:59:59Z'],
    )
    await wrapper.findAll('button').find(button => button.text() === '查询')!.trigger('click')
    await flushPromises()

    expect(api.listJobs).toHaveBeenLastCalledWith({
      kind: 'member_invitation',
      status: 'succeeded',
      from: '2026-10-01T00:00:00Z',
      to: '2026-10-31T23:59:59Z',
      limit: 20,
    })

    vi.mocked(api.listJobs).mockResolvedValueOnce({
      data: [job],
      page: { limit: 20, next_cursor: null },
      trace_id: 'job-list-page-2',
    })
    await wrapper.findAll('button').find(button => button.text() === '下一页')!.trigger('click')
    await flushPromises()
    expect(api.listJobs).toHaveBeenLastCalledWith({
      kind: 'member_invitation',
      status: 'succeeded',
      from: '2026-10-01T00:00:00Z',
      to: '2026-10-31T23:59:59Z',
      limit: 20,
      cursor: 'job-next',
    })

    await wrapper.findAll('button').find(button => button.text() === '详情')!.trigger('click')
    await flushPromises()
    expect(api.getJob).toHaveBeenCalledWith(job.id)

    await wrapper.findAll('button').find(button => button.text() === '重置')!.trigger('click')
    await flushPromises()
    expect(api.listJobs).toHaveBeenLastCalledWith({ limit: 20 })
  })

  it('does not call the API without jobs.read', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: { permissions: [], member: { id: 'member-jobs' } },
      })
    })
    const wrapper = render()
    await flushPromises()

    expect(api.listJobs).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('缺少 jobs.read 权限')
  })

  it('shows backend trace errors and an explicit empty state', async () => {
    vi.mocked(api.listJobs).mockResolvedValueOnce({
      data: [],
      page: { limit: 20, next_cursor: null },
      trace_id: 'job-empty',
    })
    const empty = render()
    await flushPromises()
    expect(empty.text()).toContain('当前筛选范围没有任务')
    empty.unmount()

    vi.mocked(api.listJobs).mockRejectedValueOnce(
      new ApiError('FORBIDDEN', '权限不足', 403, undefined, 'trace-jobs-denied'),
    )
    const forbidden = render()
    await flushPromises()
    expect(forbidden.text()).toContain(
      'HTTP 403 · FORBIDDEN · 权限不足 · trace_id=trace-jobs-denied',
    )
  })

  it('cancels only a pending Job after confirmation', async () => {
    vi.mocked(api.listJobs).mockResolvedValueOnce({
      data: [pendingJob],
      page: { limit: 20, next_cursor: null },
      trace_id: 'job-pending',
    })
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '取消任务')!.trigger('click')
    expect(wrapper.text()).toContain('该 pending Job 会立即取消')

    await wrapper.findAll('button').find(button => button.text() === '确认取消')!.trigger('click')
    await flushPromises()
    expect(api.cancelJob).toHaveBeenCalledWith(pendingJob.id, 1)
    expect(wrapper.text()).toContain('cancelled')
  })

  it('requests cancellation for local running Jobs and keeps idempotent state visible', async () => {
    vi.mocked(api.listJobs).mockResolvedValueOnce({
      data: [runningJob],
      page: { limit: 20, next_cursor: null },
      trace_id: 'job-running',
    })
    vi.mocked(api.cancelJob).mockResolvedValueOnce({
      data: requestedJob,
      trace_id: 'job-cancel-request',
    })
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '请求取消')!.trigger('click')
    expect(wrapper.text()).toContain('只提交停止请求，不会伪装成已撤回副作用')
    await wrapper.findAll('button').find(button => button.text() === '确认请求取消')!.trigger('click')
    await flushPromises()

    expect(api.cancelJob).toHaveBeenCalledWith(runningJob.id, 1)
    expect(wrapper.text()).toContain('取消请求已提交')
    expect(wrapper.findAll('button').map(button => button.text())).not.toContain('请求取消')
  })

  it('cancels retrying local Jobs immediately', async () => {
    vi.mocked(api.listJobs).mockResolvedValueOnce({
      data: [retryingJob],
      page: { limit: 20, next_cursor: null },
      trace_id: 'job-retrying',
    })
    vi.mocked(api.cancelJob).mockResolvedValueOnce({
      data: {
        ...retryingJob,
        status: 'cancelled',
        version: 2,
        error_code: 'JOB_CANCELLED',
      },
      trace_id: 'job-retrying-cancelled',
    })
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '取消任务')!.trigger('click')
    expect(wrapper.text()).toContain('该 retrying Job 会立即取消')
    await wrapper.findAll('button').find(button => button.text() === '确认取消')!.trigger('click')
    await flushPromises()

    expect(api.cancelJob).toHaveBeenCalledWith(retryingJob.id, 1)
    expect(wrapper.text()).toContain('cancelled')
  })

  it('offers no cancel action for external running Jobs', async () => {
    vi.mocked(api.listJobs).mockResolvedValueOnce({
      data: [externalRunningJob],
      page: { limit: 20, next_cursor: null },
      trace_id: 'job-external-running',
    })
    const wrapper = render()
    await flushPromises()

    const labels = wrapper.findAll('button').map(button => button.text())
    expect(labels).not.toContain('请求取消')
    expect(labels).not.toContain('取消任务')
  })

  it('renders external unknown guidance without retry controls', async () => {
    vi.mocked(api.listJobs).mockResolvedValueOnce({
      data: [externalUnknownJob],
      page: { limit: 20, next_cursor: null },
      trace_id: 'job-external-unknown',
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain(
      '外部结果未知，需核对 provider 后再决定是否重新发起',
    )
    expect(wrapper.text()).toContain('EXTERNAL_RESULT_UNKNOWN')
    expect(wrapper.findAll('button').map(button => button.text())).not.toContain(
      '重试任务',
    )
  })

  it('shows completion-race 409 with trace id', async () => {
    vi.mocked(api.listJobs).mockResolvedValueOnce({
      data: [runningJob],
      page: { limit: 20, next_cursor: null },
      trace_id: 'job-running-race',
    })
    vi.mocked(api.cancelJob).mockRejectedValueOnce(
      new ApiError(
        'STATE_CONFLICT',
        '该作业当前不可取消',
        409,
        undefined,
        'trace-job-completed-first',
      ),
    )
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '请求取消')!.trigger('click')
    await wrapper.findAll('button').find(button => button.text() === '确认请求取消')!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain(
      'HTTP 409 · STATE_CONFLICT · 该作业当前不可取消 · trace_id=trace-job-completed-first',
    )
  })

  it('hides cancel for readers and for nonpending Jobs', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: {
          permissions: ['jobs.read'],
          member: { id: 'member-jobs' },
        },
      })
    })
    vi.mocked(api.listJobs).mockResolvedValueOnce({
      data: [pendingJob, runningJob, retryingJob],
      page: { limit: 20, next_cursor: null },
      trace_id: 'job-pending-readonly',
    })
    const reader = render()
    await flushPromises()
    const readerLabels = reader.findAll('button').map(button => button.text())
    expect(readerLabels).not.toContain('取消任务')
    expect(readerLabels).not.toContain('请求取消')
    reader.unmount()

    Object.assign(authStore, {
      status: 'authenticated',
      session: {
        permissions: ['jobs.read', 'jobs.cancel'],
        member: { id: 'member-jobs' },
      },
    })
    vi.mocked(api.listJobs).mockResolvedValueOnce({
      data: [job],
      page: { limit: 20, next_cursor: null },
      trace_id: 'job-succeeded',
    })
    const succeeded = render()
    await flushPromises()
    expect(succeeded.findAll('button').map(button => button.text())).not.toContain('取消任务')
  })

  it('retries a failed allowlisted Job by creating a pending child', async () => {
    vi.mocked(api.listJobs).mockResolvedValueOnce({
      data: [failedJob],
      page: { limit: 20, next_cursor: null },
      trace_id: 'job-failed-retryable',
    })
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '重试任务')!.trigger('click')
    expect(wrapper.text()).toContain('创建新的 pending Job')
    expect(wrapper.text()).toContain('不会重放未知外部结果')
    await wrapper.findAll('button').find(button => button.text() === '确认重试')!.trigger('click')
    await flushPromises()

    expect(api.retryJob).toHaveBeenCalledWith(
      failedJob.id,
      failedJob.version,
      expect.any(String),
    )
    expect(vi.mocked(api.retryJob).mock.calls[0]?.[2]).toHaveLength(36)
    expect(wrapper.text()).toContain('failed')
    expect(wrapper.text()).toContain(retryChild.id)
    expect(wrapper.text()).toContain('重试来源')
    expect(wrapper.text()).toContain(failedJob.id)
  })

  it('hides retry for readers, nonfailed Jobs and unsupported failed kinds', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: {
          permissions: ['jobs.read'],
          member: { id: 'member-jobs' },
        },
      })
    })
    vi.mocked(api.listJobs).mockResolvedValueOnce({
      data: [failedJob],
      page: { limit: 20, next_cursor: null },
      trace_id: 'job-retry-reader',
    })
    const reader = render()
    await flushPromises()
    expect(reader.findAll('button').map(button => button.text())).not.toContain('重试任务')
    reader.unmount()

    Object.assign(authStore, {
      status: 'authenticated',
      session: {
        permissions: ['jobs.read', 'jobs.retry'],
        member: { id: 'member-jobs' },
      },
    })
    vi.mocked(api.listJobs).mockResolvedValueOnce({
      data: [{ ...failedJob, kind: 'connection_revoke' }],
      page: { limit: 20, next_cursor: null },
      trace_id: 'job-retry-unsupported',
    })
    const unsupported = render()
    await flushPromises()
    expect(unsupported.findAll('button').map(button => button.text())).not.toContain('重试任务')
  })
})
