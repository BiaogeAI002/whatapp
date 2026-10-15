import { nextTick, watch } from 'vue'
import { describe, expect, it } from 'vitest'
import { createContentAdminDemo } from '../src/features/workspace/contentAdminDemo'

describe('file resource demo', () => {
  it('accepts only approved metadata without retaining file bytes', () => {
    const store = createContentAdminDemo()
    const file = store.createFileIntent({ filename: 'campaign-cover.png', mime: 'image/png', sizeBytes: 240_000, purpose: 'media' })

    expect(file.status).toBe('quarantined')
    expect(file.filename).toBe('campaign-cover.png')
    expect(JSON.stringify(file)).not.toContain('bytes')
    expect(() => store.createFileIntent({ filename: 'report.exe', mime: 'application/octet-stream', sizeBytes: 10, purpose: 'document' })).toThrow('文件类型')
    expect(() => store.createFileIntent({ filename: 'cover.jpg', mime: 'image/png', sizeBytes: 10, purpose: 'media' })).toThrow('扩展名')
    expect(() => store.createFileIntent({ filename: 'huge.pdf', mime: 'application/pdf', sizeBytes: 21 * 1024 * 1024, purpose: 'document' })).toThrow('20 MiB')
  })

  it('follows scanning terminal states and creates derived metadata only after success', () => {
    const store = createContentAdminDemo()
    const file = store.createFileIntent({ filename: 'logo.png', mime: 'image/png', sizeBytes: 120_000, purpose: 'brand_asset' })

    store.advanceFileScan(file.id)
    expect(file.status).toBe('scanning')
    store.advanceFileScan(file.id, 'ready')
    expect(file.status).toBe('ready')
    expect(file.sha256).toMatch(/^demo-/)
    expect(file.derived?.mime).toBe('image/png')
    expect(() => store.advanceFileScan(file.id, 'rejected')).toThrow('终态')
  })

  it('blocks referenced deletion and never returns a fake private download URL', () => {
    const store = createContentAdminDemo()
    const referenced = store.files.find(file => file.references.length)!
    const ready = store.files.find(file => file.status === 'ready' && !file.references.length)!

    expect(() => store.deleteFile(referenced.id, referenced.version)).toThrow('引用')
    expect(store.requestPrivateDownload(ready.id)).toEqual({ status: 'waiting_for_api', downloadUrl: null })
    store.deleteFile(ready.id, ready.version)
    expect(ready.status).toBe('deleted')
  })
})

describe('announcement demo', () => {
  it('requires an authorized organization scope and rejects unsafe rich content', () => {
    const store = createContentAdminDemo()

    expect(() => store.createAnnouncement({ title: '空范围', body: '正文', organizationIds: [], expiresAt: '' })).toThrow('组织')
    expect(() => store.createAnnouncement({ title: '危险正文', body: '<script>alert(1)</script>', organizationIds: ['org-hq'], expiresAt: '' })).toThrow('安全')
  })

  it('publishes and disables announcements with version and expiry checks', () => {
    const store = createContentAdminDemo()
    const item = store.createAnnouncement({ title: '服务调整', body: '周六 02:00 进行维护。', organizationIds: ['org-hq'], expiresAt: '2026-12-01T08:00:00Z' })

    expect(item.published).toBe(false)
    expect(() => store.publishAnnouncement(item.id, 0, '2026-10-15T12:00:00Z')).toThrow('版本')
    store.publishAnnouncement(item.id, item.version, '2026-10-15T12:00:00Z')
    expect(item.published).toBe(true)
    store.disableAnnouncement(item.id, item.version)
    expect(item.published).toBe(false)
  })
})

describe('dictionary demo', () => {
  it('uses fixed categories, unique immutable codes and editable labels', () => {
    const store = createContentAdminDemo()
    const item = store.createDictionaryValue({ category: 'contact_source', code: 'offline_event', label: '线下活动' })

    expect(() => store.createDictionaryValue({ category: 'unknown', code: 'x', label: '未知' })).toThrow('类别')
    expect(() => store.createDictionaryValue({ category: 'contact_source', code: 'offline_event', label: '重复' })).toThrow('代码')
    store.updateDictionaryValue(item.id, { label: '线下会议', enabled: true }, item.version)
    expect(item.code).toBe('offline_event')
    expect(item.label).toBe('线下会议')
  })

  it('keeps historical labels when referenced values are disabled', () => {
    const store = createContentAdminDemo()
    const item = store.dictionaryValues.find(value => value.referenceCount > 0)!
    const historicalLabel = store.dictionaryHistory.find(snapshot => snapshot.valueId === item.id)?.label

    store.updateDictionaryValue(item.id, { label: item.label, enabled: false }, item.version)

    expect(store.enabledDictionary(item.category).some(value => value.id === item.id)).toBe(false)
    expect(store.dictionaryHistory.find(snapshot => snapshot.valueId === item.id)?.label).toBe(historicalLabel)
  })

  it('resets all three modules reactively', async () => {
    const store = createContentAdminDemo()
    const counts: number[] = []
    const stop = watch(() => store.announcements.length, value => counts.push(value))

    store.createAnnouncement({ title: '临时公告', body: '仅用于测试。', organizationIds: ['org-hq'], expiresAt: '' })
    await nextTick()
    store.reset()
    await nextTick()
    stop()

    expect(counts).toEqual([3, 2])
    expect(store.files.some(file => file.filename === 'campaign-cover.png')).toBe(false)
  })
})
