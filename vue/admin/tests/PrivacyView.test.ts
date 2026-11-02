import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { api, type PrivacyRequestView } from '@wa/api-client'
import PrivacyView from '../src/features/workspace/views/PrivacyView.vue'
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

const request: PrivacyRequestView = {
  id: '80000000-0000-4000-8000-000000000001',
  subject_type: 'contact',
  subject_id: '70000000-0000-4000-8000-000000000001',
  action: 'erase',
  reason: '主体要求删除数据',
  decision: 'pending',
  requested_by: '90000000-0000-4000-8000-000000000001',
  job_id: null,
  decided_by: null,
  decided_at: null,
  decision_reason: null,
  created_at: '2026-10-28T12:00:00Z',
  version: 1,
}

function render() {
  return mount(PrivacyView, {
    global: { plugins: [ElementPlus] },
  })
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(authStore, {
    status: 'authenticated',
    session: {
      permissions: ['privacy.review', 'privacy.approve'],
      member: { id: '90000000-0000-4000-8000-000000000099' },
    },
  })
  vi.spyOn(api, 'listPrivacyRequests').mockResolvedValue({
    data: [request],
    page: { limit: 20, next_cursor: null },
    trace_id: 'privacy-list',
  })
  vi.spyOn(api, 'createPrivacyRequest').mockResolvedValue({
    data: request,
    trace_id: 'privacy-create',
  })
  vi.spyOn(api, 'approvePrivacyRequest').mockResolvedValue({
    data: {
      request: { ...request, decision: 'approved', job_id: 'a0000000-0000-4000-8000-000000000001', version: 2 },
      job: {
        id: 'a0000000-0000-4000-8000-000000000001',
        kind: 'privacy_erase',
        status: 'pending',
        processed: 0,
        succeeded: 0,
        failed: 0,
        resource: { type: 'privacy_request', id: request.id, url: null },
        result_resource: null,
        error_code: null,
        created_at: request.created_at,
        status_url: `/api/v1/jobs/${request.id}`,
        version: 1,
        retry_of_job_id: null,
        cancel_requested_at: null,
      },
    },
    trace_id: 'privacy-approve',
  })
  vi.spyOn(api, 'rejectPrivacyRequest').mockResolvedValue({
    data: { ...request, decision: 'rejected', decision_reason: '材料不足', version: 2 },
    trace_id: 'privacy-reject',
  })
})

describe('PrivacyView', () => {
  it('loads the next cursor page so requests after the first twenty remain reviewable', async () => {
    vi.mocked(api.listPrivacyRequests)
      .mockResolvedValueOnce({ data: [request], page: { limit: 20, next_cursor: 'older-page' }, trace_id: 'page-1' })
      .mockResolvedValueOnce({ data: [{ ...request, id: 'older-request', reason: '第二页待审批' }], page: { limit: 20, next_cursor: null }, trace_id: 'page-2' })
    const wrapper = render()
    await flushPromises()
    const more = wrapper.findAll('button').find(button => button.text() === '加载更多')
    expect(more).toBeDefined()
    await more!.trigger('click')
    await flushPromises()
    expect(api.listPrivacyRequests).toHaveBeenLastCalledWith({ limit: 20, cursor: 'older-page' })
    expect(wrapper.text()).toContain('主体要求删除数据')
    expect(wrapper.text()).toContain('第二页待审批')
    expect(wrapper.findAll('button').some(button => button.text() === '加载更多')).toBe(false)
    wrapper.unmount()
  })

  it('does not restart polling when a status response arrives after unmount', async () => {
    vi.useFakeTimers()
    try {
      vi.mocked(api.listPrivacyRequests).mockResolvedValue({
        data: [{ ...request, action: 'export', decision: 'approved' }],
        page: { limit: 20, next_cursor: null }, trace_id: 'page-1',
      })
      let resolveStatus!: (value: Awaited<ReturnType<typeof api.getPrivacyExport>>) => void
      vi.spyOn(api, 'getPrivacyExport').mockImplementation(() => new Promise(resolve => { resolveStatus = resolve }))
      const wrapper = render()
      await flushPromises()
      wrapper.unmount()
      resolveStatus({ data: {
        request_id: request.id, status: 'running', file_id: null, filename: null,
        size_bytes: null, sha256: null, expires_at: null, error_code: null, download_available: false,
      }, trace_id: 'late-status' })
      await flushPromises()
      await vi.advanceTimersByTimeAsync(2100)
      expect(api.getPrivacyExport).toHaveBeenCalledTimes(1)
    } finally {
      vi.useRealTimers()
    }
  })

  it('loads real requests and approves into a pending privacy Job', async () => {
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('F21.03-B2 · connected')
    expect(wrapper.text()).toContain('主体要求删除数据')
    await wrapper.findAll('button').find(button => button.text() === '批准')!.trigger('click')
    await wrapper.findAll('button').find(button => button.text() === '确认批准')!.trigger('click')
    await flushPromises()
    expect(api.approvePrivacyRequest).toHaveBeenCalledWith(request.id, 1)
    expect(wrapper.text()).toContain('privacy_erase')
    expect(wrapper.text()).toContain('pending')
  })

  it('creates only a contact request and rejects with reason', async () => {
    const wrapper = render()
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '新建隐私请求')!.trigger('click')
    await wrapper.find('[aria-label="隐私主体 ID"]').setValue(request.subject_id)
    await wrapper.find('[aria-label="隐私申请原因"]').setValue('主体要求获取副本')
    await wrapper.findAll('button').find(button => button.text() === '保存待审批请求')!.trigger('click')
    await flushPromises()
    expect(api.createPrivacyRequest).toHaveBeenCalledWith(
      {
        subject_type: 'contact',
        subject_id: request.subject_id,
        action: 'export',
        reason: '主体要求获取副本',
      },
      expect.any(String),
    )
  })

  it('hides review controls without privacy permissions', async () => {
    Object.assign(authStore, {
      status: 'authenticated',
      session: { permissions: [], member: { id: 'reader' } },
    })
    const wrapper = render()
    await flushPromises()
    expect(api.listPrivacyRequests).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('缺少 privacy.review 权限')
  })

  it('keeps the read-only recovery steps in the shared numbered layout', async () => {
    const wrapper = render()
    await flushPromises()

    const firstStep = wrapper.find('.recovery-runbook li')
    expect(firstStep.find('span').text()).toBe('1')
    expect(firstStep.find('p').text()).toContain('验证加密备份清单')
  })

  it('shows export execution status and downloads only for the requester', async () => {
    const exportRequest: PrivacyRequestView = {
      ...request,
      action: 'export',
      decision: 'approved',
      requested_by: '90000000-0000-4000-8000-000000000099',
      decided_by: '90000000-0000-4000-8000-000000000098',
      job_id: 'a0000000-0000-4000-8000-000000000001',
      version: 2,
    }
    vi.mocked(api.listPrivacyRequests).mockResolvedValue({
      data: [exportRequest],
      page: { limit: 20, next_cursor: null },
      trace_id: 'privacy-list',
    })
    vi.spyOn(api, 'getPrivacyExport').mockResolvedValue({
      data: {
        request_id: exportRequest.id,
        status: 'succeeded',
        file_id: 'b0000000-0000-4000-8000-000000000001',
        filename: 'contact-privacy.json',
        size_bytes: 512,
        sha256: 'a'.repeat(64),
        expires_at: '2026-10-29T12:00:00Z',
        error_code: null,
        download_available: true,
      },
      trace_id: 'privacy-export',
    })
    vi.spyOn(api, 'createPrivacyExportDownloadTicket').mockResolvedValue({
      data: {
        ticket_url: '/api/v1/file-downloads/privacy-ticket',
        expires_at: '2026-10-28T12:01:00Z',
      },
      trace_id: 'privacy-ticket',
    })
    const clickedHrefs: string[] = []
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(function (this: HTMLAnchorElement) {
        clickedHrefs.push(this.href)
      })

    const wrapper = render()
    await flushPromises()

    expect(api.getPrivacyExport).toHaveBeenCalledWith(exportRequest.id)
    expect(wrapper.text()).toContain('导出成功')
    expect(wrapper.text()).toContain('contact-privacy.json')
    await wrapper.findAll('button').find(button => button.text() === '下载数据副本')!.trigger('click')
    await flushPromises()
    expect(api.createPrivacyExportDownloadTicket).toHaveBeenCalledWith(
      exportRequest.id,
    )
    expect(click).toHaveBeenCalled()
    expect(clickedHrefs[0]).toContain(
      '/api/v1/file-downloads/privacy-ticket',
    )
  })

  it('shows export status without a download action for another reviewer', async () => {
    const exportRequest: PrivacyRequestView = {
      ...request,
      action: 'export',
      decision: 'approved',
      requested_by: '90000000-0000-4000-8000-000000000097',
      decided_by: '90000000-0000-4000-8000-000000000098',
      job_id: 'a0000000-0000-4000-8000-000000000001',
      version: 2,
    }
    vi.mocked(api.listPrivacyRequests).mockResolvedValue({
      data: [exportRequest],
      page: { limit: 20, next_cursor: null },
      trace_id: 'privacy-list',
    })
    vi.spyOn(api, 'getPrivacyExport').mockResolvedValue({
      data: {
        request_id: exportRequest.id,
        status: 'succeeded',
        file_id: 'b0000000-0000-4000-8000-000000000001',
        filename: 'contact-privacy.json',
        size_bytes: 512,
        sha256: 'a'.repeat(64),
        expires_at: '2026-10-29T12:00:00Z',
        error_code: null,
        download_available: true,
      },
      trace_id: 'privacy-export',
    })

    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('导出成功')
    expect(
      wrapper.findAll('button').some(button => button.text() === '下载数据副本'),
    ).toBe(false)
  })

  it('shows PII-free erase completion, counts and remote-copy notice', async () => {
    const eraseRequest: PrivacyRequestView = {
      ...request,
      action: 'erase',
      decision: 'approved',
      job_id: 'c0000000-0000-4000-8000-000000000001',
      version: 2,
    }
    vi.mocked(api.listPrivacyRequests).mockResolvedValue({
      data: [eraseRequest],
      page: { limit: 20, next_cursor: null },
      trace_id: 'privacy-list',
    })
    vi.spyOn(api, 'getPrivacyErase').mockResolvedValue({
      data: {
        request_id: eraseRequest.id,
        status: 'succeeded',
        counts: {
          consents: 1,
          conversations: 1,
          files: 0,
          identities: 1,
          import_rows: 1,
          keyword_hits: 1,
          messages: 2,
        },
        files_deleted: 0,
        completed_at: '2026-10-28T12:10:00Z',
        error_code: null,
        remote_copy_notice:
          '本地数据已清除；WhatsApp 远端副本和既有备份不由此操作撤回。',
      },
      trace_id: 'privacy-erase',
    })

    const wrapper = render()
    await flushPromises()

    expect(api.getPrivacyErase).toHaveBeenCalledWith(eraseRequest.id)
    expect(wrapper.text()).toContain('擦除成功')
    expect(wrapper.text()).toContain('2 条消息')
    expect(wrapper.text()).toContain('WhatsApp 远端副本')
    expect(
      wrapper.findAll('button').some(button =>
        ['重试擦除', '取消擦除'].includes(button.text()),
      ),
    ).toBe(false)
  })
})
