import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import type { TenantView } from '@wa/api-client'
import TenantsView from '../src/features/workspace/views/TenantsView.vue'
import { platformAuthStore } from '../src/features/auth/platformAuthStore'
import { tenantDomainApiAdapter } from '../src/features/workspace/tenantDomainApiAdapter'

vi.mock('../src/features/auth/platformAuthStore', async () => {
  const { reactive } = await import('vue')
  return {
    platformAuthStore: reactive({
      status: 'authenticated',
      session: { member_id: 'platform-member-1' },
      initialize: vi.fn(),
    }),
  }
})

const tenant: TenantView = {
  id: 'tenant-1',
  code: 'acme',
  name: 'Acme',
  status: 'active',
  timezone: 'UTC',
  expires_at: null,
  description: null,
  version: 7,
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(TenantsView, {
    attachTo: document.body,
    global: {
      plugins: [ElementPlus],
      stubs: { PlatformAuthPanel: { template: '<div data-test="platform-panel" />' } },
    },
  })
  wrappers.push(wrapper)
  return wrapper
}
function bodyButton(text: string) {
  return Array.from(document.body.querySelectorAll('button')).find(
    item => item.textContent?.trim() === text,
  ) as HTMLButtonElement | undefined
}
function setInput(element: HTMLInputElement, value: string) {
  element.value = value
  element.dispatchEvent(new Event('input'))
}
function dialogInputs(): HTMLInputElement[] {
  return Array.from(
    document.body.querySelectorAll('.el-dialog input'),
  ) as HTMLInputElement[]
}

beforeEach(() => {
  vi.restoreAllMocks()
  vi.stubGlobal('crypto', {
    randomUUID: () => 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
  })
  Object.assign(platformAuthStore, {
    status: 'authenticated',
    session: { member_id: 'platform-member-1' },
  })
  Object.assign(tenantDomainApiAdapter, {
    tenants: [tenant],
    domains: [],
    state: 'ready',
    error: undefined,
  })
  vi.spyOn(tenantDomainApiAdapter, 'loadTenants').mockResolvedValue({
    data: [tenant],
    page: { limit: 100, next_cursor: null },
    trace_id: 'tenants',
  })
  vi.spyOn(tenantDomainApiAdapter, 'createTenant').mockResolvedValue({
    ...tenant,
    id: 'tenant-2',
    code: 'acme2',
    name: 'Acme 2',
  })
  vi.spyOn(tenantDomainApiAdapter, 'updateTenant').mockImplementation(
    async (id, body, version) => ({
      ...tenant,
      id,
      name: body.name ?? tenant.name,
      timezone: body.timezone ?? tenant.timezone,
      version: version + 1,
    }),
  )
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  vi.unstubAllGlobals()
})

describe('TenantsView platform writes', () => {
  it('creates a tenant and updates it with If-Match version and idempotency key', async () => {
    const wrapper = render()
    await flushPromises()

    expect(tenantDomainApiAdapter.loadTenants).toHaveBeenCalledTimes(1)

    bodyButton('新增租户')?.click()
    await flushPromises()
    const createInputs = dialogInputs()
    expect(createInputs).toHaveLength(6)
    setInput(createInputs[0]!, 'acme2')
    setInput(createInputs[1]!, 'Acme 2')
    setInput(createInputs[2]!, 'UTC')
    setInput(createInputs[3]!, 'admin@example.test')
    setInput(createInputs[4]!, 'plan-2')
    bodyButton('创建租户')?.click()
    await flushPromises()

    expect(tenantDomainApiAdapter.createTenant).toHaveBeenCalledWith(
      {
        code: 'acme2',
        name: 'Acme 2',
        timezone: 'UTC',
        admin_email: 'admin@example.test',
        plan_id: 'plan-2',
        expires_at: null,
      },
      expect.stringMatching(
        /^tenant-create-aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa$/,
      ),
    )

    bodyButton('编辑')?.click()
    await flushPromises()
    const editInputs = dialogInputs()
    expect(editInputs).toHaveLength(3)
    setInput(editInputs[0]!, 'Acme 改名')
    setInput(editInputs[1]!, 'Asia/Tokyo')
    bodyButton('保存并校验版本')?.click()
    await flushPromises()

    expect(tenantDomainApiAdapter.updateTenant).toHaveBeenCalledWith(
      'tenant-1',
      { name: 'Acme 改名', timezone: 'Asia/Tokyo', expires_at: null },
      7,
      expect.stringMatching(
        /^tenant-update-aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa$/,
      ),
    )
    expect(wrapper.text()).toContain('租户管理')
  })

  it('hides platform writes without a P session', async () => {
    platformAuthStore.status = 'unauthenticated'
    const wrapper = render()
    await flushPromises()

    expect(bodyButton('新增租户')).toBeUndefined()
    expect(tenantDomainApiAdapter.loadTenants).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('租户 API02 路由要求平台 P 会话')
  })

  it('surfaces a forbidden platform session instead of claiming data loaded', async () => {
    tenantDomainApiAdapter.state = 'forbidden'
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('当前平台会话没有租户读取权限')
  })
})
