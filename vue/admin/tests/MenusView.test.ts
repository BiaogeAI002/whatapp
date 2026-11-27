import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { api, ApiError } from '@wa/api-client'
import MenusView from '../src/features/workspace/views/MenusView.vue'
import { accessApiAdapter } from '../src/features/workspace/accessApiAdapter'
import { authStore } from '../src/features/auth/authStore'

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(MenusView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

let loadSpy: MockInstance

beforeEach(() => {
  vi.spyOn(authStore, 'status', 'get').mockReturnValue('unauthenticated')
  accessApiAdapter.menus = []
  accessApiAdapter.state = 'idle'
  loadSpy = vi.spyOn(accessApiAdapter, 'load').mockResolvedValue(undefined as never)
})

afterEach(() => {
  vi.restoreAllMocks()
  wrappers.splice(0).forEach(w => w.unmount())
})

describe('MenusView demo and adapter boundary', () => {
  it('shows demo alert and empty table when unauthenticated', async () => {
    render()
    await flushPromises()

    const text = document.body.textContent ?? ''
    expect(text).toContain('当前未登录，菜单页面使用本地演示边界。')
    expect(text).toContain('菜单与资源授权')
    expect(tableRows()).toBe(0)
    expect(loadSpy).not.toHaveBeenCalled()
  })

  it('loads menus through the real adapter and renders the returned row', async () => {
    vi.spyOn(authStore, 'status', 'get').mockReturnValue('authenticated')
    loadSpy.mockRestore()
    vi.spyOn(api, 'listRoles').mockResolvedValue({ data: [] } as never)
    vi.spyOn(api, 'listPermissions').mockResolvedValue({ data: [] } as never)
    vi.spyOn(api, 'listMenus').mockResolvedValue({
      data: [
        { code: 'dashboard', route_name: 'home', permission_code: 'read', parent_code: null, sort: 1 },
      ],
    } as never)
    render()
    await flushPromises()

    const rows = Array.from(document.querySelectorAll('tr'))
    const target = rows.find(row => row.textContent?.includes('dashboard'))
    expect(target).toBeTruthy()
    expect(target!.textContent).toContain('dashboard')
    expect(target!.textContent).toContain('home')
    expect(target!.textContent).toContain('read')
  })

  it('shows permission denied alert when adapter returns 403', async () => {
    vi.spyOn(authStore, 'status', 'get').mockReturnValue('authenticated')
    loadSpy.mockRestore()
    vi.spyOn(api, 'listRoles').mockResolvedValue({ data: [] } as never)
    vi.spyOn(api, 'listPermissions').mockResolvedValue({ data: [] } as never)
    vi.spyOn(api, 'listMenus').mockRejectedValue(new ApiError('forbidden', '当前会话没有菜单读取权限', 403))
    render()
    await flushPromises()

    const text = document.body.textContent ?? ''
    expect(text).toContain('当前会话没有菜单读取权限。')
    expect(tableRows()).toBe(0)
  })
})

function tableRows() {
  return document.querySelectorAll('tr').length
}
