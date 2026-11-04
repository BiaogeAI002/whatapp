import { describe, expect, it } from 'vitest'
import { pages } from '../src/features/workspace/catalog'
import { createDemoStore, filterRows } from '../src/features/workspace/demo'
import { workspaceViews } from '../src/app/router'

describe('frontend workspace coverage', () => {
  it('covers every documented feature family with unique routes', () => {
    expect(new Set(pages.map(page => page.path)).size).toBe(pages.length)
    for (let i = 1; i <= 22; i++) {
      expect(pages.some(page => page.feature === `F${String(i).padStart(2, '0')}`)).toBe(true)
    }
    expect(pages.filter(page => page.conditional).every(page => page.reason)).toBe(true)
    expect(pages.find(page => page.id === 'visitors')?.kind).toBe('visitors')
    expect(pages.filter(page => ['plans', 'subscription', 'billing'].includes(page.id)).map(page => page.kind)).toEqual(['plans', 'subscription', 'billing'])
    expect(pages.find(page => page.id === 'egress')?.kind).toBe('egress')
    expect(pages.filter(page => ['files', 'announcements', 'dictionaries'].includes(page.id)).map(page => page.kind)).toEqual(['files', 'announcements', 'dictionaries'])
    expect(pages.filter(page => ['audit-logs', 'runtime-logs', 'notification-logs', 'jobs', 'privacy'].includes(page.id)).map(page => page.kind)).toEqual(['audit-logs', 'runtime-logs', 'notification-logs', 'jobs', 'privacy'])
    expect(pages.find(page => page.id === 'demo-shop')?.kind).toBe('demo-shop')
    expect(workspaceViews['demo-shop']).toBeTypeOf('function')
    expect(pages.find(page => page.id === 'products')?.kind).toBe('products')
    expect(workspaceViews['products']).toBeTypeOf('function')
    expect(pages.find(page => page.id === 'conversations')?.kind).toBe('conversations')
    expect(workspaceViews['conversations']).toBeTypeOf('function')
    expect(pages.find(page => page.id === 'keyword-rules')?.kind).toBe('keyword-rules')
    expect(pages.find(page => page.id === 'keyword-hits')?.kind).toBe('keyword-hits')
    expect(workspaceViews['keyword-rules']).toBeTypeOf('function')
    expect(workspaceViews['keyword-hits']).toBeTypeOf('function')
    expect(workspaceViews['message-templates']).toBeTypeOf('function')
  })
  it('isolates local draft changes and supports search/reset', () => {
    const first = createDemoStore()
    const second = createDemoStore()
    const row = first.save('contacts', { name: '本地客户', status: '草稿' })
    expect(filterRows(first.rows('contacts'), '本地客户', '')).toEqual([row])
    expect(second.rows('contacts').some(item => item.name === '本地客户')).toBe(false)
    first.save('contacts', { ...row, name: '更名客户' })
    expect(filterRows(first.rows('contacts'), '本地客户', '')).toHaveLength(0)
    first.reset()
    expect(first.rows('contacts').some(item => item.name === '更名客户')).toBe(false)
  })
})
