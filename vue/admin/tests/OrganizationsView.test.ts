import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessageBox } from 'element-plus'
import type { OrganizationView } from '@wa/api-client'
import OrganizationsView from '../src/features/workspace/views/OrganizationsView.vue'
import { authStore } from '../src/features/auth/authStore'
import { organizationApiAdapter } from '../src/features/workspace/organizationApiAdapter'
import { organizationDemo } from '../src/features/workspace/organizationDemo'

vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return { authStore: reactive({ status: 'unknown', session: undefined }) }
})

const root: OrganizationView = {
  id: 'org-root',
  name: '总部',
  parent_id: null,
  kind: 'department',
  enabled: true,
  version: 5,
}
const sales: OrganizationView = {
  id: 'org-sales',
  name: '销售部',
  parent_id: 'org-root',
  kind: 'department',
  enabled: true,
  version: 2,
}
const created: OrganizationView = {
  id: 'org-new',
  name: '新部门',
  parent_id: 'org-root',
  kind: 'department',
  enabled: true,
  version: 1,
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(OrganizationsView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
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

beforeEach(() => {
  vi.restoreAllMocks()
  vi.stubGlobal('crypto', {
    randomUUID: () => 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
  })
  Object.assign(authStore, { status: 'authenticated', session: { permissions: [] } })
  Object.assign(organizationApiAdapter, {
    organizations: [root, sales],
    members: [],
    onlineMembers: [],
    state: 'idle',
    error: undefined,
  })
  vi.spyOn(organizationApiAdapter, 'loadOrganizations').mockResolvedValue({
    data: [root, sales],
    page: { limit: 100, next_cursor: null },
    trace_id: 'organizations',
  })
  vi.spyOn(organizationApiAdapter, 'loadMembers').mockResolvedValue({
    data: [],
    page: { limit: 100, next_cursor: null },
    trace_id: 'members',
  })
  vi.spyOn(organizationApiAdapter, 'createOrganization').mockResolvedValue(
    created,
  )
  vi.spyOn(organizationApiAdapter, 'updateOrganization').mockImplementation(
    async (id, body, version) => ({
      ...root,
      id,
      name: body.name ?? root.name,
      version: version + 1,
    }),
  )
  vi.spyOn(organizationApiAdapter, 'disableOrganization').mockResolvedValue({
    ...sales,
    enabled: false,
    version: 3,
  })
  vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
  organizationDemo.reset()
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  vi.unstubAllGlobals()
})

describe('OrganizationsView API writes', () => {
  it('creates, updates and disables organizations with version and idempotency key', async () => {
    const wrapper = render()
    await flushPromises()

    expect(organizationApiAdapter.loadOrganizations).toHaveBeenCalledTimes(1)
    expect(organizationApiAdapter.loadMembers).toHaveBeenCalledTimes(1)

    bodyButton('新增子组织')?.click()
    await flushPromises()
    setInput(
      document.body.querySelector('[aria-label="组织名称"]') as HTMLInputElement,
      '新部门',
    )
    bodyButton('保存到 API02')?.click()
    await flushPromises()

    expect(organizationApiAdapter.createOrganization).toHaveBeenCalledWith(
      { name: '新部门', parent_id: 'org-root', kind: 'department' },
      expect.stringMatching(
        /^organization-create-aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa$/,
      ),
    )

    bodyButton('编辑组织')?.click()
    await flushPromises()
    setInput(
      document.body.querySelector('[aria-label="组织名称"]') as HTMLInputElement,
      '总部改名',
    )
    bodyButton('保存到 API02')?.click()
    await flushPromises()

    expect(organizationApiAdapter.updateOrganization).toHaveBeenCalledWith(
      'org-root',
      { name: '总部改名', parent_id: null, kind: 'department' },
      5,
      expect.stringMatching(
        /^organization-update-aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa$/,
      ),
    )

    bodyButton('停用')?.click()
    await flushPromises()

    expect(ElMessageBox.confirm).toHaveBeenCalled()
    expect(organizationApiAdapter.disableOrganization).toHaveBeenCalledWith(
      'org-sales',
      expect.stringMatching(
        /^organization-disable-aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa$/,
      ),
    )
    expect(wrapper.text()).toContain('组织与代理')
  })

  it('keeps the unauthenticated demo branch local without calling the API', async () => {
    Object.assign(authStore, { status: 'unauthenticated', session: undefined })
    const wrapper = render()
    await flushPromises()

    expect(organizationApiAdapter.loadOrganizations).not.toHaveBeenCalled()
    expect(organizationApiAdapter.loadMembers).not.toHaveBeenCalled()

    bodyButton('新增子组织')?.click()
    await flushPromises()
    setInput(
      document.body.querySelector('[aria-label="组织名称"]') as HTMLInputElement,
      '演示新部门',
    )
    bodyButton('保存本地组织')?.click()
    await flushPromises()

    expect(organizationApiAdapter.createOrganization).not.toHaveBeenCalled()
    expect(organizationApiAdapter.updateOrganization).not.toHaveBeenCalled()
    expect(
      organizationDemo.organizations.some(item => item.name === '演示新部门'),
    ).toBe(true)
    expect(wrapper.text()).toContain('本地演示')
  })

  it('surfaces a forbidden read instead of falling back to demo rows', async () => {
    organizationApiAdapter.state = 'forbidden'
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('当前账号没有组织读取权限')
  })
})
