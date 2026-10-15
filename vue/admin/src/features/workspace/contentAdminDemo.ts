import { reactive } from 'vue'

export type FileStatus = 'quarantined' | 'scanning' | 'ready' | 'rejected' | 'deleted'
export type FilePurpose = 'media' | 'document' | 'brand_asset'
export interface FileResource {
  id: string
  filename: string
  mime: string
  sizeBytes: number
  purpose: FilePurpose
  status: FileStatus
  sha256?: string
  derived?: { filename: string; mime: 'image/png'; status: 'ready' }
  references: { type: string; label: string }[]
  version: number
  createdAt: string
}
export interface OrganizationOption { id: string; label: string }
export interface Announcement {
  id: string
  title: string
  body: string
  organizationIds: string[]
  published: boolean
  expiresAt: string
  version: number
  updatedAt: string
}
export type DictionaryCategory = 'contact_source' | 'service_region' | 'customer_tier'
export interface DictionaryValue {
  id: string
  category: DictionaryCategory
  code: string
  label: string
  enabled: boolean
  referenceCount: number
  version: number
}

const MiB = 1024 * 1024
const organizations: OrganizationOption[] = [
  { id: 'org-hq', label: '总部' },
  { id: 'org-sales', label: '销售中心' },
  { id: 'org-service', label: '客户服务部' },
]
const fileSeeds: FileResource[] = [
  { id: 'file-brand-logo', filename: 'brand-logo.png', mime: 'image/png', sizeBytes: 186_240, purpose: 'brand_asset', status: 'ready', sha256: 'demo-brand-logo', derived: { filename: 'brand-logo-derived.png', mime: 'image/png', status: 'ready' }, references: [{ type: '品牌设置', label: '当前 Logo' }], version: 2, createdAt: '2026-10-14 09:30' },
  { id: 'file-service-guide', filename: 'service-guide.pdf', mime: 'application/pdf', sizeBytes: 820_400, purpose: 'document', status: 'ready', sha256: 'demo-service-guide', references: [], version: 2, createdAt: '2026-10-14 11:10' },
  { id: 'file-campaign-video', filename: 'campaign-intro.mp4', mime: 'video/mp4', sizeBytes: 4_280_000, purpose: 'media', status: 'scanning', references: [], version: 1, createdAt: '2026-10-15 08:20' },
]
const announcementSeeds: Announcement[] = [
  { id: 'announcement-maintenance', title: '服务维护通知', body: '本周六 02:00 至 03:00 进行例行维护。', organizationIds: ['org-hq', 'org-service'], published: true, expiresAt: '2026-11-01T08:00:00Z', version: 2, updatedAt: '2026-10-15 09:00' },
  { id: 'announcement-training', title: '销售培训资料更新', body: '新版培训资料已进入审核流程。', organizationIds: ['org-sales'], published: false, expiresAt: '', version: 1, updatedAt: '2026-10-15 10:20' },
]
const dictionarySeeds: DictionaryValue[] = [
  { id: 'dictionary-source-site', category: 'contact_source', code: 'website', label: '官网咨询', enabled: true, referenceCount: 18, version: 1 },
  { id: 'dictionary-source-event', category: 'contact_source', code: 'event', label: '线下活动', enabled: true, referenceCount: 4, version: 1 },
  { id: 'dictionary-region-sg', category: 'service_region', code: 'sg', label: '新加坡', enabled: true, referenceCount: 2, version: 1 },
  { id: 'dictionary-tier-vip', category: 'customer_tier', code: 'vip', label: '重点客户', enabled: true, referenceCount: 7, version: 1 },
]
const dictionaryHistorySeeds = dictionarySeeds.filter(item => item.referenceCount > 0).map(item => ({ valueId: item.id, code: item.code, label: item.label }))
const mimeExtensions: Record<string, string[]> = {
  'image/png': ['png'],
  'image/jpeg': ['jpg', 'jpeg'],
  'image/webp': ['webp'],
  'application/pdf': ['pdf'],
  'video/mp4': ['mp4'],
  'image/svg+xml': ['svg'],
  'image/x-icon': ['ico'],
}
export const dictionaryCategories: { value: DictionaryCategory; label: string }[] = [
  { value: 'contact_source', label: '联系人来源' },
  { value: 'service_region', label: '服务地区' },
  { value: 'customer_tier', label: '客户等级' },
]

export function createContentAdminDemo() {
  const state = reactive({
    files: cloneFiles(fileSeeds),
    organizations: organizations.map(item => ({ ...item })),
    announcements: announcementSeeds.map(item => ({ ...item, organizationIds: [...item.organizationIds] })),
    dictionaryValues: dictionarySeeds.map(item => ({ ...item })),
    dictionaryHistory: dictionaryHistorySeeds.map(item => ({ ...item })),
  })

  const api = Object.assign(state, {
    createFileIntent(input: { filename: string; mime: string; sizeBytes: number; purpose: FilePurpose }) {
      const filename = input.filename.trim()
      const allowedExtensions = mimeExtensions[input.mime]
      if (!allowedExtensions || ((input.mime === 'image/svg+xml' || input.mime === 'image/x-icon') && input.purpose !== 'brand_asset')) throw new Error('文件类型不在批准白名单')
      const extension = filename.split('.').at(-1)?.toLowerCase() ?? ''
      if (!allowedExtensions.includes(extension)) throw new Error('文件扩展名与 MIME 不一致')
      const limit = input.purpose === 'brand_asset' ? 2 * MiB : 20 * MiB
      if (input.sizeBytes <= 0 || input.sizeBytes > limit) throw new Error(input.purpose === 'brand_asset' ? '品牌素材不能超过 2 MiB' : '文件不能超过 20 MiB')
      const file: FileResource = { id: `file-${state.files.length + 1}`, filename, mime: input.mime, sizeBytes: input.sizeBytes, purpose: input.purpose, status: 'quarantined', references: [], version: 1, createdAt: '本地演示时间' }
      state.files.unshift(file)
      return state.files[0]!
    },
    advanceFileScan(fileId: string, outcome?: 'ready' | 'rejected') {
      const file = findFile(fileId)
      if (file.status === 'ready' || file.status === 'rejected' || file.status === 'deleted') throw new Error('终态文件不能再次推进')
      if (file.status === 'quarantined') file.status = 'scanning'
      else {
        file.status = outcome ?? 'ready'
        if (file.status === 'ready') {
          file.sha256 = `demo-${file.id}`
          if (file.purpose === 'brand_asset') file.derived = { filename: `${file.filename.replace(/\.[^.]+$/, '')}-derived.png`, mime: 'image/png', status: 'ready' }
        }
      }
      file.version += 1
      return file
    },
    deleteFile(fileId: string, expectedVersion: number) {
      const file = findFile(fileId)
      if (file.version !== expectedVersion) throw new Error('文件版本已变化')
      if (file.status !== 'ready') throw new Error('只有 ready 文件可以删除')
      if (file.references.length) throw new Error('文件仍有引用，不能删除')
      file.status = 'deleted'
      file.version += 1
      return file
    },
    requestPrivateDownload(fileId: string) {
      const file = findFile(fileId)
      if (file.status !== 'ready') throw new Error('扫描通过后才能下载')
      return { status: 'waiting_for_api' as const, downloadUrl: null }
    },
    createAnnouncement(input: { title: string; body: string; organizationIds: string[]; expiresAt: string }) {
      validateAnnouncement(input)
      const item: Announcement = { id: `announcement-${state.announcements.length + 1}`, title: input.title.trim(), body: input.body.trim(), organizationIds: [...input.organizationIds], published: false, expiresAt: input.expiresAt, version: 1, updatedAt: '本地演示时间' }
      state.announcements.unshift(item)
      return state.announcements[0]!
    },
    updateAnnouncement(id: string, input: { title: string; body: string; organizationIds: string[]; expiresAt: string }, expectedVersion: number) {
      const item = findAnnouncement(id)
      if (item.version !== expectedVersion) throw new Error('公告版本已变化')
      validateAnnouncement(input)
      Object.assign(item, { title: input.title.trim(), body: input.body.trim(), organizationIds: [...input.organizationIds], expiresAt: input.expiresAt, version: item.version + 1, updatedAt: '本地演示时间' })
      return item
    },
    publishAnnouncement(id: string, expectedVersion: number, now: string) {
      const item = findAnnouncement(id)
      if (item.version !== expectedVersion) throw new Error('公告版本已变化')
      if (item.expiresAt && new Date(item.expiresAt).getTime() <= new Date(now).getTime()) throw new Error('公告有效期必须晚于当前时间')
      item.published = true
      item.version += 1
      item.updatedAt = '本地演示时间'
      return item
    },
    disableAnnouncement(id: string, expectedVersion: number) {
      const item = findAnnouncement(id)
      if (item.version !== expectedVersion) throw new Error('公告版本已变化')
      item.published = false
      item.version += 1
      item.updatedAt = '本地演示时间'
      return item
    },
    createDictionaryValue(input: { category: string; code: string; label: string }) {
      if (!dictionaryCategories.some(item => item.value === input.category)) throw new Error('字典类别不在固定清单')
      const category = input.category as DictionaryCategory
      const code = input.code.trim().toLowerCase()
      if (!/^[a-z0-9][a-z0-9_-]{1,39}$/.test(code)) throw new Error('字典代码格式不正确')
      if (state.dictionaryValues.some(item => item.category === category && item.code === code)) throw new Error('该类别下字典代码已存在')
      if (!input.label.trim()) throw new Error('请填写字典标签')
      const value: DictionaryValue = { id: `dictionary-${state.dictionaryValues.length + 1}`, category, code, label: input.label.trim(), enabled: true, referenceCount: 0, version: 1 }
      state.dictionaryValues.unshift(value)
      return state.dictionaryValues[0]!
    },
    updateDictionaryValue(id: string, input: { label: string; enabled: boolean }, expectedVersion: number) {
      const value = findDictionaryValue(id)
      if (value.version !== expectedVersion) throw new Error('字典版本已变化')
      if (!input.label.trim()) throw new Error('请填写字典标签')
      value.label = input.label.trim()
      value.enabled = input.enabled
      value.version += 1
      return value
    },
    enabledDictionary(category: DictionaryCategory) {
      return state.dictionaryValues.filter(item => item.category === category && item.enabled)
    },
    reset() {
      state.files = cloneFiles(fileSeeds)
      state.organizations = organizations.map(item => ({ ...item }))
      state.announcements = announcementSeeds.map(item => ({ ...item, organizationIds: [...item.organizationIds] }))
      state.dictionaryValues = dictionarySeeds.map(item => ({ ...item }))
      state.dictionaryHistory = dictionaryHistorySeeds.map(item => ({ ...item }))
    },
  })

  function findFile(id: string) { const file = state.files.find(item => item.id === id); if (!file) throw new Error('文件不存在'); return file }
  function findAnnouncement(id: string) { const item = state.announcements.find(value => value.id === id); if (!item) throw new Error('公告不存在'); return item }
  function findDictionaryValue(id: string) { const item = state.dictionaryValues.find(value => value.id === id); if (!item) throw new Error('字典值不存在'); return item }
  function validateAnnouncement(input: { title: string; body: string; organizationIds: string[] }) {
    if (!input.title.trim() || input.title.trim().length > 120) throw new Error('公告标题长度不正确')
    if (!input.body.trim()) throw new Error('请填写公告正文')
    if (/<script\b|javascript:|\bon\w+\s*=/i.test(input.body)) throw new Error('公告正文未通过安全检查')
    if (!input.organizationIds.length || input.organizationIds.some(id => !state.organizations.some(item => item.id === id))) throw new Error('至少选择一个授权组织')
  }
  return api
}

function cloneFiles(files: FileResource[]): FileResource[] { return files.map(file => ({ ...file, derived: file.derived ? { ...file.derived } : undefined, references: file.references.map(reference => ({ ...reference })) })) }

export const contentAdminDemo = createContentAdminDemo()
