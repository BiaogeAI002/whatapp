import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { analyticsDemo } from '../src/features/workspace/analyticsDemo'

vi.mock('vue-router', async () => {
  const { route } = await import('./helpers/reactiveRoute')
  return { useRoute: () => route }
})

import AnalyticsView from '../src/features/workspace/views/AnalyticsView.vue'
import { route } from './helpers/reactiveRoute'

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(AnalyticsView, {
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
function searchInput(): HTMLInputElement {
  return document.body.querySelector('input[aria-label="搜索访问明细"]') as HTMLInputElement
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
function selectByLabel(wrapper: VueWrapper, label: string) {
  const found = wrapper
    .findAllComponents({ name: 'ElSelect' })
    .find(item => item.element.querySelector(`input[aria-label="${label}"]`))
  if (!found) throw new Error(`select not found: ${label}`)
  return found
}
function jobButton(dataset: string, label: string) {
  const article = Array.from(document.body.querySelectorAll('.export-job-list article')).find(
    item => item.textContent?.includes(dataset),
  )
  return Array.from(article?.querySelectorAll('button') ?? []).find(
    item => item.textContent?.trim() === label,
  ) as HTMLButtonElement | undefined
}

beforeEach(() => {
  analyticsDemo.reset()
  route.path = '/analytics'
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})

describe('AnalyticsView overview', () => {
  it('renders the four demo KPIs and marks uncomputable values instead of inventing zero', async () => {
    render()
    await flushPromises()

    const text = document.body.textContent ?? ''
    expect(text).toContain('浏览量')
    expect(text).toContain('独立访客')
    expect(text).toContain('本站咨询')
    expect(text).toContain('访客转咨询')
    expect(text).toContain('虚构演示口径')
    // KPI 是演示口径，不是真实统计承诺
    expect(text).toContain('所有指标和访问记录均为虚构演示')
    // 趋势图必须有可访问名称与数据表兜底，不是纯图形
    expect(document.body.querySelector('svg title')?.textContent).toBe('按日浏览量趋势')
    expect(text).toContain('浏览趋势数据')
  })
})

describe('AnalyticsView export jobs', () => {
  it('walks an export job queued → running → completed and never offers a file before the API exists', async () => {
    render()
    await flushPromises()

    bodyButton('创建导出任务')?.click()
    await flushPromises()

    expect(analyticsDemo.exports[0]).toMatchObject({ dataset: '分析概览', status: 'queued', progress: 0 })
    const newJob = Array.from(document.body.querySelectorAll('.export-job-list article')).find(
      item => item.textContent?.includes('分析概览'),
    )!
    expect(newJob.textContent).toContain('等待中')
    // 未完成任务不得出现文件入口；种子里的已完成任务另有自己的入口
    expect(newJob.textContent).not.toContain('文件入口待接入')

    bodyButton('推进演示')?.click()
    await flushPromises()
    expect(analyticsDemo.exports[0]).toMatchObject({ status: 'running' })
    expect(document.body.textContent).toContain('处理中')

    bodyButton('推进演示')?.click()
    await flushPromises()
    expect(analyticsDemo.exports[0]).toMatchObject({ status: 'completed', progress: 100 })
    expect(document.body.textContent).toContain('已完成')
    expect(document.body.textContent).toContain('文件入口待接入')
  })
})

describe('AnalyticsView visits', () => {
  it('lists only consented visit rows and shows the empty state when the search matches nothing', async () => {
    route.path = '/visit-records'
    render()
    await flushPromises()

    expect(document.body.textContent).toContain('访问明细')
    const rows = tableRows()
    // 已同意分析的访问必须在列表里；未同意的 /help 一条都不能出现
    expect(rows.some(row => row.includes('/support'))).toBe(true)
    expect(rows.some(row => row.includes('/help'))).toBe(false)
    expect(rows).toHaveLength(3)

    setInput(searchInput(), '不存在的路径 xyz')
    await flushPromises()

    expect(tableRows()).toHaveLength(0)
    expect(document.body.textContent).toContain('没有匹配的访问记录')
  })
})

describe('AnalyticsView pivot', () => {
  it('builds a bounded pivot matrix with a caption instead of a bare chart', async () => {
    route.path = '/pivot'
    render()
    await flushPromises()

    expect(document.body.textContent).toContain('透视结果')
    expect(document.body.textContent).toContain('浏览量透视矩阵')
    expect(document.body.querySelectorAll('.pivot-table-wrapper tbody tr').length).toBeGreaterThan(0)
    // 没有数据的行列交叉只能显示不可计算，不能补 0
    expect(document.body.textContent).toContain('不可计算')
  })
})

describe('AnalyticsView state preview, dataset naming and filters', () => {
  it('switches through loading, error and empty previews and recovers to data', async () => {
    const wrapper = render()
    await flushPromises()

    const state = selectByLabel(wrapper, '预览分析页面状态')
    state.vm.$emit('update:modelValue', 'loading')
    await flushPromises()
    expect(document.body.querySelector('.el-skeleton')).not.toBeNull()
    expect(wrapper.text()).not.toContain('访客转咨询')

    state.vm.$emit('update:modelValue', 'error')
    await flushPromises()
    expect(document.body.textContent).toContain('分析数据读取失败（演示）')
    bodyButton('重试')?.click()
    await flushPromises()
    expect(document.body.textContent).toContain('访客转咨询')

    state.vm.$emit('update:modelValue', 'empty')
    await flushPromises()
    expect(document.body.textContent).toContain('当前范围没有可计算数据')
    bodyButton('查看示例数据')?.click()
    await flushPromises()
    expect(document.body.textContent).toContain('访客转咨询')
  })

  it('names the export dataset after the current mode and cancels a queued job', async () => {
    route.path = '/visit-records'
    const visits = render()
    await flushPromises()

    bodyButton('创建导出任务')?.click()
    await flushPromises()
    expect(analyticsDemo.exports[0]).toMatchObject({ dataset: '访问明细', status: 'queued' })

    jobButton('访问明细', '取消')?.click()
    await flushPromises()
    expect(analyticsDemo.exports[0]).toMatchObject({ status: 'cancelled' })
    expect(document.body.textContent).toContain('已取消')

    visits.unmount()
    route.path = '/pivot'
    render()
    await flushPromises()
    bodyButton('创建导出任务')?.click()
    await flushPromises()
    expect(analyticsDemo.exports[0]).toMatchObject({ dataset: '数据透视' })
  })

  it('clears the overview and visit filters back to the full demo data', async () => {
    const overview = render()
    await flushPromises()
    selectByLabel(overview, '设备筛选').vm.$emit('update:modelValue', 'mobile')
    await flushPromises()
    expect(document.body.textContent).toContain('手机')
    bodyButton('重置')?.click()
    await flushPromises()
    expect(document.body.textContent).toContain('全部设备')
    overview.unmount()

    route.path = '/visit-records'
    const visits = render()
    await flushPromises()
    expect(tableRows()).toHaveLength(3)
    selectByLabel(visits, '访问设备筛选').vm.$emit('update:modelValue', 'mobile')
    await flushPromises()
    expect(tableRows().length).toBeGreaterThan(0)
    expect(tableRows().length).toBeLessThan(3)
    bodyButton('重置')?.click()
    await flushPromises()
    expect(tableRows()).toHaveLength(3)
  })

  it('warns instead of rendering a matrix when row and column dimensions match', async () => {
    route.path = '/pivot'
    const wrapper = render()
    await flushPromises()

    const selects = wrapper.findAllComponents({ name: 'ElSelect' })
    selects[1].vm.$emit('update:modelValue', 'device')
    await flushPromises()
    expect(document.body.textContent).toContain('行维度和列维度必须不同')
    expect(document.body.querySelector('.pivot-table-wrapper')).toBeNull()

    selects[1].vm.$emit('update:modelValue', 'source')
    await flushPromises()
    expect(document.body.querySelector('.pivot-table-wrapper')).not.toBeNull()
    expect(document.body.textContent).toContain('浏览量透视矩阵')
  })

  it('opens the visit detail drawer with consent-aware fields', async () => {
    route.path = '/visit-records'
    render()
    await flushPromises()

    const detail = Array.from(document.body.querySelectorAll('.el-table__body button')).find(
      item => item.textContent?.trim() === '详情',
    ) as HTMLButtonElement | undefined
    detail?.click()
    await flushPromises()

    const drawer = document.body.querySelector('.el-drawer')
    expect(drawer).not.toBeNull()
    expect(drawer!.textContent).toContain('访问记录详情')
    expect(drawer!.textContent).toContain('已同意')
    expect(drawer!.textContent).toContain('203.0.113.0/24')
  })
})

describe('AnalyticsView route resets', () => {
  it('closes the open visit detail when the reactive route path changes', async () => {
    route.path = '/visit-records'
    render()
    await flushPromises()

    const detail = Array.from(document.body.querySelectorAll('.el-table__body button')).find(
      item => item.textContent?.trim() === '详情',
    ) as HTMLButtonElement | undefined
    expect(detail, 'visit detail button must exist').toBeTruthy()
    detail!.click()
    await flushPromises()

    const overlay = document.body.querySelector('.el-overlay') as HTMLElement | null
    expect(overlay, 'drawer overlay must be rendered').toBeTruthy()
    expect(overlay!.style.display).not.toBe('none')

    route.path = '/pivot'
    await flushPromises()

    expect(overlay!.style.display).toBe('none')
  })
})
