import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessageBox } from 'element-plus'
import { ApiError, api, type KeywordRuleView } from '@wa/api-client'
import KeywordRulesView from '../src/features/workspace/views/KeywordRulesView.vue'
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

const rule: KeywordRuleView = {
  id: 'keyword-rule-1',
  phrase: '报价',
  mode: 'contains',
  enabled: true,
  rule_version: 1,
  version: 1,
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(KeywordRulesView, {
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
        permissions: ['keyword_rules.read', 'keyword_rules.write'],
        member: { id: 'member-1' },
      },
    })
  })
  vi.spyOn(api, 'listKeywordRules').mockResolvedValue({
    data: [rule],
    page: { limit: 100, next_cursor: null },
    trace_id: 'keyword-rule-list',
  })
  vi.spyOn(api, 'createKeywordRule').mockResolvedValue({
    data: rule,
    trace_id: 'keyword-rule-create',
  })
  vi.spyOn(api, 'updateKeywordRule').mockResolvedValue({
    data: { ...rule, phrase: '询价', rule_version: 2, version: 2 },
    trace_id: 'keyword-rule-update',
  })
  vi.spyOn(api, 'disableKeywordRule').mockResolvedValue()
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('KeywordRulesView', () => {
  it('lists real keyword rules with immutable version details', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listKeywordRules).toHaveBeenCalledWith({
      q: undefined,
      enabled: undefined,
      limit: 100,
    })
    expect(wrapper.text()).toContain('报价')
    expect(wrapper.text()).toContain('包含')
    expect(wrapper.text()).toContain('规则版本')
    expect(wrapper.text()).toContain('F09 · connected')
  })

  it('creates a rule with idempotency and selected mode', async () => {
    const wrapper = render()
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '新建规则')!.trigger('click')
    await wrapper.find('[aria-label="关键词短语"]').setValue('库存')
    await wrapper.find('[aria-label="匹配模式"]').trigger('click')
    const exactOption = Array.from(
      document.body.querySelectorAll('.el-select-dropdown__item'),
    ).find(element => element.textContent?.includes('与完整正文完全相同')) as HTMLElement | undefined
    exactOption?.click()
    await flushPromises()
    const save = Array.from(document.body.querySelectorAll('button')).find(
      button => button.textContent?.trim() === '保存规则',
    ) as HTMLButtonElement | undefined
    save?.click()
    await flushPromises()

    expect(api.createKeywordRule).toHaveBeenCalledWith(
      { phrase: '库存', mode: 'exact', enabled: true },
      expect.stringMatching(/^[0-9a-f-]{36}$/),
    )
  })

  it('updates and disables with the current resource version', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    const wrapper = render()
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '编辑')!.trigger('click')
    await wrapper.find('[aria-label="关键词短语"]').setValue('询价')
    const save = Array.from(document.body.querySelectorAll('button')).find(
      button => button.textContent?.trim() === '保存规则',
    ) as HTMLButtonElement | undefined
    save?.click()
    await flushPromises()
    expect(api.updateKeywordRule).toHaveBeenCalledWith(
      'keyword-rule-1',
      { phrase: '询价', mode: 'contains', enabled: true },
      1,
    )

    await wrapper.findAll('button').find(button => button.text() === '停用')!.trigger('click')
    await flushPromises()
    expect(ElMessageBox.confirm).toHaveBeenCalled()
    expect(api.disableKeywordRule).toHaveBeenCalledWith('keyword-rule-1', 1)
  })

  it('hides write actions and surfaces permission trace ids', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: {
          permissions: ['keyword_rules.read'],
          member: { id: 'member-2' },
        },
      })
    })
    vi.mocked(api.listKeywordRules).mockRejectedValueOnce(
      new ApiError('FORBIDDEN', '权限不足', 403, undefined, 'trace-keyword-rule'),
    )
    const wrapper = render()
    await flushPromises()

    expect(wrapper.findAll('button').some(button => button.text() === '新建规则')).toBe(false)
    expect(wrapper.text()).toContain(
      'HTTP 403 · FORBIDDEN · 权限不足 · trace_id=trace-keyword-rule',
    )
  })
})
