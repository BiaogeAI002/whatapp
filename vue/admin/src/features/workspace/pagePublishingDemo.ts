export type TemplateStatus = 'approved' | 'withdrawn'
export type PreviewDevice = 'desktop' | 'mobile'
export type PublicationStatus = 'published' | 'disabled' | 'archived'

export interface PageTemplate {
  id: string
  name: string
  category: string
  description: string
  version: string
  status: TemplateStatus
  devices: PreviewDevice[]
  locales: string[]
  license: string
  accent: string
  layout: 'editorial' | 'service' | 'catalog'
}

export interface TemplateInstall {
  id: string
  templateVersionId: string
  installedAt: string
}

export interface PageConfig {
  id: string
  name: string
  templateVersionId: string
  version: number
  locale: string
  serviceRegion: string
  updatedAt: string
}

export interface Publication {
  id: string
  configId: string
  configName: string
  templateVersionId: string
  snapshotVersion: number
  status: PublicationStatus
  publishedAt: string
  rollbackOf?: string
}

export interface PublicationSlot {
  domain: string
  slug: string
  version: number
  currentPublicationId?: string
}

export interface TemplateFilters {
  query: string
  category: string
  device: string
  locale: string
}

const templateSeeds: PageTemplate[] = [
  { id: 'template-studio', name: '品牌叙事', category: '企业官网', description: '适合企业介绍、服务能力与案例展示的层次化页面。', version: '2.4.0', status: 'approved', devices: ['desktop', 'mobile'], locales: ['zh-CN', 'en-US'], license: '商业使用已审核', accent: '#2563eb', layout: 'editorial' },
  { id: 'template-support', name: '客服门户', category: '客户服务', description: '突出帮助入口、常见问题和本站咨询，适合服务团队。', version: '1.8.2', status: 'approved', devices: ['desktop', 'mobile'], locales: ['zh-CN', 'en-US'], license: 'MIT 兼容素材', accent: '#0f766e', layout: 'service' },
  { id: 'template-catalog', name: '轻量目录', category: '产品展示', description: '用于产品分类、图文说明和联系入口的简洁目录。', version: '1.3.1', status: 'approved', devices: ['desktop'], locales: ['zh-CN'], license: '商业使用已审核', accent: '#9333ea', layout: 'catalog' },
  { id: 'template-withdrawn', name: '旧版活动页', category: '活动页面', description: '该版本已撤回，仅保留历史记录。', version: '0.9.4', status: 'withdrawn', devices: ['desktop', 'mobile'], locales: ['zh-CN'], license: '已撤回', accent: '#64748b', layout: 'editorial' },
]

const configSeeds: PageConfig[] = [
  { id: 'config-support', name: '客户支持中心', templateVersionId: 'template-support', version: 2, locale: 'zh-CN', serviceRegion: '中国大陆', updatedAt: '2026-10-14 16:40' },
  { id: 'config-studio', name: '品牌主页候选', templateVersionId: 'template-studio', version: 2, locale: 'zh-CN', serviceRegion: '亚太地区', updatedAt: '2026-10-15 09:20' },
]

const publicationSeeds: Publication[] = [
  { id: 'publication-1', configId: 'config-support', configName: '客户支持中心', templateVersionId: 'template-support', snapshotVersion: 1, status: 'archived', publishedAt: '2026-09-28 10:30' },
  { id: 'publication-2', configId: 'config-support', configName: '客户支持中心', templateVersionId: 'template-support', snapshotVersion: 2, status: 'archived', publishedAt: '2026-10-06 14:10' },
  { id: 'publication-3', configId: 'config-support', configName: '客户支持中心', templateVersionId: 'template-support', snapshotVersion: 2, status: 'published', publishedAt: '2026-10-14 16:45' },
]

export function filterTemplates(templates: PageTemplate[], filters: TemplateFilters) {
  const query = filters.query.trim().toLocaleLowerCase()
  return templates.filter(template => {
    const matchesQuery = !query || [template.name, template.category, template.description].some(value => value.toLocaleLowerCase().includes(query))
    return matchesQuery
      && (!filters.category || template.category === filters.category)
      && (!filters.device || template.devices.includes(filters.device as PreviewDevice))
      && (!filters.locale || template.locales.includes(filters.locale))
  })
}

export function templatePreviewCopy(locale: string, layout: PageTemplate['layout']) {
  const copies = {
    'zh-CN': {
      editorial: { navigation: '服务 · 案例 · 联系', kicker: '企业官网', title: '把品牌故事讲得更清楚', body: '用清楚的层级展示企业介绍、服务能力和代表案例。', action: '了解服务' },
      service: { navigation: '服务 · 案例 · 联系', kicker: '客户服务', title: '让客户快速找到答案', body: '集中展示帮助主题、常见问题和本站咨询入口。', action: '开始咨询' },
      catalog: { navigation: '产品 · 分类 · 联系', kicker: '产品展示', title: '清楚展示产品与服务', body: '通过简洁目录组织产品分类、图文说明和联系入口。', action: '查看产品' },
    },
    'en-US': {
      editorial: { navigation: 'Services · Cases · Contact', kicker: 'Company website', title: 'Tell your brand story with clarity', body: 'Present your company, capabilities, and selected work in a clear visual hierarchy.', action: 'Explore services' },
      service: { navigation: 'Services · Cases · Contact', kicker: 'Customer service', title: 'Help customers find answers faster', body: 'A clear support portal with help topics, common questions, and an on-site contact entry.', action: 'Start a conversation' },
      catalog: { navigation: 'Products · Categories · Contact', kicker: 'Product catalog', title: 'Present products and services clearly', body: 'Organize product groups, descriptions, and contact paths in a focused catalog.', action: 'Browse products' },
    },
  }
  return (copies[locale as keyof typeof copies] ?? copies['zh-CN'])[layout]
}

export function capturePublicationExpectation(store: { slot: PublicationSlot; configs: PageConfig[] }, configId?: string) {
  return {
    slotVersion: store.slot.version,
    configVersion: configId ? store.configs.find(item => item.id === configId)?.version : undefined,
  }
}

export function createPagePublishingDemo() {
  const state = reactive({
    templates: templateSeeds.map(template => ({ ...template, devices: [...template.devices], locales: [...template.locales] })),
    installs: [{ id: 'install-support', templateVersionId: 'template-support', installedAt: '2026-10-02 11:20' }] as TemplateInstall[],
    configs: configSeeds.map(config => ({ ...config })),
    publications: publicationSeeds.map(publication => ({ ...publication })),
    slot: { domain: 'help.example.test', slug: 'support', version: 3, currentPublicationId: 'publication-3' } as PublicationSlot,
    preview: { templateId: 'template-support', device: 'desktop', locale: 'zh-CN' } as { templateId: string; device: PreviewDevice; locale: string },
  })
  const api = Object.assign(state, {
    installTemplate(templateId: string) {
      const template = state.templates.find(item => item.id === templateId)
      if (!template) throw new Error('模板不存在')
      if (template.status === 'withdrawn') throw new Error('该模板版本已撤回，不能安装')
      if (state.installs.some(item => item.templateVersionId === templateId)) throw new Error('该模板版本已安装')
      const install = { id: `install-${templateId}`, templateVersionId: templateId, installedAt: '本地演示时间' }
      state.installs.push(install)
      return install
    },
    selectPreview(templateId: string, device: PreviewDevice, locale: string) {
      const template = state.templates.find(item => item.id === templateId)
      if (!template) throw new Error('模板不存在')
      if (!template.devices.includes(device)) throw new Error('模板不支持该设备预览')
      if (!template.locales.includes(locale)) throw new Error('模板不支持该语言')
      state.preview = { templateId, device, locale }
    },
    publish(input: { configId: string; expectedConfigVersion: number; expectedSlotVersion: number }) {
      const config = state.configs.find(item => item.id === input.configId)
      if (!config) throw new Error('页面配置不存在')
      if (config.version !== input.expectedConfigVersion) throw new Error('配置版本已变化，请刷新后重试')
      assertSlotVersion(input.expectedSlotVersion)
      assertTemplateApproved(config.templateVersionId)
      archiveCurrent()
      const publication = createPublication(config)
      state.publications.push(publication)
      state.slot.currentPublicationId = publication.id
      state.slot.version += 1
      return publication
    },
    disable(publicationId: string, expectedSlotVersion: number) {
      assertSlotVersion(expectedSlotVersion)
      const publication = currentPublication(publicationId)
      if (publication.status !== 'published') throw new Error('当前发布不是可停用状态')
      publication.status = 'disabled'
      state.slot.version += 1
      return publication
    },
    enable(publicationId: string, expectedSlotVersion: number) {
      assertSlotVersion(expectedSlotVersion)
      const publication = currentPublication(publicationId)
      if (publication.status !== 'disabled') throw new Error('当前发布不是可启用状态')
      assertTemplateApproved(publication.templateVersionId)
      publication.status = 'published'
      state.slot.version += 1
      return publication
    },
    rollback(targetPublicationId: string, expectedSlotVersion: number) {
      assertSlotVersion(expectedSlotVersion)
      const target = state.publications.find(item => item.id === targetPublicationId)
      if (!target) throw new Error('历史发布不存在')
      assertTemplateApproved(target.templateVersionId)
      archiveCurrent()
      const publication: Publication = {
        ...target,
        id: nextPublicationId(),
        status: 'published',
        publishedAt: '本地演示时间',
        rollbackOf: target.id,
      }
      state.publications.push(publication)
      state.slot.currentPublicationId = publication.id
      state.slot.version += 1
      return publication
    },
    share(publicationId: string) {
      const publication = state.publications.find(item => item.id === publicationId)
      if (!publication || state.slot.currentPublicationId !== publicationId || publication.status !== 'published') throw new Error('只有当前已发布记录可以分享')
      return { url: '等待 API13 返回公开地址', qrStatus: '等待后端生成' } as const
    },
    reset() {
      const fresh = createPagePublishingDemo()
      state.templates = fresh.templates
      state.installs = fresh.installs
      state.configs = fresh.configs
      state.publications = fresh.publications
      state.slot = fresh.slot
      state.preview = fresh.preview
    },
  })

  function assertSlotVersion(expected: number) {
    if (state.slot.version !== expected) throw new Error('发布位置版本已变化，请刷新后重试')
  }
  function assertTemplateApproved(templateId: string) {
    const template = state.templates.find(item => item.id === templateId)
    if (!template || template.status !== 'approved') throw new Error('模板未审核或已撤回')
  }
  function currentPublication(publicationId: string) {
    if (state.slot.currentPublicationId !== publicationId) throw new Error('该记录不是当前发布')
    const publication = state.publications.find(item => item.id === publicationId)
    if (!publication) throw new Error('当前发布不存在')
    return publication
  }
  function archiveCurrent() {
    const current = state.publications.find(item => item.id === state.slot.currentPublicationId)
    if (current) current.status = 'archived'
  }
  function nextPublicationId() {
    const next = Math.max(...state.publications.map(item => Number(item.id.replace('publication-', '')) || 0)) + 1
    return `publication-${next}`
  }
  function createPublication(config: PageConfig): Publication {
    return {
      id: nextPublicationId(),
      configId: config.id,
      configName: config.name,
      templateVersionId: config.templateVersionId,
      snapshotVersion: config.version,
      status: 'published',
      publishedAt: '本地演示时间',
    }
  }

  return api
}

export const pagePublishingDemo = createPagePublishingDemo()
import { reactive } from 'vue'
