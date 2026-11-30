import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessageBox } from 'element-plus'
import { ApiError, api, type ApiKeyView, type ConnectionView } from '@wa/api-client'
import ApiKeysView from '../src/features/workspace/views/ApiKeysView.vue'
import { authStore } from '../src/features/auth/authStore'

vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return { authStore: reactive({ status: 'unknown', session: undefined, initialize: vi.fn() }) }
})

const connection: ConnectionView = {
  id: 'connection-1',
  name: '客服连接',
  provider: 'evolution',
  provider_config_id: 'provider-1',
  organization_ids: [],
  phone_e164: null,
  status: 'active',
  note: null,
  authorized_at: '2026-10-23T08:00:00Z',
  last_checked_at: '2026-10-23T08:00:00Z',
  last_error_code: null,
  remote_delete: { state: 'not_requested', capability: 'unverified', job_id: null, attempted_at: null, finished_at: null, error_code: null },
  version: 1,
}

const apiKey: ApiKeyView = {
  id: 'key-1',
  name: 'Server integration',
  prefix: 'AbCd1234',
  scopes: ['connections.read'],
  expires_at: '2026-11-23T00:00:00Z',
  status: 'active',
  version: 1,
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(ApiKeysView, {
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
        permissions: [
          'api_keys.read',
          'api_keys.create',
          'api_keys.rotate',
          'api_keys.revoke',
          'connections.read',
        ],
      },
    })
  })
  vi.spyOn(api, 'listApiKeys').mockResolvedValue({
    data: [apiKey],
    page: { limit: 20, next_cursor: null },
    trace_id: 'api-key-list',
  })
  vi.spyOn(api, 'listConnections').mockResolvedValue({
    data: [connection],
    page: { limit: 100, next_cursor: null },
    trace_id: 'connections',
  })
  vi.spyOn(api, 'createApiKey').mockResolvedValue({
    data: {
      key: apiKey,
      secret: 'wak_AbCd1234_secret-once',
      secret_available: true,
    },
    trace_id: 'api-key-create',
  })
  vi.spyOn(api, 'rotateApiKey').mockResolvedValue({
    data: {
      key: { ...apiKey, prefix: 'NewPrefix', version: 2 },
      secret: 'wak_NewPrefix_new-secret',
      secret_available: true,
    },
    trace_id: 'api-key-rotate',
  })
  vi.spyOn(api, 'revokeApiKey').mockResolvedValue()
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('ApiKeysView', () => {
  it('lists API keys without exposing secrets', async () => {
    const wrapper = render()
    await flushPromises()
    expect(api.listApiKeys).toHaveBeenCalled()
    expect(wrapper.text()).toContain('Server integration')
    expect(wrapper.text()).toContain('AbCd1234')
    // list 的 ApiKeyView 契约没有 secret 字段（secret 只出现在 create/rotate 响应里），
    // 原 `not.toContain('wak_AbCd1234_secret-once')` 恒真；改为断言列表列结构，
    // 改列名、增减列都会红。
    const headers = wrapper
      .findAll('.el-table__header th')
      .map(th => th.text())
      .filter(text => text.length > 0)
    expect(headers).toEqual(['名称', 'Prefix', 'Scope', '状态', '到期时间', '版本', '操作'])
  })

  it('creates a key and shows the secret exactly once', async () => {
    const wrapper = render()
    await flushPromises()
    const create = wrapper.findAll('button').find(button => button.text() === '创建密钥')
    await create!.trigger('click')
    const name = wrapper.find('.el-dialog input[maxlength="80"]')
    await name.setValue('Server integration')
    const selects = wrapper.findAllComponents({ name: 'ElSelect' })
    selects[0]?.vm.$emit('update:modelValue', ['connection-1'])
    const scopes = wrapper.findComponent({ name: 'ElCheckboxGroup' })
    scopes.vm.$emit('update:modelValue', ['connections.read', 'messages.read'])
    await flushPromises()
    const save = Array.from(document.body.querySelectorAll('button')).find(
      button => button.textContent?.trim() === '生成密钥',
    ) as HTMLButtonElement | undefined
    save?.click()
    await flushPromises()
    expect(api.createApiKey).toHaveBeenCalledWith(
      expect.objectContaining({
        name: 'Server integration',
        scopes: ['connections.read', 'messages.read'],
        resource_scope: { connection_ids: ['connection-1'] },
      }),
      expect.any(String),
    )
    expect(wrapper.text()).toContain('wak_AbCd1234_secret-once')
    const close = Array.from(document.body.querySelectorAll('button')).find(
      button => button.textContent?.trim() === '我已保存',
    ) as HTMLButtonElement | undefined
    close?.click()
    await flushPromises()
    expect(wrapper.text()).not.toContain('wak_AbCd1234_secret-once')
  })

  it('rotates with the current version and shows the new secret exactly once', async () => {
    const wrapper = render()
    await flushPromises()
    const rotate = wrapper.findAll('button').find(button => button.text() === '轮换')
    await rotate!.trigger('click')
    await flushPromises()
    expect(api.rotateApiKey).toHaveBeenCalledWith('key-1', 1, expect.any(String))
    expect(document.body.textContent).toContain('wak_NewPrefix_new-secret')
    const close = Array.from(document.body.querySelectorAll('button')).find(
      button => button.textContent?.trim() === '我已保存',
    ) as HTMLButtonElement | undefined
    close!.click()
    await flushPromises()
    // 密钥只可能出现在本页弹窗里：按「页面根 + 当前弹窗」取文本，不再扫整个 body
    const afterCloseText = wrapper.text() + (document.body.querySelector('.el-dialog')?.textContent ?? '')
    expect(afterCloseText).not.toContain('wak_NewPrefix_new-secret')
  })

  it('revokes a key only after confirmation', async () => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    const wrapper = render()
    await flushPromises()
    const revoke = wrapper.findAll('button').find(button => button.text() === '撤销')
    await revoke!.trigger('click')
    await flushPromises()
    expect(confirm).toHaveBeenCalled()
    expect(api.revokeApiKey).toHaveBeenCalledWith('key-1')
  })

  it('keeps the key when the revoke confirmation is cancelled', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockRejectedValue('cancel' as never)
    const wrapper = render()
    await flushPromises()
    const revoke = wrapper.findAll('button').find(button => button.text() === '撤销')
    await revoke!.trigger('click')
    await flushPromises()
    expect(api.revokeApiKey).not.toHaveBeenCalled()
  })

  it('reports a rotation conflict with its trace id', async () => {
    vi.mocked(api.rotateApiKey).mockRejectedValueOnce(
      new ApiError('VERSION_CONFLICT', '版本冲突', 409, undefined, 'trace-key'),
    )
    const wrapper = render()
    await flushPromises()
    const rotate = wrapper.findAll('button').find(button => button.text() === '轮换')
    await rotate!.trigger('click')
    await flushPromises()
    expect(api.rotateApiKey).toHaveBeenCalledWith('key-1', 1, expect.any(String))
    expect(wrapper.text()).toContain('HTTP 409 · VERSION_CONFLICT · 版本冲突 · trace_id=trace-key')
  })
})
