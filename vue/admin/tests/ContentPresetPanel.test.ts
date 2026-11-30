import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api, type ContentPresetView } from '@wa/api-client'
import ContentPresetPanel from '../src/features/workspace/views/ContentPresetPanel.vue'

const preset: ContentPresetView = {
  id: 'preset-1',
  name: 'Welcome',
  body: 'Hello {{first_name}}',
  locale: 'zh-CN',
  variable_keys: ['first_name'],
  version: 1,
  enabled: true,
  provider_approved: false,
  media_file_id: null,
}

const wrappers: ReturnType<typeof mount>[] = []

function render(capability: 'supported' | 'unverified' | 'unsupported' | 'unknown' = 'supported') {
  const wrapper = mount(ContentPresetPanel, {
    props: { canEdit: true, mediaCapability: capability },
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

function button(text: string) {
  return Array.from(document.body.querySelectorAll('button')).find(
    item => item.textContent?.trim() === text,
  ) as HTMLButtonElement | undefined
}

beforeEach(() => {
  vi.restoreAllMocks()
  vi.spyOn(api, 'listContentPresets').mockResolvedValue({
    data: [preset],
    page: { limit: 100, next_cursor: null },
    trace_id: 'presets',
  })
  vi.spyOn(api, 'createContentPreset').mockResolvedValue({
    data: preset,
    trace_id: 'create-preset',
  })
  vi.spyOn(api, 'updateContentPreset').mockResolvedValue({
    data: { ...preset, version: 2, body: 'Updated {{first_name}}' },
    trace_id: 'update-preset',
  })
  vi.spyOn(api, 'archiveContentPreset').mockResolvedValue(undefined)
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('ContentPresetPanel', () => {
  it('lists local presets and emits a fixed selection without media controls', async () => {
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('Welcome')
    expect(wrapper.text()).toContain('provider_approved=false')
    expect(wrapper.text()).toContain('{{first_name}}')
    expect(wrapper.text()).not.toContain('上传')
    expect(wrapper.find('[data-test="preset-media-input"]').exists()).toBe(true)

    await wrapper.find('[data-test="select-preset-1"]').trigger('click')
    expect(wrapper.emitted('select')?.[0]?.[0]).toMatchObject({
      id: 'preset-1',
      version: 1,
      body: 'Hello {{first_name}}',
    })
  })

  it('creates a local preset from body and variable keys', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[aria-label="预设名称"]').setValue('Welcome')
    await wrapper.find('[aria-label="预设正文"]').setValue('Hello {{first_name}}')
    await wrapper.find('[aria-label="预设语言"]').setValue('zh-CN')
    await wrapper.find('[aria-label="预设变量"]').setValue('first_name')
    button('保存预设')?.click()
    await flushPromises()

    expect(api.createContentPreset).toHaveBeenCalledWith({
      name: 'Welcome',
      body: 'Hello {{first_name}}',
      locale: 'zh-CN',
      variable_keys: ['first_name'],
    })
  })

  it('edits with the current version and archives with CSRF through the client', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[data-test="edit-preset-1"]').trigger('click')
    await wrapper.find('[aria-label="预设正文"]').setValue('Updated {{first_name}}')
    button('保存预设')?.click()
    await flushPromises()
    expect(api.updateContentPreset).toHaveBeenCalledWith(
      'preset-1',
      expect.objectContaining({ body: 'Updated {{first_name}}' }),
      1,
    )

    await wrapper.find('[data-test="archive-preset-1"]').trigger('click')
    await flushPromises()
    expect(api.archiveContentPreset).toHaveBeenCalledWith('preset-1')
  })

  it('does not expose mutation controls to readers', async () => {
    const wrapper = mount(ContentPresetPanel, {
      props: { canEdit: false },
      global: { plugins: [ElementPlus] },
    })
    wrappers.push(wrapper)
    await flushPromises()

    expect(wrapper.find('[data-test="edit-preset-1"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="archive-preset-1"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('保存预设')
  })

  it('does not silently deduplicate variable keys', async () => {
    vi.mocked(api.createContentPreset).mockRejectedValueOnce(
      new ApiError(
        'VALIDATION_FAILED',
        'variable_keys must be unique',
        422,
        undefined,
        'trace-preset-duplicate',
      ),
    )
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[aria-label="预设名称"]').setValue('Duplicate keys')
    await wrapper.find('[aria-label="预设正文"]').setValue(
      'Hello {{first_name}}',
    )
    await wrapper.find('[aria-label="预设变量"]').setValue(
      'first_name,first_name',
    )
    button('保存预设')?.click()
    await flushPromises()

    expect(api.createContentPreset).toHaveBeenCalledWith(
      expect.objectContaining({
        variable_keys: ['first_name', 'first_name'],
      }),
    )
    expect(wrapper.text()).toContain('VALIDATION_FAILED')
    expect(wrapper.text()).toContain('trace_id=trace-preset-duplicate')
  })

  it('loads later preset pages so the 101st preset remains selectable', async () => {
    const later = {
      ...preset,
      id: 'preset-101',
      name: 'Preset 101',
    }
    vi.mocked(api.listContentPresets)
      .mockResolvedValueOnce({
        data: [preset],
        page: { limit: 20, next_cursor: 'preset-page-2' },
        trace_id: 'presets-page-1',
      })
      .mockResolvedValueOnce({
        data: [later],
        page: { limit: 20, next_cursor: null },
        trace_id: 'presets-page-2',
      })
    const wrapper = render()
    await flushPromises()

    expect(api.listContentPresets).toHaveBeenCalledWith({ limit: 20 })
    await wrapper.find('[data-test="preset-load-more"]').trigger('click')
    await flushPromises()

    expect(api.listContentPresets).toHaveBeenLastCalledWith({
      limit: 20,
      cursor: 'preset-page-2',
    })
    expect(wrapper.text()).toContain('Preset 101')
    expect(wrapper.find('[data-test="select-preset-101"]').exists()).toBe(true)
  })
})

describe('ContentPresetPanel 媒体（F11.01-C）', () => {
  function buttonIn(wrapper: ReturnType<typeof mount>, text: string) {
    return wrapper.findAll('button').find(item => item.text().trim() === text)
  }

  async function editAndSave(
    wrapper: ReturnType<typeof mount>,
    prepare?: () => Promise<void>,
  ) {
    await flushPromises()
    await wrapper.find('[data-test="edit-preset-1"]').trigger('click')
    if (prepare) await prepare()
    buttonIn(wrapper, '保存预设')?.trigger('click')
    await flushPromises()
  }

  it('omits media_file_id on PATCH when the attachment is untouched', async () => {
    const withMedia = { ...preset, media_file_id: 'file-old' }
    vi.mocked(api.listContentPresets).mockResolvedValueOnce({
      data: [withMedia], page: { limit: 100, next_cursor: null }, trace_id: 'presets',
    } as never)
    vi.spyOn(api, 'getPrivateFile').mockResolvedValueOnce({
      data: { id: 'file-old', filename: 'photo.png', detected_mime: 'image/png', declared_mime: 'image/png' },
      trace_id: 'file',
    } as never)
    const wrapper = render('supported')
    await editAndSave(wrapper)

    const body = vi.mocked(api.updateContentPreset).mock.calls.at(-1)![1]
    expect(Object.prototype.hasOwnProperty.call(body, 'media_file_id')).toBe(false)
  })

  it('sends media_file_id: null when the attachment is cleared', async () => {
    const withMedia = { ...preset, media_file_id: 'file-old' }
    vi.mocked(api.listContentPresets).mockResolvedValueOnce({
      data: [withMedia], page: { limit: 100, next_cursor: null }, trace_id: 'presets',
    } as never)
    const wrapper = render('supported')
    await flushPromises()
    await wrapper.find('[data-test="edit-preset-1"]').trigger('click')
    await wrapper.find('[data-test="preset-media-clear"]').trigger('click')
    buttonIn(wrapper, '保存预设')?.trigger('click')
    await flushPromises()

    expect(vi.mocked(api.updateContentPreset).mock.calls.at(-1)![1].media_file_id).toBeNull()
  })

  it('uploads through the existing file transfer and writes the new file id', async () => {
    vi.stubGlobal('crypto', {
      randomUUID: () => 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      subtle: { digest: async () => new ArrayBuffer(32) },
    })
    vi.spyOn(api, 'createFileUploadIntent').mockResolvedValue({
      data: { file_id: 'file-new', upload_url: 'https://upload.test/file-new' }, trace_id: 'intent',
    } as never)
    vi.spyOn(api, 'uploadPrivateFile').mockResolvedValue(undefined as never)
    vi.spyOn(api, 'completePrivateFile').mockResolvedValue({
      data: { id: 'job-file' }, trace_id: 'complete',
    } as never)
    const wrapper = render('supported')
    await flushPromises()

    const input = wrapper.find('[data-test="preset-media-input"]')
    const file = new File(['binary'], 'photo.png', { type: 'image/png' })
    Object.defineProperty(file, 'arrayBuffer', { value: async () => new ArrayBuffer(6) })
    Object.defineProperty(input.element, 'files', { value: [file], configurable: true })
    await input.trigger('change')
    await flushPromises()

    expect(api.createFileUploadIntent).toHaveBeenCalledWith(
      { filename: 'photo.png', mime: 'image/png', size_bytes: file.size, purpose: 'message_attachment' },
      expect.any(String),
    )
    expect(wrapper.find('[data-test="preset-media-current"]').text()).toContain('photo.png')

    await wrapper.find('[aria-label="预设名称"]').setValue('Photo preset')
    await wrapper.find('[aria-label="预设正文"]').setValue('Hello {{first_name}}')
    buttonIn(wrapper, '保存预设')?.trigger('click')
    await flushPromises()
    expect(vi.mocked(api.createContentPreset).mock.calls.at(-1)![0].media_file_id).toBe('file-new')
  })

  it('keeps the media entry visible but disabled with the reason when send_media is unsupported', async () => {
    const wrapper = render('unsupported')
    await flushPromises()

    expect(wrapper.find('[data-test="preset-media-input"]').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-test="preset-media-reason"]').text()).toContain('send_media=unsupported')
  })

  it('explains unverified capability instead of silently hiding media', async () => {
    const wrapper = render('unverified')
    await flushPromises()

    expect(wrapper.find('[data-test="preset-media-input"]').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-test="preset-media-reason"]').text()).toContain('send_media=unverified')
  })
})
