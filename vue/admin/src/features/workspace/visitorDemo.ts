import { reactive } from 'vue'

export type VisitorPresence = 'online' | 'offline'
export type VisitorStatus = 'active' | 'terminated'
export type InvitationStatus = 'pending' | 'accepted' | 'rejected' | 'cancelled'

export interface VisitorTab {
  id: string
  lastSeenAt: string
  visible: boolean
  revoked: boolean
}

export interface VisitorSession {
  id: string
  label: string
  publicationId: string
  publicationName: string
  currentPath: string
  startedAt: string
  lastSeenAt: string
  analyticsConsent: 'granted' | 'not_granted'
  deviceType: string | null
  browserFamily: string | null
  country: string | null
  network: string | null
  referrerOrigin: string | null
  connectionHealth: 'normal' | 'degraded'
  status: VisitorStatus
  version: number
  terminationReason?: string
  tabs: VisitorTab[]
}

export interface ServiceInvitation {
  id: string
  visitorId: string
  status: InvitationStatus
  createdAt: string
  expiresAt: string
  notice: string
}

export interface VisitorFilters {
  query: string
  presence: string
  publicationId: string
}

const referenceNow = '2026-10-15T18:00:00.000Z'
const presenceTimeoutMs = 60_000

const visitorSeeds: VisitorSession[] = [
  {
    id: 'visitor-101', label: '访客 8F2A', publicationId: 'publication-support', publicationName: '客服门户', currentPath: '/support',
    startedAt: '2026-10-15T17:42:00.000Z', lastSeenAt: '2026-10-15T17:59:40.000Z', analyticsConsent: 'granted',
    deviceType: '手机', browserFamily: 'Chrome', country: '新加坡', network: '203.0.113.0/24', referrerOrigin: 'https://search.example',
    connectionHealth: 'normal', status: 'active', version: 4,
    tabs: [
      { id: 'tab-a', lastSeenAt: '2026-10-15T17:59:40.000Z', visible: true, revoked: false },
      { id: 'tab-b', lastSeenAt: '2026-10-15T17:57:00.000Z', visible: false, revoked: false },
    ],
  },
  {
    id: 'visitor-102', label: '访客 3C91', publicationId: 'publication-brand', publicationName: '品牌叙事', currentPath: '/about',
    startedAt: '2026-10-15T17:20:00.000Z', lastSeenAt: '2026-10-15T17:55:20.000Z', analyticsConsent: 'granted',
    deviceType: '桌面', browserFamily: 'Safari', country: '日本', network: '198.51.100.0/24', referrerOrigin: 'https://partner.example',
    connectionHealth: 'normal', status: 'active', version: 2,
    tabs: [{ id: 'tab-c', lastSeenAt: '2026-10-15T17:55:20.000Z', visible: false, revoked: false }],
  },
  {
    id: 'visitor-103', label: '访客 A740', publicationId: 'publication-support', publicationName: '客服门户', currentPath: '/support/help',
    startedAt: '2026-10-15T17:51:00.000Z', lastSeenAt: '2026-10-15T17:59:45.000Z', analyticsConsent: 'not_granted',
    deviceType: null, browserFamily: null, country: null, network: null, referrerOrigin: null,
    connectionHealth: 'normal', status: 'active', version: 1,
    tabs: [{ id: 'tab-d', lastSeenAt: '2026-10-15T17:59:45.000Z', visible: true, revoked: false }],
  },
  {
    id: 'visitor-104', label: '访客 D119', publicationId: 'publication-catalog', publicationName: '产品目录', currentPath: '/products',
    startedAt: '2026-10-15T16:58:00.000Z', lastSeenAt: '2026-10-15T17:57:30.000Z', analyticsConsent: 'granted',
    deviceType: '手机', browserFamily: null, country: '未知', network: '2001:db8:1200::/48', referrerOrigin: null,
    connectionHealth: 'degraded', status: 'active', version: 3,
    tabs: [{ id: 'tab-e', lastSeenAt: '2026-10-15T17:57:30.000Z', visible: false, revoked: false }],
  },
]

export function createVisitorDemo() {
  const state = reactive({
    visitors: cloneVisitors(visitorSeeds),
    invitations: [] as ServiceInvitation[],
    monitoring: { enabled: true, transport: 'connected' as 'connected' | 'reconnecting' | 'paused', refreshedAt: '2026-10-15 10:00:00' },
  })

  const api = Object.assign(state, {
    presenceOf(visitorId: string, now = referenceNow): VisitorPresence {
      const visitor = findVisitor(visitorId)
      if (visitor.status === 'terminated') return 'offline'
      return activeTabs(visitor, now).length ? 'online' : 'offline'
    },
    activeTabCount(visitorId: string, now = referenceNow) {
      return activeTabs(findVisitor(visitorId), now).length
    },
    summary(now = referenceNow) {
      return {
        online: state.visitors.filter(visitor => api.presenceOf(visitor.id, now) === 'online').length,
        offline: state.visitors.filter(visitor => api.presenceOf(visitor.id, now) === 'offline').length,
        abnormal: state.visitors.filter(visitor => visitor.connectionHealth === 'degraded' && visitor.status !== 'terminated').length,
        activeTabs: state.visitors.reduce((total, visitor) => total + api.activeTabCount(visitor.id, now), 0),
      }
    },
    filterVisitors(filters: VisitorFilters, now = referenceNow) {
      const query = filters.query.trim().toLocaleLowerCase()
      return state.visitors.filter(visitor => {
        const searchable = [visitor.id, visitor.label, visitor.publicationName, visitor.currentPath]
        if (visitor.analyticsConsent === 'granted') searchable.push(visitor.network ?? '', visitor.country ?? '', visitor.browserFamily ?? '')
        return (!query || searchable.some(value => value.toLocaleLowerCase().includes(query)))
          && (!filters.presence || api.presenceOf(visitor.id, now) === filters.presence)
          && (!filters.publicationId || visitor.publicationId === filters.publicationId)
      })
    },
    detail(visitorId: string, now = referenceNow) {
      const visitor = findVisitor(visitorId)
      const allowProfile = visitor.analyticsConsent === 'granted'
      return {
        ...visitor,
        tabs: visitor.tabs.map(tab => ({ ...tab })),
        presence: api.presenceOf(visitor.id, now),
        activeTabs: api.activeTabCount(visitor.id, now),
        deviceType: allowProfile ? visitor.deviceType : null,
        browserFamily: allowProfile ? visitor.browserFamily : null,
        country: allowProfile ? visitor.country : null,
        network: allowProfile ? visitor.network : null,
        referrerOrigin: allowProfile ? visitor.referrerOrigin : null,
      }
    },
    copyableDetails(visitorId: string, now = referenceNow) {
      const visitor = api.detail(visitorId, now)
      const lines = [`访客：${visitor.label}`, `会话：${visitor.id}`, `状态：${visitor.presence === 'online' ? '在线' : '离线'}`, `当前页面：${visitor.currentPath}`, `站点：${visitor.publicationName}`]
      if (visitor.analyticsConsent === 'granted') {
        if (visitor.deviceType) lines.push(`设备：${visitor.deviceType}`)
        if (visitor.browserFamily) lines.push(`浏览器：${visitor.browserFamily}`)
        if (visitor.country) lines.push(`地区：${visitor.country}`)
        if (visitor.network) lines.push(`脱敏网段：${visitor.network}`)
      }
      return lines.join('\n')
    },
    setMonitoring(enabled: boolean) {
      state.monitoring.enabled = enabled
      state.monitoring.transport = enabled ? 'connected' : 'paused'
      state.monitoring.refreshedAt = '2026-10-15 10:00:00'
    },
    refreshMonitoring() {
      if (!state.monitoring.enabled) throw new Error('请先开启管理端实时订阅')
      state.monitoring.transport = 'connected'
      state.monitoring.refreshedAt = '本地刷新时间'
    },
    invite(visitorId: string) {
      const visitor = findVisitor(visitorId)
      if (visitor.status === 'terminated') throw new Error('已终止会话不能邀请客服')
      if (api.presenceOf(visitorId, referenceNow) !== 'online') throw new Error('只有在线访客可以接收邀请')
      if (state.invitations.some(item => item.visitorId === visitorId && item.status === 'pending')) throw new Error('该访客已有待处理邀请')
      const invitation: ServiceInvitation = {
        id: `invitation-${state.invitations.length + 1}`,
        visitorId,
        status: 'pending',
        createdAt: '本地演示时间',
        expiresAt: '10 分钟后（演示）',
        notice: '邀请只发送到本站会话，由访客自主接受或拒绝。',
      }
      state.invitations.unshift(invitation)
      return invitation
    },
    resolveInvitation(invitationId: string, decision: 'accepted' | 'rejected') {
      const invitation = state.invitations.find(item => item.id === invitationId)
      if (!invitation) throw new Error('邀请不存在')
      if (invitation.status !== 'pending') throw new Error('终态邀请不能再次处理')
      invitation.status = decision
      return invitation
    },
    terminate(visitorId: string, expectedVersion: number, reason: string) {
      const visitor = findVisitor(visitorId)
      if (visitor.status === 'terminated') throw new Error('本站会话已终止')
      if (visitor.version !== expectedVersion) throw new Error('会话版本已变化，请刷新后重试')
      if (!reason.trim()) throw new Error('请填写终止原因')
      visitor.status = 'terminated'
      visitor.terminationReason = reason.trim()
      visitor.version += 1
      visitor.tabs.forEach(tab => { tab.revoked = true })
      state.invitations.filter(item => item.visitorId === visitorId && item.status === 'pending').forEach(item => { item.status = 'cancelled' })
      return visitor
    },
    reset() {
      state.visitors = cloneVisitors(visitorSeeds)
      state.invitations = []
      Object.assign(state.monitoring, { enabled: true, transport: 'connected', refreshedAt: '2026-10-15 10:00:00' })
    },
  })

  function findVisitor(visitorId: string) {
    const visitor = state.visitors.find(item => item.id === visitorId)
    if (!visitor) throw new Error('访客不存在')
    return visitor
  }

  function activeTabs(visitor: VisitorSession, now: string) {
    const current = new Date(now).getTime()
    return visitor.tabs.filter(tab => !tab.revoked && current - new Date(tab.lastSeenAt).getTime() <= presenceTimeoutMs)
  }

  return api
}

function cloneVisitors(visitors: VisitorSession[]) {
  return visitors.map(visitor => ({ ...visitor, tabs: visitor.tabs.map(tab => ({ ...tab })) }))
}

export const visitorDemo = createVisitorDemo()
