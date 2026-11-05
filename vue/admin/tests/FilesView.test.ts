import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api, type FileView } from '@wa/api-client'
import FilesView from '../src/features/workspace/views/FilesView.vue'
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

const readyFile: FileView = {
  id: '11111111-1111-4111-8111-111111111111',
  purpose: 'contact_import',
  filename: 'contacts.csv',
  declared_mime: 'text/csv',
  detected_mime: 'text/csv',
  size_bytes: 2048,
  sha256: 'a'.repeat(64),
  status: 'ready',
  scan_engine: 'clamav',
  scan_checked_at: '2026-10-26T10:01:00Z',
  error_code: null,
  references: [],
  expires_at: '2099-01-01T00:00:00Z',
  created_at: '2026-10-26T10:00:00Z',
  updated_at: '2026-10-26T10:01:00Z',
  version: 1,
}

const wrappers: ReturnType<typeof mount>[] = []

function render() {
  const wrapper = mount(FilesView, {
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

function fileList(files: FileView[], nextCursor: string | null = null) {
  return {
    data: files,
    page: { limit: 20, next_cursor: nextCursor },
    trace_id: 'files',
  }
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, {
      status: 'authenticated',
      session: {
        permissions: [
          'files.read',
          'files.write',
          'contacts.import',
          'contacts.pii.read',
        ],
      },
    })
  })
  vi.spyOn(api, 'getFileUsage').mockResolvedValue({
    data: {
      stored_file_count: 1,
      stored_bytes: readyFile.size_bytes,
      ready_file_count: 1,
      ready_bytes: readyFile.size_bytes,
      processing_file_count: 0,
      processing_bytes: 0,
    },
    trace_id: 'file-usage',
  })
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('FilesView', () => {
  it('shows tenant-wide server usage instead of the current page sum', async () => {
    vi.mocked(api.getFileUsage).mockResolvedValueOnce({
      data: {
        stored_file_count: 7,
        stored_bytes: 10 * 1024 * 1024,
        ready_file_count: 5,
        ready_bytes: 8 * 1024 * 1024,
        processing_file_count: 1,
        processing_bytes: 512 * 1024,
      },
      trace_id: 'file-usage-server',
    })
    vi.spyOn(api, 'listPrivateFiles').mockResolvedValue(
      fileList([readyFile]),
    )

    const wrapper = render()
    await flushPromises()

    expect(api.getFileUsage).toHaveBeenCalledTimes(1)
    expect(
      wrapper.findAll('.content-kpis strong').map(item => item.text()),
    ).toEqual(['5', '1', '0', '10.0 MiB'])
  })

  it('keeps files usable when usage loading fails', async () => {
    vi.mocked(api.getFileUsage).mockRejectedValueOnce(
      new ApiError(
        'internal',
        '用量暂不可读取',
        503,
        null,
        'trace-file-usage',
      ),
    )
    vi.spyOn(api, 'listPrivateFiles').mockResolvedValue(
      fileList([readyFile]),
    )

    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('contacts.csv')
    expect(wrapper.text()).toContain('HTTP 503')
    expect(wrapper.text()).toContain('trace-file-usage')
  })

  it('renders real files, references and only allowed deletion actions', async () => {
    const referenced = {
      ...readyFile,
      id: '22222222-2222-4222-8222-222222222222',
      filename: 'imported.csv',
      references: [{
        type: 'contact_import' as const,
        id: '33333333-3333-4333-8333-333333333333',
        status: 'ready',
      }],
    }
    const scanning = {
      ...readyFile,
      id: '44444444-4444-4444-8444-444444444444',
      filename: 'scanning.csv',
      status: 'scanning' as const,
    }
    vi.spyOn(api, 'listPrivateFiles').mockResolvedValue(
      fileList([readyFile, referenced, scanning]),
    )

    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('contacts.csv')
    expect(wrapper.text()).toContain('imported.csv')
    expect(wrapper.text()).toContain('被引用，不能删除')
    expect(wrapper.text()).toContain('F20.02-A')
    expect(
      wrapper.findAll('button').filter(button => button.text() === '删除'),
    ).toHaveLength(1)
    expect(api.listPrivateFiles).toHaveBeenCalledWith({
      purpose: undefined,
      status: undefined,
      limit: 20,
    })
  })

  it('polls the file_delete job and reloads the deleted row', async () => {
    vi.spyOn(api, 'listPrivateFiles')
      .mockResolvedValueOnce(fileList([readyFile]))
      .mockResolvedValueOnce(fileList([{ ...readyFile, status: 'deleted', version: 2 }]))
    vi.spyOn(api, 'deletePrivateFile').mockResolvedValue({
      data: {
        id: '55555555-5555-4555-8555-555555555555',
        kind: 'file_delete',
        status: 'pending',
        processed: 0,
        succeeded: 0,
        failed: 0,
        resource: {
          type: 'file',
          id: readyFile.id,
          url: `/api/v1/files/${readyFile.id}`,
        },
        result_resource: null,
        error_code: null,
        created_at: '2026-10-26T10:02:00Z',
        status_url: '/api/v1/jobs/55555555-5555-4555-8555-555555555555',
        version: 1,
      },
      trace_id: 'delete',
    })
    vi.spyOn(api, 'getJob').mockResolvedValue({
      data: {
        id: '55555555-5555-4555-8555-555555555555',
        kind: 'file_delete',
        status: 'succeeded',
        processed: 1,
        succeeded: 1,
        failed: 0,
        resource: {
          type: 'file',
          id: readyFile.id,
          url: `/api/v1/files/${readyFile.id}`,
        },
        result_resource: {
          type: 'file',
          id: readyFile.id,
          url: `/api/v1/files/${readyFile.id}`,
        },
        error_code: null,
        created_at: '2026-10-26T10:02:00Z',
        status_url: '/api/v1/jobs/55555555-5555-4555-8555-555555555555',
        version: 3,
      },
      trace_id: 'job',
    })

    const wrapper = render()
    await flushPromises()
    const remove = wrapper.findAll('button').find(button => button.text() === '删除')
    expect(remove).toBeTruthy()
    await remove!.trigger('click')
    await flushPromises()

    expect(api.deletePrivateFile).toHaveBeenCalledWith(
      readyFile.id,
      1,
      expect.any(String),
    )
    expect(api.getJob).toHaveBeenCalledWith(
      '55555555-5555-4555-8555-555555555555',
    )
    expect(api.listPrivateFiles).toHaveBeenCalledTimes(2)
    expect(api.getFileUsage).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('已删除')
  })

  it('shows HTTP code and trace id without demo fallback', async () => {
    vi.spyOn(api, 'listPrivateFiles').mockResolvedValue(fileList([readyFile]))
    vi.spyOn(api, 'deletePrivateFile').mockRejectedValue(
      new ApiError('RESOURCE_IN_USE', '文件仍被业务记录引用', 409, null, 'trace-file-delete'),
    )
    const wrapper = render()
    await flushPromises()
    const remove = wrapper.findAll('button').find(button => button.text() === '删除')
    await remove!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('HTTP 409')
    expect(wrapper.text()).toContain('RESOURCE_IN_USE')
    expect(wrapper.text()).toContain('trace-file-delete')
    expect(wrapper.text()).not.toContain('演示工作空间')
  })

  it('hides deletion for a read-only member', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: { permissions: ['files.read'] },
      })
    })
    vi.spyOn(api, 'listPrivateFiles').mockResolvedValue(fileList([readyFile]))

    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('只读')
    expect(
      wrapper.findAll('button').some(button => button.text() === '删除'),
    ).toBe(false)
  })

  it('marks due Export Files as waiting for retention cleanup', async () => {
    const expired = {
      ...readyFile,
      id: '66666666-6666-4666-8666-666666666666',
      purpose: 'export' as const,
      filename: 'expired-export.csv',
      expires_at: '2000-01-01T00:00:00Z',
      references: [{
        type: 'export' as const,
        id: '77777777-7777-4777-8777-777777777777',
        status: 'succeeded',
      }],
    }
    vi.spyOn(api, 'listPrivateFiles').mockResolvedValue(
      fileList([expired, readyFile]),
    )

    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('已到期，等待清理')
    expect(wrapper.findAll('button').some(button =>
      /立即清理|全部清理|批量删除/.test(button.text()),
    )).toBe(false)
  })

  it('does not mark an expired file when its Export Job has not succeeded', async () => {
    const unfinished = {
      ...readyFile,
      id: '88888888-8888-4888-8888-888888888888',
      purpose: 'export' as const,
      filename: 'unfinished-export.csv',
      expires_at: '2000-01-01T00:00:00Z',
      references: [{
        type: 'export' as const,
        id: '99999999-9999-4999-8999-999999999999',
        status: 'pending',
      }],
    }
    vi.spyOn(api, 'listPrivateFiles').mockResolvedValue(fileList([unfinished]))

    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).not.toContain('已到期，等待清理')
    expect(wrapper.text()).toContain('被引用，不能删除')
  })

  it('requests a session ticket and opens only the returned URL', async () => {
    vi.spyOn(api, 'listPrivateFiles').mockResolvedValue(fileList([readyFile]))
    vi.spyOn(api, 'createPrivateFileDownloadTicket').mockResolvedValue({
      data: {
        ticket_url: '/api/v1/file-downloads/session-ticket',
        expires_at: '2026-10-27T10:01:00Z',
      },
      trace_id: 'file-ticket',
    })
    const open = vi.spyOn(window, 'open').mockReturnValue({} as Window)

    const wrapper = render()
    await flushPromises()
    const download = wrapper.findAll('button').find(
      button => button.text() === '私有下载',
    )
    expect(download).toBeTruthy()
    await download!.trigger('click')
    await flushPromises()

    expect(api.createPrivateFileDownloadTicket).toHaveBeenCalledWith(
      readyFile.id,
    )
    expect(open).toHaveBeenCalledWith(
      '/api/v1/file-downloads/session-ticket',
      '_blank',
      'noopener,noreferrer',
    )
    expect(wrapper.text()).not.toContain('/files/' + readyFile.id + '/download')
  })

  it('hides Contact Import download without import and PII permissions', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: { permissions: ['files.read'] },
      })
    })
    vi.spyOn(api, 'listPrivateFiles').mockResolvedValue(fileList([readyFile]))

    const wrapper = render()
    await flushPromises()

    expect(
      wrapper.findAll('button').some(button => button.text() === '私有下载'),
    ).toBe(false)
  })

  it('shows ticket creation errors with HTTP code and trace id', async () => {
    vi.spyOn(api, 'listPrivateFiles').mockResolvedValue(fileList([readyFile]))
    vi.spyOn(api, 'createPrivateFileDownloadTicket').mockRejectedValue(
      new ApiError(
        'FILE_DELETE_IN_PROGRESS',
        '文件正在删除',
        409,
        null,
        'trace-download-file',
      ),
    )
    const wrapper = render()
    await flushPromises()
    const download = wrapper.findAll('button').find(
      button => button.text() === '私有下载',
    )
    await download!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('HTTP 409')
    expect(wrapper.text()).toContain('FILE_DELETE_IN_PROGRESS')
    expect(wrapper.text()).toContain('trace-download-file')
  })
})
