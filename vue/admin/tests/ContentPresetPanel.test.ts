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

function render() {
  const wrapper = mount(ContentPresetPanel, {
    props: { canEdit: true },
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
    expect(wrapper.text()).not.toContain('媒体')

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
