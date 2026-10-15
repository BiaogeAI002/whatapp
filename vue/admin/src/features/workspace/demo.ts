import { reactive } from 'vue'
import { pages } from './catalog'

export type DemoRow = Record<string, string>
export function filterRows(rows: DemoRow[], query: string, status: string) {
  return rows.filter(row => (!query || Object.values(row).some(value => value.toLowerCase().includes(query.toLowerCase()))) && (!status || row.status === status))
}
export function createDemoStore() {
  const data = reactive<Record<string, DemoRow[]>>({})
  function reset() {
    for (const page of pages) {
      data[page.id] = ['演示项目 A', '演示项目 B', '演示项目 C'].map((name, i) => ({
        id: `${page.id}-${i}`, name, status: ['草稿', '待处理', '已完成'][i] ?? '草稿',
        updated: '2026-10-14', ...Object.fromEntries(page.fields.map(field => [field, `${field}示例 ${i + 1}`])),
      }))
    }
  }
  reset()
  return {
    rows: (id: string) => data[id] ?? [],
    save(id: string, values: DemoRow): DemoRow {
      const row = { ...values, id: values.id || crypto.randomUUID(), updated: '本次会话', status: values.status || '草稿' }
      const rows = data[id] ?? (data[id] = [])
      const existing = rows.findIndex(item => item.id === row.id)
      if (existing >= 0) rows.splice(existing, 1, row)
      else rows.unshift(row)
      return row
    },
    reset,
  }
}
export const demo = createDemoStore()
export const perspective = reactive({ role: '管理员' })
