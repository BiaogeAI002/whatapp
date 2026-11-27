import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import EgressView from '../src/features/workspace/views/EgressView.vue'
import { operationsDemo } from '../src/features/workspace/operationsDemo'

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(EgressView, {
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
function visibleDialog(): HTMLElement {
  const dialogs = Array.from(document.body.querySelectorAll('.el-dialog')) as HTMLElement[]
  return dialogs.find(dialog => {
    const overlay = dialog.closest('.el-overlay') as HTMLElement | null
    return !!overlay && overlay.style.display !== 'none'
  })!
}
function dialogControls(): string[] {
  return Array.from(visibleDialog().querySelectorAll('input, textarea')).map(element => {
    const item = element.closest('.el-form-item')
    const label = item?.querySelector('.el-form-item__label')?.textContent?.trim() ?? '(未命名)'
    return `${label}:${element.tagName === 'TEXTAREA' ? 'textarea' : 'input'}`
  })
}
function dialogInputs(): HTMLInputElement[] {
  return Array.from(visibleDialog().querySelectorAll('input')) as HTMLInputElement[]
}
function openDialogSelect(index = 0) {
  const dialog = visibleDialog()
  // 必须是真正的选择器，不能是「同名自由文本框」
  expect(dialog.querySelectorAll('.el-select').length).toBeGreaterThan(index)
  const wrapper = dialog.querySelectorAll('.el-select__wrapper')[index] as HTMLElement
  wrapper.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
  wrapper.dispatchEvent(new MouseEvent('click', { bubbles: true }))
}
function openedOptions(): string[] {
  const dropdowns = Array.from(document.body.querySelectorAll('.el-select-dropdown')) as HTMLElement[]
  const open = dropdowns.filter(dropdown => {
    const popper = dropdown.closest('.el-popper') as HTMLElement | null
    return !popper || popper.style.display !== 'none'
  })
  const current = open.at(-1)
  return Array.from(current?.querySelectorAll('.el-select-dropdown__item') ?? []).map(
    item => item.textContent?.trim() ?? '',
  )
}
function clickOption(text: string) {
  const option = Array.from(document.body.querySelectorAll('.el-select-dropdown__item')).find(
    item => item.textContent?.trim() === text,
  ) as HTMLElement
  option.dispatchEvent(new MouseEvent('click', { bubbles: true }))
}
function setInput(element: HTMLInputElement, value: string) {
  element.value = value
  element.dispatchEvent(new Event('input'))
}

beforeEach(() => {
  operationsDemo.reset()
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})

describe('EgressView usage summary', () => {
  it('renders the local usage totals and the DEC07 warning instead of claiming a real proxy', async () => {
    render()
    await flushPromises()

    const text = document.body.textContent ?? ''
    // 36 次本地虚构检查：33 成功 / 3 失败 / 92%
    expect(text).toContain('36')
    expect(text).toContain('33')
    expect(text).toContain('92%')
    expect(text).toContain('DEC07 尚未确认：本页不会建立代理连接或发起真实网络请求')
    expect(text).toContain('不代表供应商收入')
  })
})

describe('EgressView profiles', () => {
  it('creates a profile only from an approved endpoint and never asks for a URL', async () => {
    render()
    await flushPromises()

    expect(operationsDemo.egressProfiles).toHaveLength(1)

    bodyButton('新增出口配置')?.click()
    await flushPromises()

    // 弹窗里实际可编辑的控件必须恰好是「名称 + 批准端点 + 备注」，多一个可输入地址的控件就失败
    expect(dialogControls()).toEqual(['配置名称:input', '批准端点:input', '备注:textarea'])
    expect(document.body.textContent).toContain('不提供 URL、主机或端口输入')
    // 端点只能来自批准清单
    expect(operationsDemo.approvedEndpoints.map(item => item.id)).toEqual([
      'endpoint-direct',
      'endpoint-ap-sg',
      'endpoint-eu-de',
    ])

    // 端点必须从批准清单里选：打开选择器读实际展示的选项，而不是只看 store
    openDialogSelect(0)
    await flushPromises()
    expect(openedOptions()).toEqual([
      '默认直接连接 · direct',
      '新加坡受控出口 · http',
      '德国受控出口 · socks5',
    ])

    // 选一个非默认项（需要秘密写入的端点）
    clickOption('新加坡受控出口 · http')
    await flushPromises()
    expect(document.body.textContent).toContain('秘密写入')

    const inputs = dialogInputs()
    setInput(inputs[0]!, '新加坡出口草稿')
    setInput(inputs[2]!, 'secret-value')
    bodyButton('创建本地配置')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('已创建本地出口配置，尚未连接真实网络')
    expect(operationsDemo.egressProfiles).toHaveLength(2)
    const created = operationsDemo.egressProfiles[1]!
    expect(created).toMatchObject({
      name: '新加坡出口草稿',
      approvedEndpointId: 'endpoint-ap-sg',
      endpointLabel: '新加坡受控出口',
      enabled: false,
      secretConfigured: true,
      version: 1,
    })
    expect(operationsDemo.approvedEndpoints.map(item => item.id)).toContain(created.approvedEndpointId)
  })

  it('toggles the enable switch with the current version and reports the bump', async () => {
    render()
    await flushPromises()

    const before = operationsDemo.egressProfiles[0]!
    expect(before.enabled).toBe(true)

    const toggle = document.body.querySelector('.el-switch') as HTMLElement
    toggle.click()
    await flushPromises()

    expect(document.body.textContent).toContain('已更新本地启用状态')
    expect(operationsDemo.egressProfiles[0]).toMatchObject({ enabled: false, version: 2 })
  })
})

describe('EgressView health checks', () => {
  it('walks a fixed-target check queued → running → healthy and never accepts a free URL', async () => {
    render()
    await flushPromises()

    bodyButton('健康检查')?.click()
    await flushPromises()
    expect(document.body.textContent).toContain('创建固定目标健康检查')
    // 健康检查弹窗只允许一个「批准检查目标」选择器，不允许任何自由输入的目标地址
    expect(dialogControls()).toEqual(['批准检查目标:input'])
    expect(document.body.textContent).toContain('页面不接受任意 URL')
    expect(operationsDemo.approvedTargets.map(item => item.id)).toEqual([
      'target-provider-health',
      'target-public-page',
    ])

    // 目标必须从批准目标里选：打开选择器读实际展示的选项
    openDialogSelect(0)
    await flushPromises()
    expect(openedOptions()).toEqual([
      '企业提供商健康端点 · 固定健康检查',
      '公开页面可用性端点 · 固定发布检查',
    ])
    clickOption('公开页面可用性端点 · 固定发布检查')
    await flushPromises()

    bodyButton('创建检查任务')?.click()
    await flushPromises()

    expect(operationsDemo.egressChecks).toHaveLength(1)
    expect(operationsDemo.egressChecks[0]).toMatchObject({
      targetId: 'target-public-page',
      status: 'queued',
    })
    expect(operationsDemo.approvedTargets.map(item => item.id)).toContain(
      operationsDemo.egressChecks[0]!.targetId,
    )
    expect(document.body.textContent).toContain('等待中')

    bodyButton('推进演示')?.click()
    await flushPromises()
    expect(operationsDemo.egressChecks[0]).toMatchObject({ status: 'running' })
    expect(document.body.textContent).toContain('检查中')

    bodyButton('推进演示')?.click()
    await flushPromises()
    expect(operationsDemo.egressChecks[0]).toMatchObject({
      status: 'completed',
      result: 'healthy',
      durationMs: 184,
    })
    expect(document.body.textContent).toContain('健康')
    expect(document.body.textContent).toContain('终态只读')
  })
})
