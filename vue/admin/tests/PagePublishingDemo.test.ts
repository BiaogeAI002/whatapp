import { nextTick, watch } from 'vue'
import { describe, expect, it } from 'vitest'
import { capturePublicationExpectation, createPagePublishingDemo, filterTemplates, templatePreviewCopy } from '../src/features/workspace/pagePublishingDemo'

describe('template marketplace demo', () => {
  it('filters templates by query, category, device and locale', () => {
    const store = createPagePublishingDemo()

    expect(filterTemplates(store.templates, { query: '客服', category: '', device: '', locale: '' }).map(item => item.id)).toEqual(['template-support'])
    expect(filterTemplates(store.templates, { query: '', category: '企业官网', device: 'mobile', locale: 'zh-CN' }).map(item => item.id)).toEqual(['template-studio'])
    expect(filterTemplates(store.templates, { query: '', category: '', device: 'desktop', locale: 'ja-JP' })).toHaveLength(0)
  })

  it('installs only approved versions and rejects duplicate installs', () => {
    const store = createPagePublishingDemo()

    expect(() => store.installTemplate('template-withdrawn')).toThrow('已撤回')
    const install = store.installTemplate('template-studio')
    expect(install.templateVersionId).toBe('template-studio')
    expect(() => store.installTemplate('template-studio')).toThrow('已安装')
  })

  it('keeps preview device and locale changes free of publication side effects', () => {
    const store = createPagePublishingDemo()
    const slotVersion = store.slot.version
    const publicationCount = store.publications.length

    store.selectPreview('template-support', 'mobile', 'en-US')

    expect(store.preview).toEqual({ templateId: 'template-support', device: 'mobile', locale: 'en-US' })
    expect(store.slot.version).toBe(slotVersion)
    expect(store.publications).toHaveLength(publicationCount)
  })

  it('provides locale-specific preview copy', () => {
    expect(templatePreviewCopy('zh-CN', 'service').action).toBe('开始咨询')
    expect(templatePreviewCopy('en-US', 'service')).toEqual({ navigation: 'Services · Cases · Contact', kicker: 'Customer service', title: 'Help customers find answers faster', body: 'A clear support portal with help topics, common questions, and an on-site contact entry.', action: 'Start a conversation' })
  })
})

describe('publication management demo', () => {
  it('publishes an immutable snapshot and advances the slot version', () => {
    const store = createPagePublishingDemo()
    const previousId = store.slot.currentPublicationId

    const publication = store.publish({ configId: 'config-support', expectedConfigVersion: 2, expectedSlotVersion: 3 })

    expect(publication.status).toBe('published')
    expect(publication.snapshotVersion).toBe(2)
    expect(store.slot.version).toBe(4)
    expect(store.slot.currentPublicationId).toBe(publication.id)
    expect(store.publications.find(item => item.id === previousId)?.status).toBe('archived')
  })

  it('rejects stale slot and config versions', () => {
    const store = createPagePublishingDemo()

    expect(() => store.publish({ configId: 'config-support', expectedConfigVersion: 1, expectedSlotVersion: 3 })).toThrow('配置版本')
    expect(() => store.publish({ configId: 'config-support', expectedConfigVersion: 2, expectedSlotVersion: 2 })).toThrow('发布位置版本')
  })

  it('captures the versions shown when an action opens', () => {
    const store = createPagePublishingDemo()
    const expectation = capturePublicationExpectation(store, 'config-support')

    store.disable(store.slot.currentPublicationId!, 3)

    expect(expectation).toEqual({ slotVersion: 3, configVersion: 2 })
    expect(store.slot.version).toBe(4)
  })

  it('disables and re-enables only the current publication with slot checks', () => {
    const store = createPagePublishingDemo()
    const currentId = store.slot.currentPublicationId!

    expect(() => store.disable('publication-1', 3)).toThrow('当前发布')
    store.disable(currentId, 3)
    expect(store.publications.find(item => item.id === currentId)?.status).toBe('disabled')
    expect(() => store.enable(currentId, 3)).toThrow('发布位置版本')
    store.enable(currentId, 4)
    expect(store.publications.find(item => item.id === currentId)?.status).toBe('published')
  })

  it('rolls back by creating a new publication instead of rewriting history', () => {
    const store = createPagePublishingDemo()
    const target = store.publications.find(item => item.id === 'publication-1')!
    const oldLength = store.publications.length

    const rollback = store.rollback(target.id, 3)

    expect(store.publications).toHaveLength(oldLength + 1)
    expect(rollback.id).not.toBe(target.id)
    expect(rollback.rollbackOf).toBe(target.id)
    expect(rollback.snapshotVersion).toBe(target.snapshotVersion)
    expect(target.status).toBe('archived')
  })

  it('shares only the current published record and never creates a real QR code', () => {
    const store = createPagePublishingDemo()

    expect(() => store.share('publication-1')).toThrow('当前已发布')
    expect(store.share(store.slot.currentPublicationId!)).toEqual({ url: '等待 API13 返回公开地址', qrStatus: '等待后端生成' })
  })

  it('resets marketplace and publication drafts without affecting another store', () => {
    const store = createPagePublishingDemo()
    const other = createPagePublishingDemo()
    store.installTemplate('template-studio')
    store.disable(store.slot.currentPublicationId!, 3)

    store.reset()

    expect(store.installs.some(item => item.templateVersionId === 'template-studio')).toBe(false)
    expect(store.slot.version).toBe(3)
    expect(store.publications.find(item => item.id === store.slot.currentPublicationId)?.status).toBe('published')
    expect(other.slot.version).toBe(3)
  })

  it('notifies reactive consumers when actions and reset change shared state', async () => {
    const store = createPagePublishingDemo()
    const observed: number[] = []
    const stop = watch(() => store.slot.version, value => observed.push(value))

    store.disable(store.slot.currentPublicationId!, 3)
    await nextTick()
    store.reset()
    await nextTick()
    stop()

    expect(observed).toEqual([4, 3])
  })
})
