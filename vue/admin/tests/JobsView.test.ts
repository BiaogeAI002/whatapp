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
        permissions: ['jobs.read'],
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
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('JobsView', () => {
  it('renders real jobs without demo totals, progress or mutations', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listJobs).toHaveBeenCalledWith({ limit: 20 })
    expect(wrapper.text()).toContain('F21.02-A · connected')
    expect(wrapper.text()).toContain('member_invitation')
    expect(wrapper.text()).toContain('succeeded')
    expect(wrapper.text()).toContain(job.id)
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
})
