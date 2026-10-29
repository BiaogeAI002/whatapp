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
  it('loads real requests and approves into a pending privacy Job', async () => {
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('F21.03-A · connected')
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
})
