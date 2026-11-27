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
const fileId = '77777777-7777-4777-8777-777777777777'
const exportId = '88888888-8888-4888-8888-888888888888'
const exportJobId = '99999999-9999-4999-8999-999999999999'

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
  retry_of_job_id: null,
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

const readyFile = {
  id: fileId,
  purpose: 'contact_import' as const,
  filename: 'contacts.csv',
  declared_mime: 'text/csv',
  detected_mime: 'text/csv',
  size_bytes: 42,
  sha256: 'd'.repeat(64),
  status: 'ready' as const,
  scan_engine: 'clamav',
  scan_checked_at: '2026-10-26T10:00:01Z',
  error_code: null,
  references: [],
  expires_at: null,
  created_at: '2026-10-26T10:00:00Z',
  updated_at: '2026-10-26T10:00:01Z',
  version: 4,
}

function selectFile(wrapper: ReturnType<typeof mount>, file: File) {
  Object.defineProperty(file, 'arrayBuffer', {
    configurable: true,
    value: () =>
      new Promise<ArrayBuffer>((resolve, reject) => {
        const reader = new window.FileReader()
        reader.onload = () => resolve(reader.result as ArrayBuffer)
        reader.onerror = () => reject(reader.error)
        reader.readAsArrayBuffer(file)
      }),
  })
  const input = wrapper.get('[data-testid="contact-file-input"]')
  Object.defineProperty(input.element, 'files', {
    configurable: true,
    value: [file],
  })
  return input.trigger('change')
}

const wrappers: ReturnType<typeof mount>[] = []
function render(path = '/contact-imports') {
  window.history.replaceState({}, '', path)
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
  vi.stubGlobal('crypto', {
    randomUUID: () => 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
    subtle: {
      digest: vi.fn().mockResolvedValue(new Uint8Array(32).fill(7).buffer),
    },
  })
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, {
      status: 'authenticated',
      session: {
        permissions: [
          'contacts.import',
          'contacts.read',
          'contacts.pii.read',
          'files.read',
          'files.write',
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
  vi.spyOn(api, 'createFileUploadIntent').mockResolvedValue({
    data: {
      file_id: fileId,
      upload_url: '/api/v1/file-uploads/f10b-capability',
      expires_at: '2026-10-26T10:15:00Z',
      version: 1,
    },
    trace_id: 'file-intent',
  })
  vi.spyOn(api, 'uploadPrivateFile').mockResolvedValue()
  vi.spyOn(api, 'completePrivateFile').mockResolvedValue({
    data: {
      ...pendingJob,
      kind: 'file_scan',
      resource: { type: 'file', id: fileId, url: `/api/v1/files/${fileId}` },
    },
    trace_id: 'file-complete',
  })
  vi.spyOn(api, 'getPrivateFile').mockResolvedValue({
    data: readyFile,
    trace_id: 'file-ready',
  })
  vi.spyOn(api, 'inspectContactImportFile').mockResolvedValue({
    data: {
      file_id: fileId,
      columns: ['Phone', 'Name', 'Company'],
      suggested_mapping: {
        phone: 'Phone',
        display_name: 'Name',
        first_name: null,
        last_name: null,
        other: null,
        custom: { company: 'Company' },
      },
    },
    trace_id: 'file-columns',
  })
  vi.spyOn(api, 'createFileContactImport').mockResolvedValue({
    data: pendingJob,
    trace_id: 'file-import-create',
  })
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  vi.useRealTimers()
  vi.unstubAllGlobals()
  window.history.replaceState({}, '', '/')
})

describe('ContactImportView', () => {
  it('submits a plain number list and renders the ready rows', async () => {
    const wrapper = render()
    await flushPromises()
    expect(wrapper.find('[data-testid="file-mode"]').exists()).toBe(true)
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
    expect(wrapper.text()).toContain('F10.01-B/C · connected')
    expect(wrapper.text()).toContain(
      '错误清单下载票据仍绑定当前 M 会话与联系人导入权限',
    )
    expect(wrapper.text()).not.toContain('错误导出仍不在本切片')
    expect(wrapper.text()).toContain('+86****0001')
    expect(wrapper.text()).toContain('ready')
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

  it('creates and opens a session-bound import error report', async () => {
    vi.mocked(api.getContactImport).mockResolvedValue({
      data: {
        ...importView,
        counts: { total: 2, valid: 1, error: 1, duplicate: 0, conflict: 0 },
      },
      trace_id: 'import-with-errors',
    })
    vi.mocked(api.listContactImportRows).mockResolvedValue({
      data: [
        row,
        {
          ...row,
          id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
          row_number: 2,
          phone: null,
          phone_masked: null,
          disposition: 'error',
          selected: false,
          error_codes: ['PHONE_INVALID'],
        },
      ],
      page: { limit: 100, next_cursor: null },
      trace_id: 'import-error-rows',
    })
    const exportJob: JobView = {
      ...pendingJob,
      id: exportJobId,
      kind: 'export_generate',
      resource: {
        type: 'export',
        id: exportId,
        url: `/api/v1/exports/${exportId}`,
      },
      status_url: `/api/v1/jobs/${exportJobId}`,
    }
    vi.spyOn(api, 'createImportErrorExport').mockResolvedValue({
      data: exportJob,
      trace_id: 'export-create',
    })
    vi.mocked(api.getJob).mockImplementation(async id => ({
      data: id === exportJobId
        ? {
            ...exportJob,
            status: 'succeeded',
            processed: 1,
            succeeded: 1,
            result_resource: {
              type: 'export',
              id: exportId,
              url: `/api/v1/exports/${exportId}`,
            },
          }
        : {
            ...pendingJob,
            status: 'succeeded',
            processed: 1,
            succeeded: 1,
          },
      trace_id: 'job-export',
    }))
    vi.spyOn(api, 'getExport').mockResolvedValue({
      data: {
        id: exportId,
        dataset: 'import_errors',
        status: 'succeeded',
        file_id: fileId,
        expires_at: '2026-10-27T10:00:00Z',
        created_at: '2026-10-26T10:00:00Z',
        version: 2,
      },
      trace_id: 'export-detail',
    })
    vi.spyOn(api, 'createExportDownloadTicket').mockResolvedValue({
      data: {
        ticket_url: '/api/v1/file-downloads/session-ticket',
        expires_at: '2026-10-26T10:01:00Z',
      },
      trace_id: 'download-ticket',
    })
    let openedUrl = ''
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      openedUrl = this.href
    })

    const wrapper = render(`/contact-imports?import_id=${importId}`)
    await flushPromises()
    const download = bodyButton('下载错误清单')
    expect(download).toBeTruthy()
    download?.click()
    await vi.waitFor(() => {
      expect(api.createExportDownloadTicket).toHaveBeenCalledWith(exportId)
    })
    await vi.waitFor(() => {
      expect(openedUrl).toContain('/api/v1/file-downloads/session-ticket')
    })
    expect(api.createImportErrorExport).toHaveBeenCalledWith(
      {
        dataset: 'import_errors',
        filters: { import_id: importId },
        fields: [
          'row_number',
          'disposition',
          'error_codes',
          'phone_masked',
          'display_name',
          'variables',
        ],
      },
      expect.any(String),
    )
    expect(wrapper.text()).toContain('1 条错误行')
  })

  it('keeps unrecognized headers available for manual mapping', async () => {
    vi.mocked(api.inspectContactImportFile).mockResolvedValueOnce({
      data: { file_id: fileId, columns: ['手机号', '姓名'], suggested_mapping: null },
      trace_id: 'custom-columns',
    })
    const wrapper = render()
    await flushPromises()
    await wrapper.get('[data-testid="file-mode"]').trigger('click')
    await selectFile(wrapper, new File(['手机号,姓名\n13800138000,Alice\n'], 'contacts.csv', { type: 'text/csv' }))
    bodyButton('上传并扫描')?.click()
    await vi.waitFor(() => expect(wrapper.text()).toContain('映射列'))
    expect(wrapper.find('[aria-label="号码列映射"]').exists()).toBe(true)
    expect(bodyButton('创建文件导入')?.disabled).toBe(true)
    expect(api.createFileContactImport).not.toHaveBeenCalled()
  })

  it('uploads, scans, maps and creates a file contact import', async () => {
    const wrapper = render()
    await flushPromises()
    await wrapper.get('[data-testid="file-mode"]').trigger('click')
    const file = new File(
      ['Phone,Name,Company\n13800138000,Alice,Acme\n'],
      'contacts.csv',
      { type: 'text/csv' },
    )
    await selectFile(wrapper, file)
    await flushPromises()
    const uploadButton = bodyButton('上传并扫描')
    expect(uploadButton).toBeTruthy()
    expect(uploadButton?.disabled).toBe(false)
    uploadButton?.click()
    await vi.waitFor(() => {
      expect(api.inspectContactImportFile).toHaveBeenCalledWith(fileId)
    })
    await flushPromises()

    expect(api.createFileUploadIntent).toHaveBeenCalledWith(
      {
        filename: 'contacts.csv',
        mime: 'text/csv',
        size_bytes: file.size,
        purpose: 'contact_import',
      },
      expect.any(String),
    )
    expect(api.uploadPrivateFile).toHaveBeenCalledWith(
      '/api/v1/file-uploads/f10b-capability',
      file,
    )
    expect(api.completePrivateFile).toHaveBeenCalledWith(
      fileId,
      { sha256: expect.stringMatching(/^[0-9a-f]{64}$/) },
    )
    expect(api.inspectContactImportFile).toHaveBeenCalledWith(fileId)
    expect(wrapper.text()).toContain('映射列')
    expect(wrapper.text()).toContain('company = Company')

    bodyButton('创建文件导入')?.click()
    await vi.waitFor(() => {
      expect(api.createFileContactImport).toHaveBeenCalled()
    })
    await flushPromises()
    expect(api.createFileContactImport).toHaveBeenCalledWith(
      {
        file_id: fileId,
        mapping: {
          phone: 'Phone',
          display_name: 'Name',
          first_name: null,
          last_name: null,
          other: null,
          custom: { company: 'Company' },
        },
        default_region: 'CN',
      },
      expect.any(String),
    )
    expect(api.getJob).toHaveBeenCalledWith(jobId)
    expect(wrapper.text()).toContain('ready')
  })

  it('rejects unsupported files before upload and keeps trace errors visible', async () => {
    const wrapper = render()
    await flushPromises()
    await wrapper.get('[data-testid="file-mode"]').trigger('click')
    await selectFile(
      wrapper,
      new File(['unsafe'], 'contacts.exe', { type: 'application/octet-stream' }),
    )
    bodyButton('上传并扫描')?.click()
    await flushPromises()

    expect(api.createFileUploadIntent).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('仅支持 CSV、XLS 或 XLSX 文件')

    const oversized = new File(['x'], 'contacts.csv', { type: 'text/csv' })
    Object.defineProperty(oversized, 'size', {
      configurable: true,
      value: 10 * 1024 * 1024 + 1,
    })
    await selectFile(wrapper, oversized)
    await flushPromises()
    bodyButton('上传并扫描')?.click()
    await flushPromises()
    expect(api.createFileUploadIntent).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('文件不能超过 10 MiB')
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

  it('hides file mode when file read or write permission is missing', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: {
          permissions: ['contacts.import', 'files.read'],
          member: { id: 'member-3' },
        },
      })
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('[data-testid="file-mode"]').exists()).toBe(false)
    expect(wrapper.find('[aria-label="手工号码列表"]').exists()).toBe(true)
  })
})
function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

describe('ContactImportView 文件导入状态机', () => {
  async function enterFileMode(wrapper: ReturnType<typeof mount>) {
    await wrapper.get('[data-testid="file-mode"]').trigger('click')
    await selectFile(
      wrapper,
      new File(
        ['Phone,Name,Company\n13800138000,Alice,Acme\n'],
        'contacts.csv',
        { type: 'text/csv' },
      ),
    )
    await flushPromises()
  }

  async function uploadToMapping(wrapper: ReturnType<typeof mount>) {
    bodyButton('上传并扫描')?.click()
    await vi.waitFor(() => expect(api.inspectContactImportFile).toHaveBeenCalled())
    await flushPromises()
  }

  it('上传失败：回到 idle、错误可见、不进 scanning、已选文件保留且可重试', async () => {
    vi.mocked(api.uploadPrivateFile).mockRejectedValueOnce(
      new ApiError('UPLOAD_FAILED', '私有文件上传失败', 502),
    )
    const wrapper = render()
    await flushPromises()
    await enterFileMode(wrapper)

    bodyButton('上传并扫描')?.click()
    await vi.waitFor(() =>
      expect(api.createFileUploadIntent).toHaveBeenCalledTimes(1),
    )
    await vi.waitFor(() =>
      expect(wrapper.text()).toContain('HTTP 502 · UPLOAD_FAILED'),
    )
    await flushPromises()

    expect(api.createFileUploadIntent).toHaveBeenCalledTimes(1)
    expect(api.uploadPrivateFile).toHaveBeenCalledTimes(1)
    expect(api.completePrivateFile).not.toHaveBeenCalled()
    expect(api.getPrivateFile).not.toHaveBeenCalled()
    expect(api.inspectContactImportFile).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('HTTP 502 · UPLOAD_FAILED · 私有文件上传失败')
    expect(wrapper.text()).toContain('contacts.csv')
    expect(wrapper.text()).toContain('等待上传与扫描')
    expect(bodyButton('上传并扫描')?.disabled).toBe(false)

    vi.mocked(api.uploadPrivateFile).mockResolvedValueOnce()
    bodyButton('上传并扫描')?.click()
    await vi.waitFor(() => expect(api.inspectContactImportFile).toHaveBeenCalledTimes(1))
    expect(api.createFileUploadIntent).toHaveBeenCalledTimes(2)
  })

  it('扫描 rejected：不进 mapping，回到 idle 并展示扫描错误码', async () => {
    vi.mocked(api.getPrivateFile).mockResolvedValue({
      data: { ...readyFile, status: 'rejected', error_code: 'MALWARE_DETECTED' },
      trace_id: 'file-rejected',
    })
    const wrapper = render()
    await flushPromises()
    await enterFileMode(wrapper)

    bodyButton('上传并扫描')?.click()
    await vi.waitFor(() => expect(wrapper.text()).toContain('MALWARE_DETECTED'))
    await flushPromises()

    expect(api.getPrivateFile).toHaveBeenCalledTimes(1)
    expect(api.inspectContactImportFile).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('文件扫描失败 · MALWARE_DETECTED')
    expect(wrapper.text()).not.toContain('映射列')
    expect(bodyButton('创建文件导入')).toBeUndefined()
    expect(bodyButton('上传并扫描')?.disabled).toBe(false)
  })

  it('扫描始终未完成：60 次轮询后超时，不进入 mapping', async () => {
    const wrapper = render()
    await flushPromises()
    await wrapper.get('[data-testid="file-mode"]').trigger('click')
    const file = new File(['x'], 'contacts.csv', { type: 'text/csv' })
    Object.defineProperty(file, 'arrayBuffer', {
      configurable: true,
      value: async () => new ArrayBuffer(8),
    })
    const input = wrapper.get('[data-testid="contact-file-input"]')
    Object.defineProperty(input.element, 'files', {
      configurable: true,
      value: [file],
    })
    await input.trigger('change')
    await flushPromises()

    vi.useFakeTimers()
    vi.mocked(api.getPrivateFile).mockResolvedValue({
      data: { ...readyFile, status: 'scanning' },
      trace_id: 'file-scanning',
    })
    bodyButton('上传并扫描')?.click()
    await vi.advanceTimersByTimeAsync(61_000)
    await flushPromises()
    vi.useRealTimers()

    expect(api.getPrivateFile).toHaveBeenCalledTimes(60)
    expect(api.inspectContactImportFile).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('文件扫描超时，请稍后刷新文件状态')
    expect(wrapper.text()).not.toContain('映射列')
    expect(bodyButton('上传并扫描')?.disabled).toBe(false)
  })

  it('解析失败：结构化行缺号码时停在输入阶段，不发起创建请求', async () => {
    const wrapper = render()
    await flushPromises()
    await wrapper.find('input[value="structured"]').setValue(true)
    await wrapper
      .find('[aria-label="结构化联系人行"]')
      .setValue('phone,display_name\n13900000001,Alice\n,NoPhone')

    bodyButton('开始校验')?.click()
    await flushPromises()

    expect(api.createManualContactImport).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('每一行都必须包含号码')
    expect(wrapper.find('[aria-label="结构化联系人行"]').exists()).toBe(true)
    expect(bodyButton('开始校验')?.disabled).toBe(false)
  })

  it('解析失败：未闭合引号给出结构错误且不进入校验', async () => {
    const wrapper = render()
    await flushPromises()
    await wrapper.find('input[value="structured"]').setValue(true)
    await wrapper
      .find('[aria-label="结构化联系人行"]')
      .setValue('phone,display_name\n13900000001,"Alice')

    bodyButton('开始校验')?.click()
    await flushPromises()

    expect(api.createManualContactImport).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('结构化行中存在未闭合的引号')
  })

  it.each([
    [422, 'VALIDATION_FAILED', '列映射校验失败'],
    [403, 'FORBIDDEN', '没有文件导入权限'],
  ])(
    '创建阶段 %i 失败：回到 mapping、映射保留、不自动重复提交',
    async (status, code, message) => {
      const wrapper = render()
      await flushPromises()
      await enterFileMode(wrapper)
      await uploadToMapping(wrapper)
      expect(wrapper.text()).toContain('映射列')

      vi.mocked(api.createFileContactImport).mockRejectedValueOnce(
        new ApiError(code, message, status),
      )
      bodyButton('创建文件导入')?.click()
      await flushPromises()

      expect(api.createFileContactImport).toHaveBeenCalledTimes(1)
      expect(wrapper.text()).toContain(`HTTP ${status} · ${code} · ${message}`)
      expect(wrapper.text()).toContain('映射列')
      expect(wrapper.text()).toContain('company = Company')
      expect(bodyButton('创建文件导入')?.disabled).toBe(false)

      await flushPromises()
      expect(api.createFileContactImport).toHaveBeenCalledTimes(1)
      expect(api.getJob).not.toHaveBeenCalled()

      vi.mocked(api.createFileContactImport).mockResolvedValueOnce({
        data: pendingJob,
        trace_id: 'file-import-retry',
      })
      bodyButton('创建文件导入')?.click()
      await vi.waitFor(() => expect(api.getJob).toHaveBeenCalledTimes(1))
      await flushPromises()
      expect(api.createFileContactImport).toHaveBeenCalledTimes(2)
      expect(api.createFileContactImport).toHaveBeenLastCalledWith(
        {
          file_id: fileId,
          mapping: {
            phone: 'Phone',
            display_name: 'Name',
            first_name: null,
            last_name: null,
            other: null,
            custom: { company: 'Company' },
          },
          default_region: 'CN',
        },
        expect.any(String),
      )
      const calls = vi.mocked(api.createFileContactImport).mock.calls
      expect(calls[0]![0]).toEqual(calls[1]![0])
    },
  )

  it('成功路径：upload→scan→mapping→creating 只上传一次并只创建一次', async () => {
    const wrapper = render()
    await flushPromises()
    await enterFileMode(wrapper)
    await uploadToMapping(wrapper)

    expect(api.createFileUploadIntent).toHaveBeenCalledTimes(1)
    expect(api.uploadPrivateFile).toHaveBeenCalledTimes(1)
    expect(api.completePrivateFile).toHaveBeenCalledTimes(1)
    expect(api.inspectContactImportFile).toHaveBeenCalledTimes(1)

    bodyButton('创建文件导入')?.click()
    await vi.waitFor(() => expect(api.getContactImport).toHaveBeenCalledWith(importId))
    await flushPromises()

    expect(api.uploadPrivateFile).toHaveBeenCalledTimes(1)
    expect(api.createFileContactImport).toHaveBeenCalledTimes(1)
    expect(api.getJob).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('ready')
  })

  it('上传进行中：显示「正在上传私有文件」，此时未触发完成回调与扫描', async () => {
    const upload = deferred<void>()
    vi.mocked(api.uploadPrivateFile).mockReturnValueOnce(upload.promise)

    const wrapper = render()
    await flushPromises()
    await enterFileMode(wrapper)
    bodyButton('上传并扫描')?.click()
    await vi.waitFor(() => expect(api.uploadPrivateFile).toHaveBeenCalledTimes(1))

    expect(wrapper.text()).toContain('正在上传私有文件')
    expect(api.completePrivateFile).not.toHaveBeenCalled()
    expect(api.getPrivateFile).not.toHaveBeenCalled()
    expect(api.inspectContactImportFile).not.toHaveBeenCalled()

    upload.resolve()
    await vi.waitFor(() => expect(api.inspectContactImportFile).toHaveBeenCalledTimes(1))
    expect(wrapper.text()).toContain('映射列')
  })

  it('完成上传失败：停在待上传状态，不进入扫描轮询', async () => {
    vi.mocked(api.completePrivateFile).mockRejectedValueOnce(
      new ApiError('VALIDATION_ERROR', 'sha256 与上传文件不一致', 422, undefined, 'trace-c422'),
    )

    const wrapper = render()
    await flushPromises()
    await enterFileMode(wrapper)
    bodyButton('上传并扫描')?.click()
    await vi.waitFor(() =>
      expect(wrapper.text()).toContain(
        'HTTP 422 · VALIDATION_ERROR · sha256 与上传文件不一致 · trace_id=trace-c422',
      ),
    )
    await flushPromises()

    expect(api.getPrivateFile).not.toHaveBeenCalled()
    expect(api.inspectContactImportFile).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('等待上传与扫描')
    expect(bodyButton('上传并扫描')?.disabled).toBe(false)
  })

  it('扫描轮询中：显示「正在等待恶意文件扫描」，就绪后才进入 mapping', async () => {
    const scan = deferred<{ data: typeof readyFile; trace_id: string }>()
    vi.mocked(api.getPrivateFile).mockReturnValueOnce(
      scan.promise as unknown as ReturnType<typeof api.getPrivateFile>,
    )

    const wrapper = render()
    await flushPromises()
    await enterFileMode(wrapper)
    bodyButton('上传并扫描')?.click()
    await vi.waitFor(() => expect(api.getPrivateFile).toHaveBeenCalledWith(fileId))

    expect(wrapper.text()).toContain('正在等待恶意文件扫描')
    expect(api.inspectContactImportFile).not.toHaveBeenCalled()

    scan.resolve({ data: readyFile, trace_id: 'file-ready' })
    await vi.waitFor(() => expect(api.inspectContactImportFile).toHaveBeenCalledWith(fileId))
    expect(wrapper.text()).toContain('映射列')
  })

  it('创建进行中：显示「正在创建联系人导入」并锁住按钮，作业轮询才收尾', async () => {
    const creating = deferred<{ data: JobView; trace_id: string }>()
    vi.mocked(api.createFileContactImport).mockReturnValueOnce(
      creating.promise as unknown as ReturnType<typeof api.createFileContactImport>,
    )

    const wrapper = render()
    await flushPromises()
    await enterFileMode(wrapper)
    await uploadToMapping(wrapper)

    bodyButton('创建文件导入')?.click()
    await vi.waitFor(() => expect(api.createFileContactImport).toHaveBeenCalledTimes(1))

    expect(wrapper.text()).toContain('正在创建联系人导入')
    expect(bodyButton('创建文件导入')?.disabled).toBe(true)
    expect(api.getJob).not.toHaveBeenCalled()

    creating.resolve({ data: pendingJob, trace_id: 'file-import-create' })
    await vi.waitFor(() => expect(api.getJob).toHaveBeenCalledWith(jobId))
  })
})

describe('ContactImportView 阶段文案', () => {
  function deferred<T>() {
    let resolve!: (value: T) => void
    let reject!: (reason?: unknown) => void
    const promise = new Promise<T>((done, fail) => {
      resolve = done
      reject = fail
    })
    return { promise, resolve, reject }
  }

  async function enterFileMode(wrapper: ReturnType<typeof mount>) {
    await wrapper.get('[data-testid="file-mode"]').trigger('click')
    await selectFile(
      wrapper,
      new File(
        ['Phone,Name,Company\n13800138000,Alice,Acme\n'],
        'contacts.csv',
        { type: 'text/csv' },
      ),
    )
    await flushPromises()
  }

  it('上传、扫描、映射、创建四个阶段各自展示当前阶段文案', async () => {
    const intent = deferred<
      Awaited<ReturnType<typeof api.createFileUploadIntent>>
    >()
    vi.mocked(api.createFileUploadIntent).mockReturnValueOnce(
      intent.promise as never,
    )
    const filePoll = deferred<Awaited<ReturnType<typeof api.getPrivateFile>>>()
    vi.mocked(api.getPrivateFile).mockReturnValue(filePoll.promise as never)
    const create = deferred<
      Awaited<ReturnType<typeof api.createFileContactImport>>
    >()
    vi.mocked(api.createFileContactImport).mockReturnValue(
      create.promise as never,
    )

    const wrapper = render()
    await flushPromises()
    await enterFileMode(wrapper)

    bodyButton('上传并扫描')?.click()
    await flushPromises()
    expect(wrapper.text()).toContain('正在上传私有文件')

    intent.resolve({
      data: {
        file_id: fileId,
        upload_url: '/api/v1/file-uploads/f10b-capability',
        expires_at: '2026-10-26T10:15:00Z',
        version: 1,
      },
      trace_id: 'intent-phase',
    })
    await flushPromises()
    expect(api.getPrivateFile).toHaveBeenCalled()
    expect(wrapper.text()).toContain('正在等待恶意文件扫描')

    filePoll.resolve({ data: readyFile, trace_id: 'file-ready-phase' })
    await flushPromises()
    expect(wrapper.text()).toContain('文件已就绪，请确认列映射')

    bodyButton('创建文件导入')?.click()
    await flushPromises()
    expect(wrapper.text()).toContain('正在创建联系人导入')

    create.resolve({ data: pendingJob, trace_id: 'create-phase' })
    await flushPromises()
  })
})
