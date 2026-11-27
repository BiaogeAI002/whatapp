import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import SubscriptionView from '../src/features/workspace/views/SubscriptionView.vue'
import { commerceDemo } from '../src/features/workspace/commerceDemo'

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(SubscriptionView, {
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
function dialogField(label: string): HTMLElement | undefined {
  return Array.from(document.body.querySelectorAll('.el-dialog .el-form-item')).find(item =>
    item.textContent?.includes(label),
  ) as HTMLElement | undefined
}
function dialogTextInput(label: string): HTMLInputElement {
  return dialogField(label)!.querySelector('input') as HTMLInputElement
}
function dialogNumberInput(label: string): HTMLInputElement {
  return dialogField(label)!.querySelector('.el-input-number input') as HTMLInputElement
}
function setInput(element: HTMLInputElement, value: string) {
  element.value = value
  element.dispatchEvent(new Event('input'))
  element.dispatchEvent(new Event('change'))
}
function reservationRow(operationId: string) {
  return Array.from(document.body.querySelectorAll('.el-table__body tr')).find(row =>
    row.textContent?.includes(operationId),
  ) as HTMLTableRowElement | undefined
}
function rowButton(operationId: string, text: string) {
  const row = reservationRow(operationId)
  return Array.from(row?.querySelectorAll('button') ?? []).find(
    button => button.textContent?.trim() === text,
  ) as HTMLButtonElement | undefined
}
async function reserve(units?: string) {
  bodyButton('模拟预留')?.click()
  await flushPromises()
  if (units !== undefined) setInput(dialogNumberInput('数量'), units)
  bodyButton('预留')?.click()
  await flushPromises()
}

beforeEach(() => {
  commerceDemo.reset()
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})

describe('SubscriptionView quota reservations', () => {
  it('reserves quota once and reflects it in both the table and the bucket card', async () => {
    render()
    await flushPromises()

    expect(document.body.textContent).toContain('尚无本地额度预留')

    await reserve()

    expect(commerceDemo.reservations).toHaveLength(1)
    expect(commerceDemo.reservations[0]).toMatchObject({
      operationId: 'demo-operation',
      metric: 'messages',
      units: 1,
      status: 'reserved',
    })
    expect(commerceDemo.quota('messages')).toMatchObject({ limit: 10, consumed: 0, reserved: 1, remaining: 9 })
    expect(reservationRow('demo-operation')?.textContent).toContain('reserved')
    expect(bodyButton('模拟预留')).toBeDefined()
  })

  it('rejects the same operation id with different units and keeps a single reservation', async () => {
    render()
    await flushPromises()

    await reserve()
    await reserve('3')

    expect(commerceDemo.reservations).toHaveLength(1)
    expect(document.body.textContent).toContain('同一操作的额度参数冲突')
    expect(commerceDemo.quota('messages').reserved).toBe(1)
  })

  it('settles a reservation as consumed through the production state machine', async () => {
    render()
    await flushPromises()

    await reserve()
    rowButton('demo-operation', '消费')?.click()
    await flushPromises()

    expect(commerceDemo.reservations[0]).toMatchObject({ status: 'consumed' })
    expect(commerceDemo.quota('messages')).toMatchObject({ consumed: 1, reserved: 0, remaining: 9 })
    expect(rowButton('demo-operation', '消费')).toBeUndefined()
    expect(reservationRow('demo-operation')?.textContent).toContain('终态只读')
  })

  it('moves an unknown result to reconciliation and refuses further transitions', async () => {
    render()
    await flushPromises()

    await reserve()
    rowButton('demo-operation', '未知结果')?.click()
    await flushPromises()

    expect(commerceDemo.reservations[0]).toMatchObject({ status: 'reconciliation_required' })
    // 未知结果保留预留，不擅自消费或释放
    expect(commerceDemo.quota('messages')).toMatchObject({ consumed: 0, reserved: 1, remaining: 9 })
    expect(reservationRow('demo-operation')?.textContent).toContain('终态只读')
    expect(() => commerceDemo.settleReservation(commerceDemo.reservations[0]!.id, 'released')).toThrow(
      '需要人工对账',
    )
  })
})

describe('SubscriptionView reservation dialogs and release', () => {
  it('releases a reservation back to the bucket instead of consuming it', async () => {
    render()
    await flushPromises()

    await reserve()
    rowButton('demo-operation', '释放')?.click()
    await flushPromises()

    expect(commerceDemo.reservations[0]).toMatchObject({ status: 'released' })
    // 释放把预留还回桶里，不是算成消费
    expect(commerceDemo.quota('messages')).toMatchObject({ consumed: 0, reserved: 0, remaining: 10 })
    expect(reservationRow('demo-operation')?.textContent).toContain('终态只读')
    expect(rowButton('demo-operation', '释放')).toBeUndefined()
  })

  it('cancels the reserve dialog without creating a reservation or a success toast', async () => {
    render()
    await flushPromises()

    bodyButton('模拟预留')?.click()
    await flushPromises()
    bodyButton('取消')?.click()
    await flushPromises()

    expect(commerceDemo.reservations).toHaveLength(0)
    expect(document.body.textContent).toContain('尚无本地额度预留')
    expect(
      Array.from(document.body.querySelectorAll('.el-message'))
        .map(node => node.textContent ?? '')
        .join(''),
    ).not.toContain('已创建本地额度预留')
  })

  it('reserves against the metric and operation id chosen in the dialog', async () => {
    const wrapper = render()
    await flushPromises()

    bodyButton('模拟预留')?.click()
    await flushPromises()
    wrapper.findAllComponents({ name: 'ElSelect' })[0]!.vm.$emit('update:modelValue', 'exports')
    await flushPromises()
    setInput(dialogTextInput('操作 ID'), 'import-batch-7')
    bodyButton('预留')?.click()
    await flushPromises()

    expect(commerceDemo.reservations[0]).toMatchObject({
      metric: 'exports',
      operationId: 'import-batch-7',
      units: 1,
    })
    // exports 桶原有 1 条预留，再 +1；messages 桶未被动
    expect(commerceDemo.quota('exports').reserved).toBe(2)
    expect(commerceDemo.quota('messages').reserved).toBe(0)
  })

  it('cancels the schedule dialog without creating a subscription change', async () => {
    render()
    await flushPromises()

    bodyButton('计划变更')?.click()
    await flushPromises()
    bodyButton('取消')?.click()
    await flushPromises()

    expect(commerceDemo.subscriptionChanges).toHaveLength(0)
    expect(
      Array.from(document.body.querySelectorAll('.el-message'))
        .map(node => node.textContent ?? '')
        .join(''),
    ).not.toContain('已创建本地订阅变更')
  })

  it('closes the reserve and schedule dialogs when the dialog itself reports a close', async () => {
    const wrapper = render()
    await flushPromises()

    bodyButton('模拟预留')?.click()
    await flushPromises()
    let dialogs = wrapper.findAllComponents({ name: 'ElDialog' })
    dialogs[0]!.vm.$emit('update:modelValue', false)
    await flushPromises()
    expect(dialogs[0]!.props('modelValue')).toBe(false)

    bodyButton('计划变更')?.click()
    await flushPromises()
    dialogs = wrapper.findAllComponents({ name: 'ElDialog' })
    const schedule = dialogs[dialogs.length - 1]!
    schedule.vm.$emit('update:modelValue', false)
    await flushPromises()
    expect(schedule.props('modelValue')).toBe(false)

    // 关闭对话框不等于创建：两个本地集合都必须为空
    expect(commerceDemo.reservations).toHaveLength(0)
    expect(commerceDemo.subscriptionChanges).toHaveLength(0)
  })

  it('schedules the plan and date range chosen in the schedule dialog', async () => {
    const wrapper = render()
    await flushPromises()

    bodyButton('计划变更')?.click()
    await flushPromises()
    wrapper.findAllComponents({ name: 'ElSelect' })[0]!.vm.$emit('update:modelValue', 'plan-starter-v1')
    const dates = wrapper.findAllComponents({ name: 'ElDatePicker' })
    dates[0]!.vm.$emit('update:modelValue', '2027-01-05')
    dates[1]!.vm.$emit('update:modelValue', '2027-03-05')
    await flushPromises()

    bodyButton('创建变更')?.click()
    await flushPromises()

    expect(commerceDemo.subscriptionChanges[0]).toMatchObject({
      planVersionId: 'plan-starter-v1',
      startsAt: '2027-01-05',
      endsAt: '2027-03-05',
      status: 'scheduled',
    })
    // 当前订阅不被改动：变更只是待生效计划
    expect(commerceDemo.subscription).toMatchObject({ planName: '成长版', planVersion: 2 })
  })
})

describe('SubscriptionView subscription changes', () => {
  it('schedules a future change without touching the active subscription', async () => {
    render()
    await flushPromises()

    bodyButton('计划变更')?.click()
    await flushPromises()
    bodyButton('创建变更')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('已创建本地订阅变更')
    expect(commerceDemo.subscriptionChanges).toHaveLength(1)
    expect(commerceDemo.subscriptionChanges[0]).toMatchObject({
      planName: '企业版 v1',
      startsAt: '2026-11-01',
      endsAt: '2026-12-01',
      status: 'scheduled',
    })
    // 当前订阅仍是成长版 v2，变更只是待生效计划
    expect(commerceDemo.subscription).toMatchObject({ planName: '成长版', planVersion: 2 })

    const changeTab = Array.from(document.body.querySelectorAll('.el-tabs__item')).find(item =>
      item.textContent?.includes('订阅变更'),
    ) as HTMLElement
    changeTab.click()
    await flushPromises()

    expect(document.body.textContent).toContain('待生效')
    expect(document.body.textContent).toContain('企业版 v1')
  })
})
