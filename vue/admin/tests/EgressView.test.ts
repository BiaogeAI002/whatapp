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
function dialogInputs(): HTMLInputElement[] {
  return Array.from(document.body.querySelectorAll('.el-dialog input')) as HTMLInputElement[]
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

    // 表单只有名称/端点/备注，不存在 URL、主机或端口输入
    expect(document.body.querySelectorAll('.el-dialog input').length).toBeGreaterThan(0)
    expect(document.body.textContent).toContain('不提供 URL、主机或端口输入')

    setInput(dialogInputs()[0]!, '新加坡出口草稿')
    bodyButton('创建本地配置')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('已创建本地出口配置，尚未连接真实网络')
    expect(operationsDemo.egressProfiles).toHaveLength(2)
    expect(operationsDemo.egressProfiles[1]).toMatchObject({
      name: '新加坡出口草稿',
      approvedEndpointId: 'endpoint-direct',
      enabled: false,
      secretConfigured: false,
      version: 1,
    })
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
    expect(document.body.textContent).toContain('页面不接受任意 URL')

    bodyButton('创建检查任务')?.click()
    await flushPromises()

    expect(operationsDemo.egressChecks).toHaveLength(1)
    expect(operationsDemo.egressChecks[0]).toMatchObject({
      targetId: 'target-provider-health',
      status: 'queued',
    })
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
