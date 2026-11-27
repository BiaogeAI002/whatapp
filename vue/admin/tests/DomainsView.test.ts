import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, type DomainView, type TenantView } from '@wa/api-client'

const mocks = vi.hoisted(() => ({
  listTenants: vi.fn(),
  listTenantDomains: vi.fn(),
  createDomain: vi.fn(),
  verifyDomain: vi.fn(),
}))

vi.mock('../src/features/auth/platformAuthStore', async () => {
  const { reactive } = await import('vue')
  return {
    platformAuthStore: reactive({
      status: 'unauthenticated',
      session: undefined,
      initialize: vi.fn(async () => {}),
    }),
  }
})

vi.mock('../src/features/workspace/tenantDomainApiAdapter', async () => {
  const actual = await vi.importActual<
    typeof import('../src/features/workspace/tenantDomainApiAdapter')
  >('../src/features/workspace/tenantDomainApiAdapter')
  return {
    ...actual,
    tenantDomainApiAdapter: actual.createTenantDomainApiAdapter({
      listTenants: mocks.listTenants,
      createTenant: vi.fn(),
      updateTenant: vi.fn(),
      listTenantDomains: mocks.listTenantDomains,
      createDomain: mocks.createDomain,
      verifyDomain: mocks.verifyDomain,
    }),
  }
})

import DomainsView from '../src/features/workspace/views/DomainsView.vue'
import { platformAuthStore } from '../src/features/auth/platformAuthStore'
import { tenantDomainApiAdapter } from '../src/features/workspace/tenantDomainApiAdapter'

const tenant: TenantView = {
  id: 'tenant-1',
  code: 'acme',
  name: 'Acme',
  status: 'active',
  timezone: 'UTC',
  expires_at: null,
  description: null,
  version: 3,
}
const domain: DomainView = {
  id: 'domain-1',
  host: 'acme.example.test',
  verified_at: null,
  enabled: true,
  version: 1,
}
const verifiedDomain: DomainView = {
  id: 'domain-2',
  host: 'verified.example.test',
  verified_at: '2026-11-01T08:00:00Z',
  enabled: true,
  version: 4,
}

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(DomainsView, {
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
function dialogInputs(): HTMLInputElement[] {
  return Array.from(document.body.querySelectorAll('.el-dialog input')) as HTMLInputElement[]
}
function setInput(element: HTMLInputElement, value: string) {
  element.value = value
  element.dispatchEvent(new Event('input'))
}
function rowButton(host: string, text: string) {
  const row = Array.from(document.body.querySelectorAll('.el-table__body tr')).find(item =>
    item.textContent?.includes(host),
  ) as HTMLTableRowElement | undefined
  return Array.from(row?.querySelectorAll('button') ?? []).find(
    button => button.textContent?.trim() === text,
  ) as HTMLButtonElement | undefined
}
async function openWithSession() {
  render()
  await flushPromises()
}

beforeEach(() => {
  for (const mock of Object.values(mocks)) mock.mockReset()
  vi.stubGlobal('crypto', {
    randomUUID: () => 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
  })
  tenantDomainApiAdapter.tenants.splice(0)
  tenantDomainApiAdapter.domains.splice(0)
  tenantDomainApiAdapter.state = 'idle'
  tenantDomainApiAdapter.error = undefined
  tenantDomainApiAdapter.verificationJob = undefined
  tenantDomainApiAdapter.selectedTenantId = undefined
  Object.assign(platformAuthStore, { status: 'authenticated', session: { member_id: 'p-1' } })

  mocks.listTenants.mockResolvedValue({
    data: [tenant],
    page: { limit: 100, next_cursor: null },
    trace_id: 'tenants',
  })
  mocks.listTenantDomains.mockResolvedValue({
    data: [domain, verifiedDomain],
    page: { limit: 100, next_cursor: null },
    trace_id: 'domains',
  })
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message').forEach(node => node.remove())
  vi.unstubAllGlobals()
})

describe('DomainsView platform gate', () => {
  it('hides the create entry without a platform session and never calls the client', async () => {
    Object.assign(platformAuthStore, { status: 'unauthenticated', session: undefined })

    render()
    await flushPromises()

    expect(bodyButton('新增域名')).toBeUndefined()
    expect(document.body.textContent).toContain('域名 API02 路由要求平台 P 会话')
    expect(mocks.listTenants).toHaveBeenCalledTimes(0)
    expect(mocks.listTenantDomains).toHaveBeenCalledTimes(0)
    expect(mocks.createDomain).toHaveBeenCalledTimes(0)
  })
})

describe('DomainsView domain intents', () => {
  it('creates a domain intent with an idempotency key and reloads that tenant', async () => {
    mocks.createDomain.mockResolvedValue({
      data: { ...domain, dns_verification_target: 'verification=acme' },
      trace_id: 'domain-create',
    })

    await openWithSession()

    expect(mocks.listTenants).toHaveBeenCalledTimes(1)
    expect(mocks.listTenantDomains).toHaveBeenCalledWith('tenant-1', {})
    expect(tenantDomainApiAdapter.tenants).toEqual([tenant])

    bodyButton('新增域名')?.click()
    await flushPromises()
    setInput(dialogInputs()[0]!, 'acme.example.test')
    bodyButton('创建验证意图')?.click()
    await flushPromises()

    expect(mocks.createDomain).toHaveBeenCalledWith(
      'tenant-1',
      { host: 'acme.example.test' },
      'domain-create-aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
    )
    expect(document.body.textContent).toContain('域名验证意图已创建')
    expect(document.body.textContent).toContain('DNS TXT 目标仅本次返回')
    // 创建验证意图不等于发起验证：绝不能在创建路径里顺带调 verifyDomain
    expect(mocks.verifyDomain).toHaveBeenCalledTimes(0)
    // 创建意图本身进入 pending，随后页面重新读取域名，状态由重读结果覆盖为 ready
    expect(tenantDomainApiAdapter.state).toBe('ready')
    // 创建成功后重新读取该租户域名：首屏 1 次 + 创建后 1 次
    expect(mocks.listTenantDomains).toHaveBeenCalledTimes(2)
    expect(mocks.listTenantDomains).toHaveBeenLastCalledWith('tenant-1', {})
  })

  it('accepts a 202 verification job with its own idempotency key and keeps verified rows disabled', async () => {
    mocks.verifyDomain.mockResolvedValue({
      data: {
        id: 'job-verify-9',
        kind: 'domain.verify',
        status: 'pending',
        created_at: '2026-11-27T01:00:00Z',
        failed: 0,
        processed: 0,
        resource: { id: 'domain-1', type: 'tenant_domain' },
        status_url: '/api/v1/jobs/job-verify-9',
      },
      trace_id: 'domain-verify',
    })

    await openWithSession()

    expect(rowButton('verified.example.test', '发起验证')?.disabled).toBe(true)

    rowButton('acme.example.test', '发起验证')?.click()
    await flushPromises()

    expect(mocks.verifyDomain).toHaveBeenCalledWith(
      'tenant-1',
      'domain-1',
      'domain-verify-aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
    )
    expect(document.body.textContent).toContain('验证任务已受理：job-verify-9')
    expect(tenantDomainApiAdapter.verificationJob?.id).toBe('job-verify-9')
    expect(tenantDomainApiAdapter.state).toBe('pending')
    // 202 只代表受理：页面不得把域名标成已验证
    expect(tenantDomainApiAdapter.domains).toContainEqual(domain)
  })

  it('surfaces the production 428 conflict without a fake success', async () => {
    mocks.createDomain.mockRejectedValue(
      new ApiError('PRECONDITION_REQUIRED', '缺少 If-Match 版本头', 428),
    )

    await openWithSession()
    bodyButton('新增域名')?.click()
    await flushPromises()
    setInput(dialogInputs()[0]!, 'blocked.example.test')
    bodyButton('创建验证意图')?.click()
    await flushPromises()

    expect(mocks.createDomain).toHaveBeenCalledTimes(1)
    expect(tenantDomainApiAdapter.state).toBe('conflict')
    expect(tenantDomainApiAdapter.error?.status).toBe(428)
    expect(document.body.textContent).toContain('缺少 If-Match 版本头')
    // 成功提示是 ElMessage toast：只看 toast 自身文本
    expect(Array.from(document.body.querySelectorAll('.el-message')).map(node => node.textContent ?? '').join('')).not.toContain('域名验证意图已创建')
  })

  it('maps a 409 version conflict to the conflict state without a fake success', async () => {
    mocks.createDomain.mockRejectedValue(
      new ApiError('VERSION_CONFLICT', '域名已被其他会话修改', 409),
    )

    await openWithSession()
    bodyButton('新增域名')?.click()
    await flushPromises()
    setInput(dialogInputs()[0]!, 'conflict.example.test')
    bodyButton('创建验证意图')?.click()
    await flushPromises()

    expect(mocks.createDomain).toHaveBeenCalledTimes(1)
    expect(tenantDomainApiAdapter.state).toBe('conflict')
    expect(document.body.textContent).toContain('域名已被其他会话修改')
    // 成功提示是 ElMessage toast：只看 toast 自身文本
    expect(Array.from(document.body.querySelectorAll('.el-message')).map(node => node.textContent ?? '').join('')).not.toContain('域名验证意图已创建')
  })
})
