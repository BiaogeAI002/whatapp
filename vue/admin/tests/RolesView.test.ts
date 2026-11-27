import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessageBox } from 'element-plus'
import { createMemoryHistory, createRouter } from 'vue-router'
import type { RoleView } from '@wa/api-client'
import RolesView from '../src/features/workspace/views/RolesView.vue'
import { authStore } from '../src/features/auth/authStore'
import { accessApiAdapter } from '../src/features/workspace/accessApiAdapter'
import { organizationDemo } from '../src/features/workspace/organizationDemo'

vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return { authStore: reactive({ status: 'unknown', session: undefined }) }
})

const operator: RoleView = {
  id: 'role-1',
  name: '运营',
  permission_codes: ['contacts.read', 'messages.send'],
  enabled: true,
  version: 3,
}
const support: RoleView = {
  id: 'role-2',
  name: '客服',
  permission_codes: ['messages.read'],
  enabled: true,
  version: 1,
}

const Host = { template: '<router-view />' }
const wrappers: ReturnType<typeof mount>[] = []

async function renderWithRouter() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/roles', component: RolesView },
      { path: '/other', component: { template: '<div>other</div>' } },
    ],
  })
  await router.push('/roles')
  await router.isReady()
  const wrapper = mount(Host, {
    attachTo: document.body,
    global: { plugins: [ElementPlus, router] },
  })
  wrappers.push(wrapper)
  return { wrapper, router }
}
function bodyButton(text: string) {
  return Array.from(document.body.querySelectorAll('button')).find(
    item => item.textContent?.trim() === text,
  ) as HTMLButtonElement | undefined
}
function roleButton(name: string) {
  return Array.from(document.body.querySelectorAll('.role-list button')).find(
    item => item.textContent?.includes(name),
  ) as HTMLButtonElement | undefined
}
function nameInput(): HTMLInputElement {
  return document.body.querySelector(
    'input[aria-label="角色名称"]',
  ) as HTMLInputElement
}

beforeEach(() => {
  vi.restoreAllMocks()
  vi.stubGlobal('crypto', {
    randomUUID: () => 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
  })
  Object.assign(authStore, { status: 'authenticated', session: { permissions: [] } })
  Object.assign(accessApiAdapter, {
    roles: [operator, support],
    permissions: [],
    menus: [],
    state: 'ready',
    error: undefined,
    draftDirty: false,
  })
  vi.spyOn(accessApiAdapter, 'load').mockResolvedValue(undefined)
  vi.spyOn(accessApiAdapter, 'updateRole').mockImplementation(
    async (id, body, version) => ({
      id,
      name: body.name ?? operator.name,
      permission_codes: body.permission_codes ?? [],
      enabled: body.enabled ?? true,
      version: version + 1,
    }),
  )
  vi.spyOn(accessApiAdapter, 'createRole').mockResolvedValue({
    ...operator,
    id: 'role-3',
    name: '新角色',
    version: 1,
  })
  vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
  organizationDemo.reset()
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  vi.unstubAllGlobals()
})

describe('RolesView permission writes and draft guards', () => {
  it('saves permission codes with the current role version', async () => {
    const { wrapper } = await renderWithRouter()
    await flushPromises()

    expect(accessApiAdapter.load).toHaveBeenCalledTimes(1)
    roleButton('运营')?.click()
    await flushPromises()
    expect(nameInput().value).toBe('运营')

    bodyButton('保存到 API03')?.click()
    await flushPromises()

    expect(accessApiAdapter.updateRole).toHaveBeenCalledWith(
      'role-1',
      {
        name: '运营',
        permission_codes: ['contacts.read', 'messages.send'],
        enabled: true,
      },
      3,
      expect.stringMatching(
        /^role-update-aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa$/,
      ),
    )
    expect(wrapper.text()).toContain('角色与权限')
  })

  it('confirms before switching away from a dirty permission draft', async () => {
    await renderWithRouter()
    await flushPromises()

    roleButton('运营')?.click()
    await flushPromises()
    const input = nameInput()
    input.value = '运营改'
    input.dispatchEvent(new Event('input'))

    vi.mocked(ElMessageBox.confirm).mockRejectedValueOnce('cancel' as never)
    roleButton('客服')?.click()
    await flushPromises()

    expect(ElMessageBox.confirm).toHaveBeenCalledWith(
      '当前权限草稿尚未保存，放弃修改并切换？',
      '未保存的草稿',
    )
    expect(nameInput().value).toBe('运营改')

    vi.mocked(ElMessageBox.confirm).mockResolvedValueOnce('confirm' as never)
    roleButton('客服')?.click()
    await flushPromises()
    expect(nameInput().value).toBe('客服')
  })

  it('blocks route leaving on a dirty draft until the guard is confirmed', async () => {
    const { router } = await renderWithRouter()
    await flushPromises()

    roleButton('运营')?.click()
    await flushPromises()
    const input = nameInput()
    input.value = '脏草稿'
    input.dispatchEvent(new Event('input'))

    vi.mocked(ElMessageBox.confirm).mockRejectedValueOnce('cancel' as never)
    await router.push('/other')
    await flushPromises()

    expect(ElMessageBox.confirm).toHaveBeenCalledWith(
      '角色草稿尚未保存，放弃修改并离开？',
      '未保存的草稿',
    )
    expect(router.currentRoute.value.path).toBe('/roles')

    vi.mocked(ElMessageBox.confirm).mockResolvedValueOnce('confirm' as never)
    await router.push('/other')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/other')
  })

  it('loads demo roles, filters them and saves the local draft', async () => {
    Object.assign(authStore, { status: 'unauthenticated', session: undefined })
    const { wrapper } = await renderWithRouter()
    await flushPromises()

    expect(wrapper.text()).toContain('客服专员')
    const search = document.body.querySelector('input[aria-label="搜索角色"]') as HTMLInputElement
    search.value = '只读'
    search.dispatchEvent(new Event('input'))
    await flushPromises()
    expect(wrapper.text()).toContain('只读成员')
    expect(wrapper.text()).not.toContain('客服专员')

    search.value = 'zzz'
    search.dispatchEvent(new Event('input'))
    await flushPromises()
    expect(wrapper.text()).toContain('没有匹配角色')

    search.value = ''
    search.dispatchEvent(new Event('input'))
    await flushPromises()

    bodyButton('全选权限')?.click()
    await flushPromises()
    expect(wrapper.text()).toContain('未保存')

    bodyButton('清空选择')?.click()
    await flushPromises()

    bodyButton('保存本地角色')?.click()
    await flushPromises()
    expect(document.body.textContent).toContain('角色与权限已保存到本地演示')
  })

  it('shows the demo save error and blocks beforeunload while dirty', async () => {
    Object.assign(authStore, { status: 'unauthenticated', session: undefined })
    const { wrapper } = await renderWithRouter()
    await flushPromises()

    const input = nameInput()
    input.value = '只读成员'
    input.dispatchEvent(new Event('input'))
    bodyButton('保存本地角色')?.click()
    await flushPromises()
    expect(wrapper.text()).toContain('角色不能重名')

    const event = new Event('beforeunload', { cancelable: true })
    globalThis.dispatchEvent(event)
    expect(event.defaultPrevented).toBe(true)
  })
})
