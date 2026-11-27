import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api, type ProviderConfigView } from '@wa/api-client'
import ProviderConfigsView from '../src/features/workspace/views/ProviderConfigsView.vue'
import { authStore } from '../src/features/auth/authStore'

vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return { authStore: reactive({ status: 'unknown', session: undefined, initialize: vi.fn() }) }
})

const providerRow: ProviderConfigView = {
  id: 'provider-1',
  name: 'Evolution',
  provider: 'evolution',
  enabled: true,
  secret_configured: true,
  capabilities: { messaging: 'unverified' },
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(ProviderConfigsView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

function bodyText(): string {
  return document.body.textContent ?? ''
}

function buttonByText(text: string): HTMLButtonElement | undefined {
  return Array.from(document.querySelectorAll('button')).find(
    node => node.textContent?.trim() === text,
  ) as HTMLButtonElement | undefined
}

function errorTitles(): string[] {
  return Array.from(document.querySelectorAll('.el-alert__title')).map(
    node => node.textContent?.trim() ?? '',
  )
}

function tableRows(): number {
  return document.querySelectorAll('.el-table__row').length
}

function dialogOpen(): boolean {
  const overlay = document.querySelector('.el-overlay') as HTMLElement | null
  return !!overlay && overlay.style.display !== 'none'
}

function session(permissions: string[]) {
  Object.assign(authStore, {
    status: 'authenticated',
    session: { permissions, member: { id: 'member-self', display_name: '本人' } },
  })
}

function seedList(rows: ProviderConfigView[]) {
  return vi.spyOn(api, 'listProviderConfigs').mockResolvedValue({
    data: rows,
    page: { limit: 20, next_cursor: null },
    trace_id: 'providers',
  })
}

async function openCreateDialog(name: string) {
  buttonByText('新增配置')!.click()
  await flushPromises()
  const input = document.querySelector('.el-dialog input') as HTMLInputElement
  if (!input) throw new Error('新增对话框没有渲染出名称输入框')
  input.value = name
  input.dispatchEvent(new Event('input'))
  await flushPromises()
  return input
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    session(['connections.read', 'connections.create', 'connections.update'])
  })
  vi.stubGlobal('crypto', { randomUUID: () => 'uuid-provider-1' })
  seedList([providerRow])
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document
    .querySelectorAll('.el-overlay, .el-message, .el-alert')
    .forEach(node => node.remove())
  vi.unstubAllGlobals()
})

describe('ProviderConfigsView', () => {
  it('renders masked provider configuration data from API05', async () => {
    const wrapper = render()
    await flushPromises()
    expect(api.listProviderConfigs).toHaveBeenCalled()
    expect(wrapper.text()).toContain('Evolution')
    expect(wrapper.text()).toContain('密钥已配置')
    expect(wrapper.text()).toContain('未验证')
    expect(wrapper.text()).not.toContain('provider-secret')
  })

  it('新增配置遇到 409 时展示状态码、错误码与 trace_id，保留输入并停在对话框', async () => {
    const create = vi
      .spyOn(api, 'createProviderConfig')
      .mockRejectedValue(new ApiError('VERSION_CONFLICT', '同名渠道配置已存在', 409, undefined, 'trace-c409'))

    render()
    await flushPromises()
    const input = await openCreateDialog('重复渠道')
    buttonByText('保存')!.click()
    await flushPromises()

    expect(create).toHaveBeenCalledWith({ name: '重复渠道', provider: 'evolution' }, 'uuid-provider-1')
    expect(errorTitles().join('|')).toContain(
      'HTTP 409 · VERSION_CONFLICT · 同名渠道配置已存在 · trace_id=trace-c409',
    )
    // 失败不重拉列表，也不清空用户已输入的名称
    expect(api.listProviderConfigs).toHaveBeenCalledTimes(1)
    expect(input.value).toBe('重复渠道')
    expect(dialogOpen()).toBe(true)
  })

  it('新增配置遇到 422 校验失败时展示提示，输入不被清空', async () => {
    vi.spyOn(api, 'createProviderConfig').mockRejectedValue(
      new ApiError('VALIDATION_ERROR', '名称不能超过 80 个字符', 422, undefined, 'trace-c422'),
    )

    render()
    await flushPromises()
    const input = await openCreateDialog('超长'.repeat(41))
    buttonByText('保存')!.click()
    await flushPromises()

    expect(errorTitles().join('|')).toContain(
      'HTTP 422 · VALIDATION_ERROR · 名称不能超过 80 个字符 · trace_id=trace-c422',
    )
    expect(input.value).toBe('超长'.repeat(41))
    expect(dialogOpen()).toBe(true)
  })

  it('新增配置遇到网络错误时，把非 ApiError 的文案也显示出来', async () => {
    vi.spyOn(api, 'createProviderConfig').mockRejectedValue(new Error('网络不可达，请稍后重试'))

    render()
    await flushPromises()
    await openCreateDialog('连不上')
    buttonByText('保存')!.click()
    await flushPromises()

    expect(errorTitles()).toContain('网络不可达，请稍后重试')
    expect(dialogOpen()).toBe(true)
  })

  it('删除遇到 403 FORBIDDEN 时把错误显示给用户，行保留在列表里', async () => {
    const del = vi
      .spyOn(api, 'deleteProviderConfig')
      .mockRejectedValue(new ApiError('FORBIDDEN', '当前成员无权删除该渠道', 403, undefined, 'trace-d403'))

    render()
    await flushPromises()
    expect(tableRows()).toBe(1)

    buttonByText('删除')!.click()
    await flushPromises()

    expect(del).toHaveBeenCalledWith('provider-1', 'uuid-provider-1')
    expect(errorTitles().join('|')).toContain(
      'HTTP 403 · FORBIDDEN · 当前成员无权删除该渠道 · trace_id=trace-d403',
    )
    // 删除失败后不能把行当成功删掉，也不能静默吞错
    expect(tableRows()).toBe(1)
    expect(api.listProviderConfigs).toHaveBeenCalledTimes(1)
  })

  it('删除成功后重新拉列表，行从表格里消失', async () => {
    const del = vi.spyOn(api, 'deleteProviderConfig').mockResolvedValue(undefined)

    render()
    await flushPromises()
    expect(tableRows()).toBe(1)

    vi.mocked(api.listProviderConfigs).mockResolvedValue({
      data: [],
      page: { limit: 20, next_cursor: null },
      trace_id: 'providers-after-delete',
    })

    buttonByText('删除')!.click()
    await flushPromises()

    expect(del).toHaveBeenCalledWith('provider-1', 'uuid-provider-1')
    expect(api.listProviderConfigs).toHaveBeenCalledTimes(2)
    expect(tableRows()).toBe(0)
    expect(bodyText()).toContain('0 个渠道配置')
  })
})
