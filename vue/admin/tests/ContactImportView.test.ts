import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import {
  ApiError,
  api,
  type ContactImportView as ContactImportData,
  type JobView,
} from '@wa/api-client'
import ContactImportView from '../src/features/workspace/views/ContactImportView.vue'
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

const importId = '11111111-1111-4111-8111-111111111111'
const jobId = '22222222-2222-4222-8222-222222222222'

const pendingJob: JobView = {
  id: jobId,
  kind: 'contact_import_validate',
  status: 'pending',
  processed: 0,
  succeeded: 0,
  failed: 0,
  resource: {
    type: 'contact_import',
    id: importId,
    url: `/api/v1/contact-imports/${importId}`,
  },
  result_resource: null,
  error_code: null,
  created_at: '2026-10-26T10:00:00Z',
  status_url: `/api/v1/jobs/${jobId}`,
  version: 1,
}

const importView: ContactImportData = {
  id: importId,
  source_kind: 'manual',
  status: 'ready',
  counts: { total: 1, valid: 1, error: 0, duplicate: 0, conflict: 0 },
  default_region: 'CN',
  source_hash: 'a'.repeat(64),
  config_hash: 'b'.repeat(64),
  validation_job_id: jobId,
  processing_job_id: null,
  confirmed_by: null,
  created_at: '2026-10-26T10:00:00Z',
  version: 2,
}

const row = {
  id: '33333333-3333-4333-8333-333333333333',
  row_number: 1,
  normalized_contact_ref: 'c'.repeat(64),
  phone: '+86****0001',
  phone_masked: '+86****0001',
  display_name: '客户 A',
  variables: { first_name: 'Alice' },
  disposition: 'valid' as const,
  selected: true,
  error_codes: [],
  contact_id: null,
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  window.history.replaceState({}, '', '/contact-imports')
  const wrapper = mount(ContactImportView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

function bodyButton(label: string) {
  return Array.from(document.body.querySelectorAll('button')).find(
    button => button.textContent?.trim() === label,
  ) as HTMLButtonElement | undefined
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, {
      status: 'authenticated',
      session: {
        permissions: [
          'contacts.import',
          'contacts.read',
          'contacts.pii.read',
        ],
        member: { id: 'member-1' },
      },
    })
  })
  vi.spyOn(api, 'createManualContactImport').mockResolvedValue({
    data: pendingJob,
    trace_id: 'import-create',
  })
  vi.spyOn(api, 'getJob').mockResolvedValue({
    data: { ...pendingJob, status: 'succeeded', processed: 1, succeeded: 1 },
    trace_id: 'job-ready',
  })
  vi.spyOn(api, 'getContactImport').mockResolvedValue({
    data: importView,
    trace_id: 'import-detail',
  })
  vi.spyOn(api, 'listContactImportRows').mockResolvedValue({
    data: [row],
    page: { limit: 100, next_cursor: null },
    trace_id: 'import-rows',
  })
  vi.spyOn(api, 'resolveContactImport').mockResolvedValue({
    data: {
      ...pendingJob,
      kind: 'contact_import_validate',
      id: '44444444-4444-4444-8444-444444444444',
    },
    trace_id: 'import-resolve',
  })
  vi.spyOn(api, 'confirmContactImport').mockResolvedValue({
    data: {
      ...pendingJob,
      kind: 'contact_import_apply',
      id: '55555555-5555-4555-8555-555555555555',
    },
    trace_id: 'import-confirm',
  })
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  window.history.replaceState({}, '', '/')
})

describe('ContactImportView', () => {
  it('submits a plain number list and renders the ready rows', async () => {
    const wrapper = render()
    await flushPromises()
    await wrapper.find('[aria-label="手工号码列表"]').setValue(
      '13900000001;13900000002',
    )
    bodyButton('开始校验')?.click()
    await flushPromises()

    expect(api.createManualContactImport).toHaveBeenCalledWith(
      {
        rows: [
          { phone: '13900000001' },
          { phone: '13900000002' },
        ],
        default_region: 'CN',
      },
      expect.stringMatching(/^[0-9a-f-]{36}$/),
    )
    expect(api.getJob).toHaveBeenCalledWith(jobId)
    expect(api.getContactImport).toHaveBeenCalledWith(importId)
    expect(wrapper.text()).toContain('F10.01-A · connected')
    expect(wrapper.text()).toContain('+86****0001')
    expect(wrapper.text()).toContain('ready')
    expect(wrapper.find('input[type="file"]').exists()).toBe(false)
  })

  it('parses structured rows and sends display names and variables', async () => {
    const wrapper = render()
    await flushPromises()
    await wrapper.find('[aria-label="结构化联系人行"]').setValue(
      'phone,display_name,first_name\n13900000001,"客户, A",Alice',
    )
    bodyButton('开始校验')?.click()
    await flushPromises()

    expect(api.createManualContactImport).toHaveBeenCalledWith(
      {
        rows: [
          {
            phone: '13900000001',
            display_name: '客户, A',
            variables: { first_name: 'Alice' },
          },
        ],
        default_region: 'CN',
      },
      expect.any(String),
    )
  })

  it('blocks confirmation while conflicts are unresolved', async () => {
    vi.mocked(api.getContactImport).mockResolvedValue({
      data: {
        ...importView,
        status: 'ready',
        counts: { total: 2, valid: 0, error: 0, duplicate: 0, conflict: 1 },
      },
      trace_id: 'conflicts',
    })
    vi.mocked(api.listContactImportRows).mockResolvedValue({
      data: [
        {
          ...row,
          disposition: 'conflict',
          selected: false,
          error_codes: ['VARIABLE_CONFLICT'],
        },
        {
          ...row,
          id: '66666666-6666-4666-8666-666666666666',
          row_number: 2,
          display_name: '客户 B',
          variables: { first_name: 'Bob' },
          disposition: 'conflict',
          selected: false,
          error_codes: ['VARIABLE_CONFLICT'],
        },
      ],
      page: { limit: 100, next_cursor: null },
      trace_id: 'conflicts',
    })
    const wrapper = render()
    await flushPromises()
    await wrapper.find('[aria-label="手工号码列表"]').setValue('13900000001')
    bodyButton('开始校验')?.click()
    await flushPromises()

    expect(bodyButton('确认导入')?.disabled).toBe(true)
    await wrapper.find('[aria-label="冲突组 1"]').setValue(
      '66666666-6666-4666-8666-666666666666',
    )
    bodyButton('提交冲突选择')?.click()
    await flushPromises()
    expect(api.resolveContactImport).toHaveBeenCalledWith(
      importId,
      {
        choices: [
          {
            normalized_contact_ref: 'c'.repeat(64),
            row_id: '66666666-6666-4666-8666-666666666666',
          },
        ],
      },
      2,
    )
  })

  it('confirms the current hashes and displays trace errors', async () => {
    const wrapper = render()
    await flushPromises()
    await wrapper.find('[aria-label="手工号码列表"]').setValue('13900000001')
    bodyButton('开始校验')?.click()
    await flushPromises()
    bodyButton('确认导入')?.click()
    await flushPromises()

    expect(api.confirmContactImport).toHaveBeenCalledWith(
      importId,
      {
        source_hash: 'a'.repeat(64),
        config_hash: 'b'.repeat(64),
      },
      2,
      expect.any(String),
    )

    vi.mocked(api.createManualContactImport).mockRejectedValueOnce(
      new ApiError('FORBIDDEN', '缺少导入权限', 403, undefined, 'trace-import'),
    )
    bodyButton('开始新的导入')?.click()
    await flushPromises()
    await wrapper.find('[aria-label="手工号码列表"]').setValue('13900000002')
    bodyButton('开始校验')?.click()
    await flushPromises()
    expect(wrapper.text()).toContain(
      'HTTP 403 · FORBIDDEN · 缺少导入权限 · trace_id=trace-import',
    )
  })

  it('hides import controls without contacts.import', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: {
          permissions: ['contacts.read'],
          member: { id: 'member-2' },
        },
      })
    })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('缺少 contacts.import 权限')
    expect(wrapper.find('[aria-label="手工号码列表"]').exists()).toBe(false)
  })
})
