import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import PlansView from '../src/features/workspace/views/PlansView.vue'
import { commerceDemo } from '../src/features/workspace/commerceDemo'
import { perspective } from '../src/features/workspace/demo'

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(PlansView, {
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
function planCards(): HTMLElement[] {
  return Array.from(document.body.querySelectorAll('.plan-card')) as HTMLElement[]
}
function cardOf(name: string): HTMLElement | undefined {
  return planCards().find(card => card.textContent?.includes(name))
}
function searchInput(): HTMLInputElement {
  return document.body.querySelector('input[aria-label="搜索套餐"]') as HTMLInputElement
}
function setSearch(value: string) {
  const input = searchInput()
  input.value = value
  input.dispatchEvent(new Event('input'))
}

beforeEach(() => {
  commerceDemo.reset()
  perspective.role = '管理员'
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})

describe('PlansView platform gating and listing', () => {
  it('blocks non-admin perspectives before rendering any plan version', async () => {
    perspective.role = '客服'

    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('当前视角不可访问')
    expect(planCards()).toHaveLength(0)
    expect(bodyButton('创建新版本')).toBeUndefined()
  })

  it('lists only the newest version of each plan code and filters by the search box', async () => {
    // seed 里 growth 只有 v2，先发布一个有区别名称的 v3，去重断言才不会空转
    const growthV3 = commerceDemo.publishPlanVersion('plan-growth-v2', {
      name: '成长版 2027',
      description: '比 v2 更新的版本',
      entitlements: [{ feature: 'monthly_messages', label: '每月消息额度', limit: 30000 }],
    })
    expect(growthV3.version).toBe(3)

    render()
    await flushPromises()

    // 4 个版本，但每个 code 只显示最新一张卡
    expect(commerceDemo.plans).toHaveLength(4)
    expect(document.body.textContent).toContain('4 个不可变版本')
    expect(planCards()).toHaveLength(3)
    expect(document.body.textContent).toContain('入门版')
    expect(document.body.textContent).toContain('企业版')

    const growthCard = cardOf('成长版 2027')!
    expect(growthCard.textContent).toContain('v3')
    // v2 卡片的描述不应出现：同一 code 只渲染最新版本
    expect(planCards().map(card => card.textContent ?? '').join('')).not.toContain('包含营销、页面发布和更高的消息额度。')

    setSearch('成长')
    await flushPromises()

    // 搜索成长：只剩 v3 那张卡，v2 不被列出来
    expect(planCards()).toHaveLength(1)
    expect(planCards()[0]!.textContent).toContain('成长版 2027')
    expect(planCards()[0]!.textContent).toContain('v3')
    expect(planCards().map(card => card.textContent ?? '').join('')).not.toContain('入门版')
  })
})

describe('PlansView publish flow', () => {
  it('publishes a new immutable version and never writes back the active subscription', async () => {
    render()
    await flushPromises()

    const card = cardOf('成长版')!
    const publish = Array.from(card.querySelectorAll('button')).find(
      item => item.textContent?.trim() === '创建新版本',
    ) as HTMLButtonElement
    publish.click()
    await flushPromises()

    expect(document.body.textContent).toContain('创建套餐新版本')
    const nameInput = document.body.querySelector('.el-dialog input') as HTMLInputElement
    expect(nameInput.value).toBe('成长版')

    bodyButton('发布不可变版本')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('已发布本地套餐版本 v3')
    const versions = commerceDemo.plans.filter(plan => plan.code === 'growth')
    expect(versions.map(plan => plan.version).sort()).toEqual([2, 3])
    // 发布新版本不回写既有订阅：订阅仍指 v2，权益快照保持 10000
    expect(commerceDemo.subscription.planVersionId).toBe('plan-growth-v2')
    expect(
      commerceDemo.subscription.entitlementSnapshot.find(
        item => item.feature === 'monthly_messages',
      )?.limit,
    ).toBe(10000)
  })

  it('keeps the version history drawer read-only and lists every published version', async () => {
    render()
    await flushPromises()

    commerceDemo.publishPlanVersion('plan-growth-v2', {
      name: '成长版',
      description: '新版本',
      entitlements: [{ feature: 'monthly_messages', label: '每月消息额度', limit: 20000 }],
    })

    const card = cardOf('成长版')!
    const history = Array.from(card.querySelectorAll('button')).find(
      item => item.textContent?.trim() === '版本历史',
    ) as HTMLButtonElement
    history.click()
    await flushPromises()

    const items = document.body.querySelectorAll('.el-timeline-item')
    expect(items).toHaveLength(2)
    expect(document.body.textContent).toContain('成长版 v2')
    expect(document.body.textContent).toContain('成长版 v3')
    expect(document.body.textContent).toContain('已发布 · 不可修改')
    expect(Array.from(document.body.querySelectorAll('button')).some(
      item => item.textContent?.trim() === '编辑',
    )).toBe(false)
  })
})

describe('PlansView publish edges and search', () => {
  it('publishes a plan whose -1 limit becomes unlimited without rewriting the subscription', async () => {
    render()
    await flushPromises()

    const card = cardOf('成长版')!
    const openButton = Array.from(card.querySelectorAll('button')).find(
      item => item.textContent?.trim() === '创建新版本',
    ) as HTMLButtonElement
    openButton.click()
    await flushPromises()

    const limitInput = document.body.querySelector(
      '.entitlement-editor .el-input-number input',
    ) as HTMLInputElement
    expect(limitInput).toBeTruthy()
    limitInput.value = '-1'
    limitInput.dispatchEvent(new Event('input'))
    limitInput.dispatchEvent(new Event('change'))
    await flushPromises()

    bodyButton('发布不可变版本')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('已发布本地套餐版本 v3')
    const published = commerceDemo.plans.find(plan => plan.code === 'growth' && plan.version === 3)!
    expect(published.entitlements).toHaveLength(4)
    expect(published.entitlements[0]!.feature).toBe('monthly_messages')
    expect(published.entitlements[0]!.limit).toBeNull()
    expect(published.entitlements[1]!.limit).toBe(15)
    expect(planCards().map(item => item.textContent ?? '').join('')).toContain(
      '每月消息额度不限量展示',
    )
    expect(commerceDemo.subscription.planVersionId).toBe('plan-growth-v2')
  })

  it('keeps the dialog open and warns when the plan name is blank', async () => {
    render()
    await flushPromises()

    const card = cardOf('成长版')!
    const openButton = Array.from(card.querySelectorAll('button')).find(
      item => item.textContent?.trim() === '创建新版本',
    ) as HTMLButtonElement
    openButton.click()
    await flushPromises()

    const nameInput = document.body.querySelector('.el-dialog input') as HTMLInputElement
    nameInput.value = '   '
    nameInput.dispatchEvent(new Event('input'))
    await flushPromises()

    bodyButton('发布不可变版本')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('请填写套餐名称')
    expect(document.body.textContent).toContain('创建套餐新版本')
    expect(commerceDemo.plans).toHaveLength(3)
  })

  it('matches the search box against the plan code case-insensitively', async () => {
    render()
    await flushPromises()
    expect(planCards()).toHaveLength(3)

    setSearch('  GROWTH  ')
    await flushPromises()

    expect(planCards()).toHaveLength(1)
    expect(planCards()[0]!.textContent).toContain('成长版')
  })
})
