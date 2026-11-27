import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'

vi.mock('vue-router', async () => {
  const { route } = await import('./helpers/reactiveRoute')
  return { useRoute: () => route }
})

import ResourceView from '../src/features/workspace/views/ResourceView.vue'
import { route } from './helpers/reactiveRoute'
import { demo, perspective } from '../src/features/workspace/demo'

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(ResourceView, {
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
function rowButton(text: string, button: string) {
  const row = Array.from(document.body.querySelectorAll('.el-table__body tr')).find(item =>
    item.textContent?.includes(text),
  ) as HTMLTableRowElement | undefined
  return Array.from(row?.querySelectorAll('button') ?? []).find(
    item => item.textContent?.trim() === button,
  ) as HTMLButtonElement | undefined
}
function searchInput(): HTMLInputElement {
  return document.body.querySelector('input[aria-label^="搜索"]') as HTMLInputElement
}
function dialogInputs(): HTMLInputElement[] {
  return Array.from(document.body.querySelectorAll('.el-dialog input')) as HTMLInputElement[]
}
function setInput(element: HTMLInputElement, value: string) {
  element.value = value
  element.dispatchEvent(new Event('input'))
}
function tableRows(): string[] {
  return Array.from(document.body.querySelectorAll('.el-table__body tr')).map(
    row => row.textContent ?? '',
  )
}

beforeEach(() => {
  route.path = '/tenants'
  perspective.role = '管理员'
  demo.reset()
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})

describe('ResourceView platform gate', () => {
  it('blocks a platform page for non-admin perspectives and shows it for admin', async () => {
    perspective.role = '客服'
    const blocked = render()
    await flushPromises()
    expect(blocked.text()).toContain('当前视角不可访问')
    expect(tableRows()).toHaveLength(0)

    perspective.role = '管理员'
    const allowed = render()
    await flushPromises()
    expect(allowed.text()).not.toContain('当前视角不可访问')
    expect(tableRows().length).toBeGreaterThan(0)
  })
})

describe('ResourceView local data table', () => {
  it('filters rows by the search box and restores them through the empty-state action', async () => {
    render()
    await flushPromises()

    expect(document.body.textContent).toContain('3 条本地示例')
    expect(tableRows()).toHaveLength(3)

    setInput(searchInput(), '演示项目 A')
    await flushPromises()
    expect(tableRows()).toHaveLength(1)
    expect(document.body.textContent).toContain('1 条本地示例')

    setInput(searchInput(), '不存在的记录 xyz')
    await flushPromises()
    expect(tableRows()).toHaveLength(0)
    expect(document.body.textContent).toContain('没有匹配记录')

    bodyButton('清除筛选')?.click()
    await flushPromises()
    expect(tableRows()).toHaveLength(3)
  })
})

describe('ResourceView draft editing', () => {
  it('saves an edited draft locally and states that nothing was submitted to the backend', async () => {
    render()
    await flushPromises()

    rowButton('演示项目 A', '编辑')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('编辑租户管理')
    setInput(dialogInputs()[0]!, '演示项目 A 改')
    bodyButton('保存本地草稿')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('已保存本地演示草稿；尚未提交后端。')
    expect(demo.rows('tenants')[0]).toMatchObject({ name: '演示项目 A 改' })
  })

  it('refuses an empty name before writing any local row', async () => {
    render()
    await flushPromises()

    rowButton('演示项目 A', '编辑')?.click()
    await flushPromises()
    setInput(dialogInputs()[0]!, '   ')
    bodyButton('保存本地草稿')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('请填写名称')
    expect(demo.rows('tenants')[0]).toMatchObject({ name: '演示项目 A' })
  })
})

describe('ResourceView guarded action entries', () => {
  it('confirms only the action entry and says the backend still has to execute it', async () => {
    render()
    await flushPromises()

    bodyButton('停用')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('该操作需要后端权限、版本和业务状态校验')

    bodyButton('确认入口')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('「停用」操作入口已确认；需要后端服务后才执行。')
  })
})

describe('ResourceView create and detail entries', () => {
  it('creates a new local draft from the page action and appends it to the table', async () => {
    render()
    await flushPromises()

    expect(demo.rows('tenants')).toHaveLength(3)
    bodyButton('新增')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('新增租户管理草稿')
    expect(dialogInputs()[0]!.value).toBe('')
    setInput(dialogInputs()[0]!, '  新租户  ')
    bodyButton('保存本地草稿')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('已保存本地演示草稿；尚未提交后端。')
    const rows = demo.rows('tenants')
    expect(rows).toHaveLength(4)
    // 新建的行插到本地列表最前面
    expect(rows[0]).toMatchObject({ name: '新租户', status: '草稿', updated: '本次会话' })
    expect(tableRows().some(row => row.includes('新租户'))).toBe(true)
    expect(document.body.textContent).toContain('4 条本地示例')
  })

  it('opens the read-only detail drawer with the row fields and the local-demo notice', async () => {
    render()
    await flushPromises()

    rowButton('演示项目 A', '详情')?.click()
    await flushPromises()

    const drawer = document.body.querySelector('.el-drawer')
    expect(drawer, 'detail drawer must be rendered').toBeTruthy()
    expect(drawer!.textContent).toContain('租户管理详情')
    expect(drawer!.textContent).toContain('演示项目 A')
    expect(drawer!.textContent).toContain('仅本地示例，后端数据与真实动作待接入。')
    expect(drawer!.textContent).toContain('租户代码')
  })
})

describe('ResourceView preview states', () => {
  it('renders loading, failure with retry, empty and permission preview states', async () => {
    const wrapper = render()
    await flushPromises()
    const selects = wrapper.findAllComponents({ name: 'ElSelect' })
    expect(selects).toHaveLength(2)

    selects[1]!.vm.$emit('update:modelValue', 'loading')
    await flushPromises()
    expect(document.body.querySelector('.el-skeleton')).toBeTruthy()

    selects[1]!.vm.$emit('update:modelValue', 'error')
    await flushPromises()
    expect(document.body.textContent).toContain('数据读取失败（演示）')

    bodyButton('重试')?.click()
    await flushPromises()
    expect(tableRows()).toHaveLength(3)

    selects[1]!.vm.$emit('update:modelValue', 'empty')
    await flushPromises()
    expect(document.body.textContent).toContain('没有匹配记录')

    selects[1]!.vm.$emit('update:modelValue', 'permission')
    await flushPromises()
    expect(document.body.textContent).toContain('当前视角不可访问')
  })
})

describe('ResourceView route resets', () => {
  it('clears the filters and the empty state when the reactive route path changes', async () => {
    render()
    await flushPromises()

    setInput(searchInput(), '不存在的记录 xyz')
    await flushPromises()
    expect(document.body.textContent).toContain('没有匹配记录')
    expect(searchInput().value).toBe('不存在的记录 xyz')

    route.path = '/domains'
    await flushPromises()

    expect(searchInput().value).toBe('')
    expect(document.body.textContent).not.toContain('没有匹配记录')
  })
})

describe('ResourceView filter controls and surface closing', () => {
  it('combines the status filter with the search box and clears both through reset', async () => {
    const wrapper = render()
    await flushPromises()

    setInput(searchInput(), '演示项目 A')
    await flushPromises()
    expect(tableRows()).toHaveLength(1)

    wrapper.findAllComponents({ name: 'ElSelect' })[0]!.vm.$emit('update:modelValue', '已完成')
    await flushPromises()
    // A 是草稿，与「已完成」冲突：两个条件同时生效
    expect(tableRows()).toHaveLength(0)
    expect(document.body.textContent).toContain('没有匹配记录')

    bodyButton('重置')?.click()
    await flushPromises()
    expect(tableRows()).toHaveLength(3)
    expect(searchInput().value).toBe('')
  })

  it('dismisses the saved notice instead of leaving a stale banner', async () => {
    render()
    await flushPromises()

    bodyButton('新增')?.click()
    await flushPromises()
    setInput(dialogInputs()[0]!, '新租户')
    bodyButton('保存本地草稿')?.click()
    await flushPromises()
    expect(document.body.textContent).toContain('已保存本地演示草稿；尚未提交后端。')

    const close = document.body.querySelector('.page-notice .el-alert__close-btn') as HTMLButtonElement
    expect(close, 'notice alert must expose a close button').toBeTruthy()
    close.click()
    await flushPromises()

    expect(document.body.textContent).not.toContain('已保存本地演示草稿；尚未提交后端。')
  })

  it('edits the extra draft fields and closes the dialog with cancel', async () => {
    const wrapper = render()
    await flushPromises()

    rowButton('演示项目 A', '编辑')?.click()
    await flushPromises()
    const dialog = wrapper.findAllComponents({ name: 'ElDialog' })[0]!
    expect(dialog.props('modelValue')).toBe(true)
    // 字段输入框（租户代码等）也要能改，不只是名称
    setInput(dialogInputs()[1]!, 'edited-code')
    // 草稿状态下拉同样走本地状态
    dialog.findAllComponents({ name: 'ElSelect' })[0]!.vm.$emit('update:modelValue', '已完成')
    await flushPromises()

    bodyButton('取消')?.click()
    await flushPromises()

    expect(dialog.props('modelValue')).toBe(false)
    // 取消不落库：名称与代码都保持原值
    expect(demo.rows('tenants')[0]).toMatchObject({ name: '演示项目 A' })
    dialog.vm.$emit('update:modelValue', false)
    await flushPromises()
  })

  it('closes the detail drawer and the guarded action dialog from their own events', async () => {
    const wrapper = render()
    await flushPromises()

    rowButton('演示项目 A', '详情')?.click()
    await flushPromises()
    const drawer = wrapper.findComponent({ name: 'ElDrawer' })
    expect(drawer.props('modelValue')).toBe(true)
    drawer.vm.$emit('close')
    await flushPromises()
    expect(drawer.props('modelValue')).toBe(false)

    bodyButton('停用')?.click()
    await flushPromises()
    const actionDialog = wrapper
      .findAllComponents({ name: 'ElDialog' })
      .find(item => item.props('title') === '停用')!
    expect(actionDialog.props('modelValue')).toBe(true)
    actionDialog.vm.$emit('close')
    await flushPromises()
    expect(actionDialog.props('modelValue')).toBe(false)

    // 再开一次，用「取消」按钮关闭（另一条关闭路径）
    bodyButton('停用')?.click()
    await flushPromises()
    bodyButton('取消')?.click()
    await flushPromises()
    expect(actionDialog.props('modelValue')).toBe(false)

    // 分页组件的当前页更新也要落到本地状态上
    const pagination = wrapper.findComponent({ name: 'ElPagination' })
    pagination.vm.$emit('update:current-page', 1)
    await flushPromises()
    expect(tableRows()).toHaveLength(3)
  })
})
