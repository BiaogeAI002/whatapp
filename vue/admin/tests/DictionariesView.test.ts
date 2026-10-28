import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api, type DictionaryValueView } from '@wa/api-client'
import DictionariesView from '../src/features/workspace/views/DictionariesView.vue'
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

const dictionary: DictionaryValueView = {
  id: '11111111-1111-4111-8111-111111111111',
  category: 'contact_source',
  code: 'offline_event',
  label: '线下活动',
  enabled: true,
  version: 1,
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(DictionariesView, {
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
        permissions: ['dictionaries.read', 'dictionaries.write'],
        member: { id: 'member-1' },
      },
    })
  })
  vi.spyOn(api, 'listDictionaries').mockResolvedValue({
    data: [dictionary],
    page: { limit: 100, next_cursor: null },
    trace_id: 'dictionary-list',
  })
  vi.spyOn(api, 'createDictionaryValue').mockResolvedValue({
    data: dictionary,
    trace_id: 'dictionary-create',
  })
  vi.spyOn(api, 'updateDictionaryValue').mockResolvedValue({
    data: { ...dictionary, label: '线下会议', version: 2 },
    trace_id: 'dictionary-update',
  })
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('DictionariesView', () => {
  it('renders the real dictionary registry without fabricated reference counts', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listDictionaries).toHaveBeenCalledWith({
      q: undefined,
      category: undefined,
      enabled: undefined,
      limit: 100,
    })
    expect(wrapper.text()).toContain('F20.03-B · connected')
    expect(wrapper.text()).toContain('联系人来源')
    expect(wrapper.text()).toContain('offline_event')
    expect(wrapper.text()).toContain('线下活动')
    expect(wrapper.text()).not.toContain('历史引用')
    expect(wrapper.text()).not.toContain('referenceCount')
  })

  it('creates a normalized fixed-category value with idempotency', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '新增字典值')!.trigger('click')
    await wrapper.find('[aria-label="字典代码"]').setValue(' Offline_Event ')
    await wrapper.find('[aria-label="字典标签"]').setValue('线下活动')
    bodyButton('保存字典值')?.click()
    await flushPromises()

    expect(api.createDictionaryValue).toHaveBeenCalledWith(
      {
        category: 'contact_source',
        code: 'Offline_Event',
        label: '线下活动',
        enabled: true,
      },
      expect.stringMatching(/^[0-9a-f-]{36}$/),
    )
  })

  it('updates labels and toggles enabled with the current version', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '编辑')!.trigger('click')
    await wrapper.find('[aria-label="字典标签"]').setValue('线下会议')
    bodyButton('保存字典值')?.click()
    await flushPromises()
    expect(api.updateDictionaryValue).toHaveBeenCalledWith(
      dictionary.id,
      { label: '线下会议', enabled: true },
      1,
    )

    wrapper.findAllComponents({ name: 'ElSwitch' }).at(0)!.vm.$emit(
      'change',
      false,
    )
    await flushPromises()
    expect(api.updateDictionaryValue).toHaveBeenCalledWith(
      dictionary.id,
      { label: '线下会议', enabled: false },
      2,
    )
  })

  it('hides writes and shows trace ids for forbidden responses', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: {
          permissions: ['dictionaries.read'],
          member: { id: 'member-reader' },
        },
      })
    })
    vi.mocked(api.listDictionaries).mockRejectedValueOnce(
      new ApiError('FORBIDDEN', '权限不足', 403, undefined, 'trace-dictionary'),
    )
    const wrapper = render()
    await flushPromises()

    expect(wrapper.findAll('button').some(button => button.text() === '新增字典值')).toBe(false)
    expect(wrapper.text()).toContain(
      'HTTP 403 · FORBIDDEN · 权限不足 · trace_id=trace-dictionary',
    )
  })
})
