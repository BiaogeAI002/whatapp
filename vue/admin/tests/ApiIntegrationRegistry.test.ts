import { describe, expect, it } from 'vitest'
import { pages } from '../src/features/workspace/catalog'
import { frontendIntegrationRegistry } from '../src/features/workspace/apiIntegrationRegistry'

describe('frontend API integration registry', () => {
  it('covers every catalog page exactly once', () => {
    const pageIds = frontendIntegrationRegistry.flatMap(item => item.pageIds)

    expect(new Set(pageIds).size).toBe(pageIds.length)
    expect(pageIds.sort()).toEqual(pages.map(page => page.id).sort())
  })

  it('does not claim live integration without a concrete client method', () => {
    const connected = frontendIntegrationRegistry.filter(item => item.state === 'connected')

    expect([...new Set(connected.map(item => item.feature))]).toEqual([
      'F01',
      'F02',
      'F03',
      'F04',
      'F05',
      'F06',
      'F07',
      'F08',
      'F08.03-A',
      'F09',
      'F10',
      'F20.01-A',
      'F20.01-B',
      'F20.02-A',
      'F20.02-B1',
      'F20.02-B2A',
      'F20.03-A',
      'F20.03-B',
      'F11.01-A',
      'F19.01-A',
      'F21.01-A',
      'F21.01-C',
      'F21.01-D',
      'F21.02-A',
      'F21.02-B',
      'F21.02-C',
      'F21.02-D',
      'F21.02-H1C',
      'F21.03-A',
      'F21.03-B1',
      'F21.03-B2',
      'F21.01-E',
      'F21.01-F',
    ])
    expect(connected.every(item => item.apiMethods.length > 0)).toBe(true)
    expect(frontendIntegrationRegistry.find(item => item.feature === 'F02' && item.pageIds.includes('members'))?.pageIds).toEqual(['members', 'organizations'])
    expect(frontendIntegrationRegistry.find(item => item.feature === 'F03' && item.pageIds.includes('roles'))?.state).toBe('connected')
  })

  it('connects only the F19.01-A text branding slice', () => {
    const settings = frontendIntegrationRegistry.find(
      item => item.feature === 'F19.01-A',
    )

    expect(settings).toMatchObject({
      state: 'connected',
      pageIds: ['settings'],
    })
    expect(settings?.apiMethods).toContain('createSettingCandidate')
    expect(settings?.apiMethods).toContain('rollbackSettingRevision')
    expect(settings?.reason).toContain('媒体、secret 和其他 namespace 仍未完成')
  })

  it('connects only the F08.03-A reviewed downloads and read-only test', () => {
    const developer = frontendIntegrationRegistry.find(
      item => item.feature === 'F08.03-A',
    )

    expect(developer).toMatchObject({
      state: 'connected',
      pageIds: ['developer'],
      apiMethods: [
        'downloadDeveloperSpecification',
        'downloadDeveloperDemo',
        'createApiTest',
        'getJob',
      ],
    })
    expect(developer?.reason).toContain('sandbox_send 仍延期')
  })

  it('connects only the audited F21 sub-slice and keeps sandbox commerce demo-only', () => {
    const auditLogs = frontendIntegrationRegistry.find(
      item => item.feature === 'F21.01-A',
    )
    const runtimeLogs = frontendIntegrationRegistry.find(
      item => item.feature === 'F21.01-E',
    )

    expect(auditLogs?.state).toBe('connected')
    expect(auditLogs?.pageIds).toEqual(['audit-logs'])
    expect(auditLogs?.apiMethods).toEqual(['listAuditLogs'])
    expect(runtimeLogs?.state).toBe('connected')
    expect(runtimeLogs?.pageIds).toEqual([
      'runtime-logs',
    ])
    expect(runtimeLogs?.apiMethods).toEqual(['listPlatformRuntimeLogs'])
    expect(
      frontendIntegrationRegistry.find(item => item.feature === 'F22')?.state,
    ).toBe('demo-only')
  })

  it('connects the P-only authentication failure audit slice', () => {
    const platformAudit = frontendIntegrationRegistry.find(
      item => item.feature === 'F21.01-C',
    )

    expect(platformAudit?.state).toBe('connected')
    expect(platformAudit?.pageIds).toEqual(['platform-audit-logs'])
    expect(platformAudit?.apiMethods).toEqual(['listPlatformAuditLogs'])
    expect(
      pages.find(page => page.id === 'platform-audit-logs')?.platform,
    ).toBe(true)
  })

  it('connects the P-only platform Jobs page and domain commands', () => {
    const platformJobs = frontendIntegrationRegistry.find(
      item => item.feature === 'F21.02-H1C',
    )

    expect(platformJobs?.state).toBe('connected')
    expect(platformJobs?.pageIds).toEqual(['platform-jobs'])
    expect(platformJobs?.apiMethods).toEqual([
      'listPlatformJobs',
      'getPlatformJob',
      'cancelPlatformJob',
      'retryPlatformJob',
    ])
    expect(pages.find(page => page.id === 'platform-jobs')).toMatchObject({
      title: '平台任务',
      group: '日志与任务',
      kind: 'platform-jobs',
      platform: true,
    })
  })

  it('connects notification delivery logs and controlled retry', () => {
    const notifications = frontendIntegrationRegistry.find(
      item => item.feature === 'F21.01-D',
    )

    expect(notifications?.state).toBe('connected')
    expect(notifications?.pageIds).toEqual(['notification-logs'])
    expect(notifications?.apiMethods).toEqual([
      'listNotificationLogs',
      'getNotification',
      'retryNotification',
      'requestPasswordReset',
      'confirmPasswordReset',
    ])
  })

  it('connects the read-only Job sub-slice without enabling Job commands', () => {
    const jobs = frontendIntegrationRegistry.find(
      item => item.feature === 'F21.02-A',
    )
    const runtimeLogs = frontendIntegrationRegistry.find(
      item => item.feature === 'F21.01-E',
    )

    expect(jobs?.state).toBe('connected')
    expect(jobs?.pageIds).toEqual(['jobs'])
    expect(jobs?.apiMethods).toEqual(['listJobs', 'getJob'])
    expect(runtimeLogs?.state).toBe('connected')
    expect(runtimeLogs?.pageIds).toEqual([
      'runtime-logs',
    ])
  })

  it('tracks privacy review, export and erase as separate integration slices', () => {
    const review = frontendIntegrationRegistry.find(
      item => item.feature === 'F21.03-A',
    )
    const privacyExport = frontendIntegrationRegistry.find(
      item => item.feature === 'F21.03-B1',
    )
    const privacyErase = frontendIntegrationRegistry.find(
      item => item.feature === 'F21.03-B2',
    )

    expect(review?.state).toBe('connected')
    expect(review?.pageIds).toEqual([])
    expect(review?.apiMethods).toEqual([
      'listPrivacyRequests',
      'getPrivacyRequest',
      'createPrivacyRequest',
      'approvePrivacyRequest',
      'rejectPrivacyRequest',
    ])
    expect(privacyExport?.state).toBe('connected')
    expect(privacyExport?.pageIds).toEqual([])
    expect(privacyExport?.apiMethods).toEqual([
      'listPrivacyRequests',
      'getPrivacyRequest',
      'createPrivacyRequest',
      'approvePrivacyRequest',
      'rejectPrivacyRequest',
      'getPrivacyExport',
      'createPrivacyExportDownloadTicket',
    ])
    expect(privacyErase?.state).toBe('connected')
    expect(privacyErase?.pageIds).toEqual(['privacy'])
    expect(privacyErase?.apiMethods).toEqual([
      'listPrivacyRequests',
      'getPrivacyRequest',
      'createPrivacyRequest',
      'approvePrivacyRequest',
      'rejectPrivacyRequest',
      'getPrivacyExport',
      'createPrivacyExportDownloadTicket',
      'getPrivacyErase',
    ])
  })

  it('marks pending-only Job cancel as a separate connected action', () => {
    const cancel = frontendIntegrationRegistry.find(
      item => item.feature === 'F21.02-B',
    )

    expect(cancel?.state).toBe('connected')
    expect(cancel?.pageIds).toEqual([])
    expect(cancel?.apiMethods).toEqual(['cancelJob'])
  })

  it('marks safe internal Job retry as a separate connected action', () => {
    const retry = frontendIntegrationRegistry.find(
      item => item.feature === 'F21.02-C',
    )

    expect(retry?.state).toBe('connected')
    expect(retry?.pageIds).toEqual([])
    expect(retry?.apiMethods).toEqual(['retryJob'])
  })

  it('marks local in-flight Job cancel connected after browser acceptance', () => {
    const cancel = frontendIntegrationRegistry.find(
      item => item.feature === 'F21.02-D',
    )

    expect(cancel?.state).toBe('connected')
    expect(cancel?.pageIds).toEqual([])
    expect(cancel?.apiMethods).toEqual(['cancelJob'])
  })

  it('marks API06 connected after browser acceptance', () => {
    const api06 = frontendIntegrationRegistry.find(item => item.feature === 'F06')
    expect(api06?.pageIds).toEqual(['conversations'])
    expect(api06?.state).toBe('connected')
    expect(api06?.apiMethods).toEqual(expect.arrayContaining([
      'listConversations',
      'getConversation',
      'listConversationMessages',
      'updateConversation',
      'assignConversation',
      'markConversationRead',
    ]))
  })

  it('connects only the accepted F11.01-A campaign draft slice', () => {
    const campaigns = frontendIntegrationRegistry.find(
      item => item.feature === 'F11.01-A',
    )

    expect(campaigns).toMatchObject({
      state: 'connected',
      pageIds: ['campaigns', 'message-templates'],
    })
    expect(campaigns?.apiMethods).toEqual([
      'listMessageTemplates',
      'syncMessageTemplates',
      'listCampaigns',
      'getCampaign',
      'createCampaign',
      'updateCampaign',
      'validateCampaign',
      'getCampaignValidation',
      'listCampaignRecipientPreviews',
      'listContentPresets',
      'createContentPreset',
      'updateContentPreset',
      'archiveContentPreset',
    ])
  })

  it('records the manual reconciliation method used by the conversations page', () => {
    const api06 = frontendIntegrationRegistry.find(item => item.feature === 'F06')

    expect(api06?.apiMethods).toContain('reconcileMessage')
  })

  it('records the online members method used by the members page', () => {
    const members = frontendIntegrationRegistry.find(
      item => item.feature === 'F02' && item.pageIds.includes('members'),
    )

    expect(members?.apiMethods).toContain('listOnlineMembers')
  })

  it('marks only F08.01A API keys connected', () => {
    const apiKeys = frontendIntegrationRegistry.find(item => item.pageIds.includes('api-keys'))
    const unfinished = frontendIntegrationRegistry.find(item => item.pageIds.includes('api-requests'))

    expect(apiKeys?.state).toBe('connected')
    expect(apiKeys?.apiMethods).toEqual([
      'listApiKeys',
      'createApiKey',
      'rotateApiKey',
      'revokeApiKey',
    ])
    expect(unfinished?.state).toBe('connected')
  })

  it('routes API requests to the real observability view', () => {
    expect(pages.find(page => page.id === 'api-requests')?.kind).toBe('api-requests')
  })

  it('marks only F07.02 quick replies connected', () => {
    const quickReplies = frontendIntegrationRegistry.find(
      item => item.pageIds.includes('quick-replies'),
    )
    const customerService = frontendIntegrationRegistry.find(
      item => item.pageIds.includes('customer-service'),
    )

    expect(quickReplies?.state).toBe('connected')
    expect(quickReplies?.apiMethods).toEqual([
      'listQuickReplies',
      'getQuickReply',
      'createQuickReply',
      'updateQuickReply',
      'disableQuickReply',
    ])
    expect(customerService?.state).toBe('connected')
    expect(
      frontendIntegrationRegistry.find(item => item.feature === 'F09')?.state,
    ).toBe('connected')
    expect(pages.find(page => page.id === 'quick-replies')?.kind).toBe(
      'quick-replies',
    )
  })

  it('marks contact core and F10.01-B imports connected', () => {
    const core = frontendIntegrationRegistry.find(
      item => item.feature === 'F10' && item.pageIds.includes('contacts'),
    )
    const imports = frontendIntegrationRegistry.find(
      item => item.feature === 'F10' && item.pageIds.includes('contact-imports'),
    )

    expect(core?.state).toBe('connected')
    expect(core?.pageIds).toEqual(['contacts', 'consents'])
    expect(core?.apiMethods).toEqual([
      'listContacts',
      'createContact',
      'getContact',
      'updateContact',
      'listConsents',
      'createConsent',
      'optOutContact',
      'createExport',
      'getExport',
      'createExportDownloadTicket',
    ])
    expect(imports?.state).toBe('connected')
    expect(imports?.apiMethods).toEqual([
      'createManualContactImport',
      'createFileUploadIntent',
      'uploadPrivateFile',
      'completePrivateFile',
      'getPrivateFile',
      'inspectContactImportFile',
      'createFileContactImport',
      'createImportErrorExport',
      'getExport',
      'createExportDownloadTicket',
      'getContactImport',
      'listContactImportRows',
      'resolveContactImport',
      'confirmContactImport',
      'getJob',
    ])
    expect(imports?.reason).toContain('F10.01-B')
    expect(imports?.reason).toContain('真实 Chrome')

    const downloadCore = frontendIntegrationRegistry.find(
      item => item.feature === 'F20.01-B',
    )
    expect(downloadCore?.state).toBe('connected')
    expect(downloadCore?.apiMethods).toEqual(['createExportDownloadTicket'])
    expect(downloadCore?.pageIds).toEqual([])

    const privateFileCore = frontendIntegrationRegistry.find(
      item => item.feature === 'F20.01-A',
    )
    expect(privateFileCore?.reason).toContain('F20.02-A')
    expect(privateFileCore?.reason).not.toContain('下载票据')
    const safeDelete = frontendIntegrationRegistry.find(
      item => item.feature === 'F20.02-A',
    )
    expect(safeDelete?.state).toBe('connected')
    expect(safeDelete?.pageIds).toEqual(['files'])
    expect(safeDelete?.apiMethods).toEqual([
      'listPrivateFiles',
      'getPrivateFile',
      'deletePrivateFile',
      'getJob',
    ])
    const genericF20 = frontendIntegrationRegistry.find(
      item => item.feature === 'F20',
    )
    expect(genericF20).toBeUndefined()
    const announcements = frontendIntegrationRegistry.find(
      item => item.feature === 'F20.03-A',
    )
    expect(announcements?.state).toBe('connected')
    expect(announcements?.pageIds).toEqual(['announcements'])
    expect(announcements?.apiMethods).toEqual([
      'listAnnouncements',
      'listAnnouncementOrganizations',
      'getAnnouncement',
      'createAnnouncement',
      'updateAnnouncement',
      'stopAnnouncement',
    ])
    const dictionaries = frontendIntegrationRegistry.find(
      item => item.feature === 'F20.03-B',
    )
    expect(dictionaries?.state).toBe('connected')
    expect(dictionaries?.pageIds).toEqual(['dictionaries'])
    expect(dictionaries?.apiMethods).toEqual([
      'listDictionaries',
      'getDictionary',
      'createDictionaryValue',
      'updateDictionaryValue',
    ])
    const retention = frontendIntegrationRegistry.find(
      item => item.feature === 'F20.02-B1',
    )
    expect(retention?.state).toBe('connected')
    expect(retention?.pageIds).toEqual([])
    expect(retention?.apiMethods).toEqual([
      'listPrivateFiles',
      'getPrivateFile',
    ])
    const privateDownload = frontendIntegrationRegistry.find(
      item => item.feature === 'F20.02-B2A',
    )
    expect(privateDownload?.state).toBe('connected')
    expect(privateDownload?.pageIds).toEqual([])
    expect(privateDownload?.apiMethods).toEqual([
      'listPrivateFiles',
      'getPrivateFile',
      'createPrivateFileDownloadTicket',
    ])
    const contactExport = frontendIntegrationRegistry.find(
      item => item.feature === 'F10' && item.pageIds.includes('contacts'),
    )
    expect(contactExport?.state).toBe('connected')
    expect(contactExport?.pageIds).toEqual(['contacts', 'consents'])
    expect(contactExport?.apiMethods).toEqual(expect.arrayContaining([
      'createExport',
      'getExport',
      'createExportDownloadTicket',
    ]))
    expect(pages.find(page => page.id === 'contacts')?.kind).toBe('contacts')
    expect(pages.find(page => page.id === 'consents')?.kind).toBe('consents')
  })
})
