import { nextTick, watch } from 'vue'
import { describe, expect, it } from 'vitest'
import { createVisitorDemo } from '../src/features/workspace/visitorDemo'

const now = '2026-10-15T18:00:00.000Z'

describe('visitor presence and privacy demo', () => {
  it('deduplicates multiple tabs into one visitor and expires stale heartbeats', () => {
    const store = createVisitorDemo()

    expect(store.presenceOf('visitor-101', now)).toBe('online')
    expect(store.activeTabCount('visitor-101', now)).toBe(1)
    expect(store.summary(now)).toEqual({ online: 2, offline: 2, abnormal: 1, activeTabs: 2 })

    expect(store.summary('2026-10-15T18:02:00.000Z')).toEqual({ online: 0, offline: 4, abnormal: 1, activeTabs: 0 })
  })

  it('filters visitors by presence, publication and allowed search fields', () => {
    const store = createVisitorDemo()

    expect(store.filterVisitors({ query: '', presence: 'online', publicationId: '' }, now).map(item => item.id)).toEqual(['visitor-101', 'visitor-103'])
    expect(store.filterVisitors({ query: 'support', presence: '', publicationId: 'publication-support' }, now).map(item => item.id)).toEqual(['visitor-101', 'visitor-103'])
    expect(store.filterVisitors({ query: '203.0.113', presence: '', publicationId: '' }, now).map(item => item.id)).toEqual(['visitor-101'])
  })

  it('hides optional analytics profile fields without consent', () => {
    const store = createVisitorDemo()
    const detail = store.detail('visitor-103', now)

    expect(detail.analyticsConsent).toBe('not_granted')
    expect(detail.deviceType).toBeNull()
    expect(detail.browserFamily).toBeNull()
    expect(detail.country).toBeNull()
    expect(detail.network).toBeNull()
    expect(store.copyableDetails('visitor-103', now)).not.toContain('IP')
    expect(store.copyableDetails('visitor-103', now)).not.toContain('token')
  })

  it('pauses only the management subscription without changing visitor presence', () => {
    const store = createVisitorDemo()

    store.setMonitoring(false)

    expect(store.monitoring).toEqual({ enabled: false, transport: 'paused', refreshedAt: '2026-10-15 10:00:00' })
    expect(store.presenceOf('visitor-101', now)).toBe('online')
    expect(store.visitors.find(item => item.id === 'visitor-101')?.tabs.some(tab => tab.revoked)).toBe(false)
  })
})

describe('visitor invitation and termination demo', () => {
  it('creates an invitation that remains controlled by the visitor', () => {
    const store = createVisitorDemo()
    const invitation = store.invite('visitor-101')

    expect(invitation.status).toBe('pending')
    expect(invitation.notice).toContain('访客自主')
    expect(() => store.invite('visitor-101')).toThrow('待处理邀请')

    store.resolveInvitation(invitation.id, 'accepted')
    expect(invitation.status).toBe('accepted')
    expect(() => store.resolveInvitation(invitation.id, 'rejected')).toThrow('终态')
  })

  it('terminates only the site session with version protection and revokes every tab', () => {
    const store = createVisitorDemo()
    const visitor = store.visitors.find(item => item.id === 'visitor-101')!

    expect(() => store.terminate(visitor.id, visitor.version - 1, '演示')).toThrow('版本')
    store.terminate(visitor.id, visitor.version, '用户请求关闭本站会话')

    expect(visitor.status).toBe('terminated')
    expect(visitor.tabs.every(tab => tab.revoked)).toBe(true)
    expect(visitor.terminationReason).toBe('用户请求关闭本站会话')
    expect(store.presenceOf(visitor.id, now)).toBe('offline')
    expect(() => store.terminate(visitor.id, visitor.version, '重复关闭')).toThrow('已终止')
  })

  it('notifies reactive consumers and resets local actions', async () => {
    const store = createVisitorDemo()
    const invitationCounts: number[] = []
    const stop = watch(() => store.invitations.length, value => invitationCounts.push(value))

    store.invite('visitor-101')
    await nextTick()
    store.reset()
    await nextTick()
    stop()

    expect(invitationCounts).toEqual([1, 0])
    expect(store.monitoring.enabled).toBe(true)
  })
})
