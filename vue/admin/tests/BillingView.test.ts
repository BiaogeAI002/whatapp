import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import BillingView from '../src/features/workspace/views/BillingView.vue'
import { commerceDemo } from '../src/features/workspace/commerceDemo'

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(BillingView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}
function rowButton(text: string, button: string) {
  const row = Array.from(document.body.querySelectorAll('.el-table__body tr')).find(item =>
    item.textContent?.includes(text),
  ) as HTMLTableRowElement | undefined
  return Array.from(row?.querySelectorAll('button') ?? []).find(
    item => item.textContent?.trim() === button,
  ) as HTMLButtonElement | undefined
}
function bodyButton(text: string) {
  return Array.from(document.body.querySelectorAll('button')).find(
    item => item.textContent?.trim() === text,
  ) as HTMLButtonElement | undefined
}

beforeEach(() => {
  commerceDemo.reset()
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})

describe('BillingView totals', () => {
  it('keeps currencies separate instead of summing them into one number', async () => {
    render()
    await flushPromises()

    const text = document.body.textContent ?? ''
    // CNY 12840 + USD 2599 分币，两个币种各自一张合计卡
    expect(text).toContain('CNY 独立合计')
    expect(text).toContain('USD 独立合计')
    expect(text).toContain('¥128.40')
    expect(text).toContain('$25.99')
    expect(text).toContain('不同币种不相加')
    expect(commerceDemo.billingTotals()).toEqual({ CNY: 12840, USD: 2599 })
  })

  it('labels the platform estimate and provider actual statements distinctly', async () => {
    render()
    await flushPromises()

    const text = document.body.textContent ?? ''
    expect(text).toContain('平台估算')
    expect(text).toContain('供应商实际')
    expect(text).toContain('已出具')
    expect(text).toContain('估算中')
  })
})

describe('BillingView statement detail', () => {
  it('shows the snapshot detail without offering any payment entry', async () => {
    render()
    await flushPromises()

    rowButton('2026-10', '详情')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('账单详情')
    expect(document.body.textContent).toContain('未提供真实付款入口')
    expect(document.body.textContent).toContain('后续改价不会改变本账单快照')
  })
})

describe('BillingView export jobs', () => {
  it('walks a billing export queued → completed and refuses to advance a terminal job', async () => {
    const wrapper = render()
    await flushPromises()

    expect(commerceDemo.billingExports).toHaveLength(0)

    rowButton('2026-10', '导出')?.click()
    await flushPromises()

    expect(commerceDemo.billingExports).toHaveLength(1)
    expect(commerceDemo.billingExports[0]).toMatchObject({ status: 'queued' })
    expect(document.body.textContent).toContain('已创建本地账单导出任务')
    expect(document.body.textContent).toContain('等待中')
    expect(wrapper.text()).not.toContain('真实下载待接入')

    bodyButton('推进演示')?.click()
    await flushPromises()

    expect(commerceDemo.billingExports[0]).toMatchObject({ status: 'completed' })
    expect(document.body.textContent).toContain('已完成')
    expect(document.body.textContent).toContain('真实下载待接入')
    // 终态不可再推进：页面按钮消失，store 层再推也要抛错
    expect(bodyButton('推进演示')).toBeUndefined()
    expect(() => commerceDemo.completeBillingExport(commerceDemo.billingExports[0]!.id)).toThrow(
      '终态导出任务不能再次推进',
    )
  })
})
