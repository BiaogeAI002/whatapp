import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { api } from '@wa/api-client'
import ConnectionsView from '../src/features/workspace/views/ConnectionsView.vue'
import { authStore } from '../src/features/auth/authStore'

vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return { authStore: reactive({ status: 'unknown', session: undefined, initialize: vi.fn() }) }
})

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(ConnectionsView, {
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
      session: { permissions: ['connections.read', 'connections.create', 'connections.update', 'connections.revoke', 'organizations.read'] },
    })
  })
  vi.spyOn(api, 'listProviderConfigs').mockResolvedValue({
    data: [{ id: 'provider-1', name: 'Evolution', provider: 'evolution', enabled: true, secret_configured: true, capabilities: { messaging: 'unverified' } }],
    page: { limit: 20, next_cursor: null },
    trace_id: 'providers',
  })
  vi.spyOn(api, 'listOrganizations').mockResolvedValue({
    data: [{ id: 'org-1', name: 'Support', parent_id: null, kind: 'department', enabled: true, version: 1 }],
    page: { limit: 20, next_cursor: null },
    trace_id: 'organizations',
  })
})
afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('ConnectionsView', () => {
  it('renders API05 connections and displays the onboarding QR in a dialog', async () => {
    vi.spyOn(api, 'listConnections').mockResolvedValue({
      data: [{ id: 'connection-1', name: 'Main', provider: 'evolution', provider_config_id: 'provider-1', organization_ids: [], phone_e164: null, status: 'pending_authorization', note: null, authorized_at: null, last_checked_at: null, last_error_code: null, version: 1 }],
      page: { limit: 20, next_cursor: null },
      trace_id: 'connections',
    })
    vi.spyOn(api, 'startConnectionOnboarding').mockResolvedValue({
      data: { intent_id: 'intent-1', connection_id: 'connection-1', status: 'pending_authorization', qr_code: 'data:image/png;base64,qr', expires_at: '2026-10-22T00:05:00Z' },
      trace_id: 'intent',
    })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('Main')
    expect(wrapper.text()).toContain('待扫码')
    expect(wrapper.text()).toContain('分配')
    expect(wrapper.text()).toContain('能力')
    const scan = wrapper.findAll('button').find(button => button.text() === '扫码接入')
    expect(scan).toBeTruthy()
    await scan!.trigger('click')
    await flushPromises()
    expect(api.startConnectionOnboarding).toHaveBeenCalledWith('connection-1', expect.any(String))
    expect(wrapper.find('img[alt="Evolution 二维码"]').attributes('src')).toBe('data:image/png;base64,qr')
  })

  it('adds WhatsApp in one action by creating the missing provider and opening onboarding', async () => {
    vi.spyOn(api, 'listConnections').mockResolvedValue({
      data: [],
      page: { limit: 20, next_cursor: null },
      trace_id: 'connections-empty',
    })
    vi.spyOn(api, 'listProviderConfigs').mockResolvedValue({
      data: [],
      page: { limit: 20, next_cursor: null },
      trace_id: 'providers-empty',
    })
    vi.spyOn(api, 'createProviderConfig').mockResolvedValue({
      data: { id: 'provider-auto', name: 'Evolution', provider: 'evolution', enabled: true, secret_configured: true, capabilities: { messaging: 'unverified' } },
      trace_id: 'provider-created',
    })
    vi.spyOn(api, 'createConnection').mockResolvedValue({
      data: {
        id: 'connection-auto',
        name: 'WhatsApp 一号',
        provider: 'evolution',
        provider_config_id: 'provider-auto',
        organization_ids: [],
        phone_e164: null,
        status: 'pending_authorization',
        note: null,
        authorized_at: null,
        last_checked_at: null,
        last_error_code: null,
        version: 1,
      },
      trace_id: 'connection-created',
    })
    vi.spyOn(api, 'startConnectionOnboarding').mockResolvedValue({
      data: { intent_id: 'intent-auto', connection_id: 'connection-auto', status: 'pending_authorization', qr_code: 'data:image/png;base64,auto-qr', expires_at: '2026-10-22T00:05:00Z' },
      trace_id: 'intent-auto',
    })

    const wrapper = render()
    await flushPromises()
    const add = wrapper.findAll('button').find(button => button.text() === '新增 WhatsApp')
    expect(add).toBeTruthy()
    await add!.trigger('click')
    await flushPromises()
    const input = document.querySelector('.el-dialog input[maxlength="80"]') as HTMLInputElement
    input.value = 'WhatsApp 一号'
    input.dispatchEvent(new Event('input', { bubbles: true }))
    const create = [...document.querySelectorAll('button')].find(button => button.textContent?.trim() === '创建并扫码') as HTMLButtonElement
    create.click()
    await flushPromises()

    expect(api.createProviderConfig).toHaveBeenCalled()
    expect(api.createConnection).toHaveBeenCalledWith(
      { name: 'WhatsApp 一号', provider_config_id: 'provider-auto' },
      expect.any(String),
    )
    expect(api.startConnectionOnboarding).toHaveBeenCalledWith('connection-auto', expect.any(String))
    expect(wrapper.find('img[alt="Evolution 二维码"]').attributes('src')).toBe('data:image/png;base64,auto-qr')
  })
})
