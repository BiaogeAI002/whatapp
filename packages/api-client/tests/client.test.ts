import { describe, expect, it } from 'vitest'
import { ApiClient, ApiError } from '../src/client'

const jsonResponse = (status: number, body: unknown): Response =>
  ({ ok: status >= 200 && status < 300, status, json: async () => body }) as unknown as Response

describe('ApiClient', () => {
  it('unwraps success payload', async () => {
    const client = new ApiClient({
      fetchImpl: (async () =>
        jsonResponse(200, { service_version: '0.1.0', api_version: '0.3.0' })) as unknown as typeof fetch,
    })
    const v = await client.getVersion()
    expect(v.service_version).toBe('0.1.0')
    expect(v.api_version).toBe('0.3.0')
  })

  it('reads API04 dashboard partial envelope without mutation headers', async () => {
    const client = new ApiClient({
      fetchImpl: (async () =>
        jsonResponse(200, {
          data: {
            status: 'partial',
            metrics: null,
            recent_conversations: [],
            rankings: [],
            errors: [{ source: 'metrics', code: 'SOURCE_NOT_READY' }],
          },
          trace_id: 'trace-dash',
        })) as unknown as typeof fetch,
    })
    const result = await client.getDashboard()
    expect(result.data.status).toBe('partial')
    expect(result.data.errors).toEqual([{ source: 'metrics', code: 'SOURCE_NOT_READY' }])
    expect(result.trace_id).toBe('trace-dash')
  })

  it('reads the closed API04 product catalog list envelope', async () => {
    const client = new ApiClient({
      fetchImpl: (async () =>
        jsonResponse(200, {
          data: [
            {
              code: 'whatsapp_business_messaging',
              name: 'WhatsApp 企业消息',
              availability: 'unverified',
              reason_code: 'CAPABILITY_UNVERIFIED',
            },
          ],
          trace_id: 'trace-products',
        })) as unknown as typeof fetch,
    })
    const result = await client.listProducts()
    expect(result.data).toHaveLength(1)
    expect(result.data[0]?.availability).toBe('unverified')
    expect(result.trace_id).toBe('trace-products')
  })

  it('lists online members with a bounded limit', async () => {
    let requested = ''
    const client = new ApiClient({
      fetchImpl: (async (input: unknown) => {
        requested = String(input)
        return jsonResponse(200, {
          data: [
            { id: 'member-1', display_name: '在线成员甲', last_seen_at: '2026-11-02T10:00:00.000000Z', session_count: 2 },
          ],
          trace_id: 'trace-online',
        })
      }) as unknown as typeof fetch,
    })
    const result = await client.listOnlineMembers({ limit: 50 })
    expect(requested).toBe('/api/v1/online-members?limit=50')
    expect(result.data).toHaveLength(1)
    expect(result.data[0]?.session_count).toBe(2)
    expect(result.trace_id).toBe('trace-online')
  })

  it('omits the online-members query string when no limit is requested', async () => {
    let requested = ''
    const client = new ApiClient({
      fetchImpl: (async (input: unknown) => {
        requested = String(input)
        return jsonResponse(200, { data: [], trace_id: 'trace-online-empty' })
      }) as unknown as typeof fetch,
    })
    const result = await client.listOnlineMembers()
    expect(requested).toBe('/api/v1/online-members')
    expect(result.data).toEqual([])
  })

  it('sends manual reconciliation with CSRF, version and idempotency', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        if (String(input) === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-reconcile' },
            trace_id: 'csrf-reconcile',
          })
        }
        return jsonResponse(200, {
          data: {
            message: {
              id: 'message-1',
              conversation_id: 'conversation-1',
              connection_id: 'connection-1',
              direction: 'outbound',
              kind: 'text',
              body: 'unknown message',
              caption: null,
              file_id: null,
              external_message_id: null,
              occurred_at: '2026-11-02T12:00:00Z',
              status: 'delivered',
              reconciliation_required: false,
              version: 4,
            },
            reconciliation: {
              id: 'record-1',
              target_status: 'delivered',
              evidence_kind: 'support_ticket',
              evidence_ref: 'ticket-1',
              observed_at: '2026-11-02T12:00:00Z',
              version: 1,
            },
          },
          trace_id: 'reconcile-ok',
        })
      }) as unknown as typeof fetch,
    })

    const result = await client.reconcileMessage(
      'message-1',
      {
        target_status: 'delivered',
        evidence_kind: 'support_ticket',
        evidence_ref: 'ticket-1',
        observed_at: '2026-11-02T12:00:00Z',
      },
      3,
      'manual-reconcile-1234',
    )

    expect(result.data.message.status).toBe('delivered')
    expect(requests[0]?.input).toBe('/api/v1/auth/csrf')
    expect(requests[1]?.input).toBe(
      '/api/v1/messages/message-1/reconciliation',
    )
    expect(requests[1]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-reconcile',
      'If-Match': '"3"',
      'Idempotency-Key': 'manual-reconcile-1234',
    })
  })

  it('manages F07 quick replies with scope, idempotency and CAS headers', async () => {
    const quickReply = {
      id: 'quick-1',
      organization_id: 'org-1',
      title: '欢迎语',
      category: '售前',
      body: '您好，感谢咨询。',
      enabled: true,
      version: 1,
    }
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-quick-reply' },
            trace_id: 'csrf',
          })
        }
        if (path === '/api/v1/quick-replies' && init?.method === 'POST') {
          return jsonResponse(201, { data: quickReply, trace_id: 'quick-create' })
        }
        if (path === '/api/v1/quick-replies/quick-1' && init?.method === 'PATCH') {
          return jsonResponse(200, {
            data: { ...quickReply, title: '更新欢迎语', version: 2 },
            trace_id: 'quick-patch',
          })
        }
        if (path === '/api/v1/quick-replies/quick-1' && init?.method === 'DELETE') {
          return jsonResponse(204, null)
        }
        return jsonResponse(200, {
          data: [quickReply],
          page: { limit: 20, next_cursor: null },
          trace_id: 'quick-list',
        })
      }) as unknown as typeof fetch,
    })

    const listed = await client.listQuickReplies({
      q: '欢迎',
      enabled: true,
      organization_id: 'org-1',
      limit: 20,
    })
    const created = await client.createQuickReply(
      {
        title: '欢迎语',
        category: '售前',
        body: '您好，感谢咨询。',
        enabled: true,
        organization_id: 'org-1',
      },
      'quick-reply-create-123456',
    )
    const updated = await client.updateQuickReply(
      'quick-1',
      { title: '更新欢迎语' },
      1,
    )
    await client.disableQuickReply('quick-1', 2)

    expect(listed.data[0]?.title).toBe('欢迎语')
    expect(created.data.organization_id).toBe('org-1')
    expect(updated.data.version).toBe(2)
    expect(requests[0]?.input).toBe(
      '/api/v1/quick-replies?q=%E6%AC%A2%E8%BF%8E&enabled=true&organization_id=org-1&limit=20',
    )
    expect(requests[2]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-quick-reply',
      'Idempotency-Key': 'quick-reply-create-123456',
    })
    expect(JSON.parse(String(requests[2]?.init?.body))).toMatchObject({
      title: '欢迎语',
      organization_id: 'org-1',
    })
    expect(requests[3]?.init?.headers).toMatchObject({
      'If-Match': '"1"',
      'X-CSRF-Token': 'csrf-quick-reply',
    })
    expect(requests[4]?.init?.headers).toMatchObject({
      'If-Match': '"2"',
      'X-CSRF-Token': 'csrf-quick-reply',
    })
  })

  it('manages F10 contacts, consent history and opt-out mutations', async () => {
    const contact = {
      id: '11111111-1111-4111-8111-111111111111',
      phone: null,
      phone_masked: '+86****8000',
      display_name: '客户 A',
      tags: ['lead', 'vip'],
      source: 'manual',
      suppressed: true,
      version: 2,
    }
    const consent = {
      id: '22222222-2222-4222-8222-222222222222',
      contact_id: contact.id,
      channel: 'whatsapp',
      purpose: 'marketing' as const,
      action: 'withdraw' as const,
      source: 'member_request',
      evidence_ref: 'request-1',
      policy_version: 'policy-v1',
      occurred_at: '2026-10-25T12:00:00Z',
    }
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-contacts' },
            trace_id: 'csrf-contacts',
          })
        }
        if (path === '/api/v1/contacts' && init?.method === 'POST') {
          return jsonResponse(201, { data: contact, trace_id: 'contact-create' })
        }
        if (path === `/api/v1/contacts/${contact.id}` && init?.method === 'PATCH') {
          return jsonResponse(200, {
            data: { ...contact, display_name: '客户 A2', version: 3 },
            trace_id: 'contact-update',
          })
        }
        if (
          path === `/api/v1/contacts/${contact.id}/consents`
          && init?.method === 'POST'
        ) {
          return jsonResponse(201, { data: consent, trace_id: 'consent-create' })
        }
        if (path === `/api/v1/contacts/${contact.id}/opt-out`) {
          return jsonResponse(204, null)
        }
        if (path === `/api/v1/contacts/${contact.id}/consents`) {
          return jsonResponse(200, {
            data: [consent],
            trace_id: 'consent-list',
          })
        }
        if (path === `/api/v1/contacts/${contact.id}`) {
          return jsonResponse(200, { data: contact, trace_id: 'contact-read' })
        }
        return jsonResponse(200, {
          data: [contact],
          page: { limit: 20, next_cursor: 'cursor-contacts' },
          trace_id: 'contact-list',
        })
      }) as unknown as typeof fetch,
    })

    const listed = await client.listContacts({
      q: '客户',
      tag: 'vip',
      limit: 20,
      cursor: 'cursor-1',
    })
    const created = await client.createContact({
      phone: '13800138000',
      default_region: 'CN',
      display_name: '客户 A',
      source: 'manual',
      tags: ['lead', 'vip'],
    })
    const read = await client.getContact(contact.id)
    const updated = await client.updateContact(
      contact.id,
      { display_name: '客户 A2', tags: ['customer'] },
      2,
    )
    const history = await client.listConsents(contact.id)
    const createdConsent = await client.createConsent(contact.id, {
      channel: 'whatsapp',
      purpose: 'marketing',
      action: 'withdraw',
      source: 'member_request',
      evidence_ref: 'request-1',
      policy_version: 'policy-v1',
      occurred_at: '2026-10-25T12:00:00Z',
    })
    await client.optOutContact(contact.id, {
      channel: 'whatsapp',
      reason: 'requested',
    })

    expect(listed.data[0]?.phone).toBeNull()
    expect(listed.page.next_cursor).toBe('cursor-contacts')
    expect(created.data.tags).toEqual(['lead', 'vip'])
    expect(read.data.phone_masked).toBe('+86****8000')
    expect(updated.data.version).toBe(3)
    expect(history.data[0]?.action).toBe('withdraw')
    expect(createdConsent.data.purpose).toBe('marketing')
    expect(requests[0]?.input).toBe(
      '/api/v1/contacts?q=%E5%AE%A2%E6%88%B7&tag=vip&limit=20&cursor=cursor-1',
    )
    expect(requests[2]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-contacts',
    })
    expect(requests[4]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-contacts',
      'If-Match': '"2"',
    })
    expect(requests[6]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-contacts',
    })
    expect(JSON.parse(String(requests[6]?.init?.body))).toMatchObject({
      purpose: 'marketing',
      action: 'withdraw',
    })
    expect(requests[7]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-contacts',
    })
    expect(JSON.parse(String(requests[7]?.init?.body))).toEqual({
      channel: 'whatsapp',
      reason: 'requested',
    })
  })

  it('manages F10.01A manual imports, rows, resolutions and confirmation', async () => {
    const importId = '11111111-1111-4111-8111-111111111111'
    const job = {
      id: '22222222-2222-4222-8222-222222222222',
      kind: 'contact_import_validate',
      status: 'pending' as const,
      processed: 0,
      succeeded: 0,
      failed: 0,
      resource: {
        type: 'contact_import',
        id: importId,
        url: `/api/v1/contact-imports/${importId}`,
      },
      result_resource: null,
      error_code: null,
      created_at: '2026-10-26T10:00:00Z',
      status_url: '/api/v1/jobs/22222222-2222-4222-8222-222222222222',
      version: 1,
    }
    const contactImport = {
      id: importId,
      source_kind: 'manual' as const,
      status: 'ready' as const,
      counts: {
        total: 2,
        valid: 1,
        error: 0,
        duplicate: 0,
        conflict: 1,
      },
      default_region: 'CN',
      source_hash: 'a'.repeat(64),
      config_hash: 'b'.repeat(64),
      validation_job_id: job.id,
      processing_job_id: null,
      confirmed_by: null,
      created_at: '2026-10-26T10:00:00Z',
      version: 2,
    }
    const row = {
      id: '33333333-3333-4333-8333-333333333333',
      row_number: 1,
      normalized_contact_ref: 'c'.repeat(64),
      phone: '+86****1234',
      phone_masked: '+86****1234',
      display_name: '客户 A',
      variables: { first_name: 'A' },
      disposition: 'conflict' as const,
      selected: false,
      error_codes: ['VARIABLE_CONFLICT'],
      contact_id: null,
    }
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-import' },
            trace_id: 'csrf-import',
          })
        }
        if (path === '/api/v1/contact-imports/manual') {
          return jsonResponse(202, { data: job, trace_id: 'import-create' })
        }
        if (path === `/api/v1/contact-imports/${importId}/row-resolutions`) {
          return jsonResponse(202, { data: job, trace_id: 'import-resolve' })
        }
        if (path === `/api/v1/contact-imports/${importId}/confirm`) {
          return jsonResponse(202, {
            data: { ...job, kind: 'contact_import_apply' },
            trace_id: 'import-confirm',
          })
        }
        if (path.startsWith(`/api/v1/contact-imports/${importId}/rows`)) {
          return jsonResponse(200, {
            data: [row],
            page: { limit: 20, next_cursor: 'row-cursor' },
            trace_id: 'import-rows',
          })
        }
        if (path === `/api/v1/contact-imports/${importId}`) {
          return jsonResponse(200, {
            data: contactImport,
            trace_id: 'import-detail',
          })
        }
        if (path === `/api/v1/jobs/${job.id}`) {
          return jsonResponse(200, { data: job, trace_id: 'job-read' })
        }
        return jsonResponse(500, { error: { code: 'unexpected', message: path } })
      }) as unknown as typeof fetch,
    })

    const created = await client.createManualContactImport(
      {
        rows: [
          {
            phone: '13900001234',
            display_name: '客户 A',
            variables: { first_name: 'A' },
          },
        ],
        default_region: 'CN',
      },
      'manual-import-create-0001',
    )
    const detail = await client.getContactImport(importId)
    const rows = await client.listContactImportRows(importId, {
      disposition: 'conflict',
      limit: 20,
    })
    const resolved = await client.resolveContactImport(
      importId,
      {
        choices: [
          {
            normalized_contact_ref: row.normalized_contact_ref,
            row_id: row.id,
          },
        ],
      },
      2,
    )
    const confirmed = await client.confirmContactImport(
      importId,
      {
        source_hash: contactImport.source_hash,
        config_hash: contactImport.config_hash,
      },
      2,
      'manual-import-confirm-0001',
    )
    const readJob = await client.getJob(job.id)

    expect(created.data.resource.id).toBe(importId)
    expect(detail.data.counts.conflict).toBe(1)
    expect(rows.data[0]?.phone).toBe('+86****1234')
    expect(rows.page.next_cursor).toBe('row-cursor')
    expect(resolved.data.kind).toBe('contact_import_validate')
    expect(confirmed.data.kind).toBe('contact_import_apply')
    expect(readJob.data.id).toBe(job.id)
    expect(requests[1]?.input).toBe('/api/v1/contact-imports/manual')
    expect(requests[1]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-import',
      'Idempotency-Key': 'manual-import-create-0001',
    })
    expect(requests[3]?.input).toBe(
      `/api/v1/contact-imports/${importId}/rows?disposition=conflict&limit=20`,
    )
    expect(requests[4]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-import',
      'If-Match': '"2"',
    })
    expect(requests[5]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-import',
      'If-Match': '"2"',
      'Idempotency-Key': 'manual-import-confirm-0001',
    })
  })

  it('manages F20.01-A private uploads without exposing storage metadata', async () => {
    const fileId = '33333333-3333-4333-8333-333333333333'
    const intent = {
      file_id: fileId,
      upload_url: '/api/v1/file-uploads/private-capability',
      expires_at: '2026-10-27T02:15:00.000000Z',
      version: 1,
    }
    const file = {
      id: fileId,
      purpose: 'contact_import' as const,
      filename: 'contacts.csv',
      declared_mime: 'text/csv',
      detected_mime: 'text/csv',
      size_bytes: 42,
      sha256: 'a'.repeat(64),
      status: 'ready' as const,
      scan_engine: 'clamav',
      scan_checked_at: '2026-10-27T02:00:01.000000Z',
      error_code: null,
      created_at: '2026-10-27T02:00:00.000000Z',
      updated_at: '2026-10-27T02:00:01.000000Z',
      version: 4,
    }
    const job = {
      id: '44444444-4444-4444-8444-444444444444',
      kind: 'file_scan',
      status: 'pending' as const,
      processed: 0,
      succeeded: 0,
      failed: 0,
      resource: { type: 'file', id: fileId, url: `/api/v1/files/${fileId}` },
      result_resource: null,
      error_code: null,
      created_at: '2026-10-27T02:00:00.000000Z',
      status_url: '/api/v1/jobs/44444444-4444-4444-8444-444444444444',
      version: 1,
    }
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-files' },
            trace_id: 'csrf-files',
          })
        }
        if (path === '/api/v1/files/upload-intents') {
          return jsonResponse(201, { data: intent, trace_id: 'file-intent' })
        }
        if (path === intent.upload_url) {
          return { ok: true, status: 204 } as unknown as Response
        }
        if (path === `/api/v1/files/${fileId}/complete`) {
          return jsonResponse(202, { data: job, trace_id: 'file-complete' })
        }
        if (path === `/api/v1/files/${fileId}`) {
          return jsonResponse(200, { data: file, trace_id: 'file-detail' })
        }
        return jsonResponse(200, {
          data: [file],
          page: { limit: 20, next_cursor: 'file-cursor' },
          trace_id: 'file-list',
        })
      }) as unknown as typeof fetch,
    })

    const created = await client.createFileUploadIntent(
      {
        filename: 'contacts.csv',
        mime: 'text/csv',
        size_bytes: 42,
        purpose: 'contact_import',
      },
      'file-intent-create-123456',
    )
    await client.uploadPrivateFile(intent.upload_url, new Uint8Array([1, 2, 3]))
    const completed = await client.completePrivateFile(fileId, {
      sha256: file.sha256,
    })
    const detail = await client.getPrivateFile(fileId)
    const listed = await client.listPrivateFiles({
      purpose: 'contact_import',
      status: 'ready',
      limit: 20,
    })

    expect(created.data.upload_url).toBe(intent.upload_url)
    expect(completed.data.kind).toBe('file_scan')
    expect(detail.data.status).toBe('ready')
    expect(listed.page.next_cursor).toBe('file-cursor')
    expect(requests[1]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-files',
      'Idempotency-Key': 'file-intent-create-123456',
    })
    expect(requests[2]?.init).toMatchObject({
      method: 'PUT',
    })
    expect(requests[2]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-files',
    })
    expect(requests[3]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-files',
    })
    expect(requests[5]?.input).toBe(
      '/api/v1/files?purpose=contact_import&status=ready&limit=20',
    )
  })

  it('inspects and creates F10.01-B imports from ready files', async () => {
    const fileId = '77777777-7777-4777-8777-777777777777'
    const importId = '88888888-8888-4888-8888-888888888888'
    const mapping = {
      phone: 'Phone',
      display_name: 'Name',
      first_name: null,
      last_name: null,
      other: null,
      custom: { company: 'Company' },
    }
    const job = {
      id: '99999999-9999-4999-8999-999999999999',
      kind: 'contact_import_validate',
      status: 'pending' as const,
      processed: 0,
      succeeded: 0,
      failed: 0,
      resource: {
        type: 'contact_import',
        id: importId,
        url: `/api/v1/contact-imports/${importId}`,
      },
      result_resource: null,
      error_code: null,
      created_at: '2026-10-26T10:00:00Z',
      status_url: '/api/v1/jobs/99999999-9999-4999-8999-999999999999',
      version: 1,
    }
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-f10b' },
            trace_id: 'csrf-f10b',
          })
        }
        if (path === `/api/v1/contact-imports/files/${fileId}/columns`) {
          return jsonResponse(200, {
            data: {
              file_id: fileId,
              columns: ['Phone', 'Name', 'Company'],
              suggested_mapping: mapping,
            },
            trace_id: 'file-columns',
          })
        }
        if (path === '/api/v1/contact-imports') {
          return jsonResponse(202, { data: job, trace_id: 'file-import' })
        }
        return jsonResponse(500, {
          error: { code: 'unexpected', message: path },
        })
      }) as unknown as typeof fetch,
    })

    const inspected = await client.inspectContactImportFile(fileId)
    const created = await client.createFileContactImport(
      {
        file_id: fileId,
        mapping,
        default_region: 'CN',
      },
      'f10b-file-import-create-0001',
    )

    expect(inspected.data.columns).toEqual(['Phone', 'Name', 'Company'])
    expect(inspected.data.suggested_mapping?.custom?.company).toBe('Company')
    expect(created.data.kind).toBe('contact_import_validate')
    expect(requests[0]?.input).toBe(
      `/api/v1/contact-imports/files/${fileId}/columns`,
    )
    expect(requests[2]?.input).toBe('/api/v1/contact-imports')
    expect(requests[2]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-f10b',
      'Idempotency-Key': 'f10b-file-import-create-0001',
    })
    expect(JSON.parse(String(requests[2]?.init?.body))).toEqual({
      file_id: fileId,
      mapping,
      default_region: 'CN',
    })
  })

  it('requests F20.02-A private file deletion with CAS and idempotency', async () => {
    const fileId = '99999999-9999-4999-8999-999999999999'
    const jobId = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        if (String(input) === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-file-delete' },
            trace_id: 'csrf-file-delete',
          })
        }
        return jsonResponse(202, {
          data: {
            id: jobId,
            kind: 'file_delete',
            status: 'pending',
            processed: 0,
            succeeded: 0,
            failed: 0,
            resource: {
              type: 'file',
              id: fileId,
              url: `/api/v1/files/${fileId}`,
            },
            result_resource: null,
            error_code: null,
            created_at: '2026-10-26T10:00:00Z',
            status_url: `/api/v1/jobs/${jobId}`,
            version: 1,
          },
          trace_id: 'file-delete',
        })
      }) as unknown as typeof fetch,
    })

    const result = await client.deletePrivateFile(
      fileId,
      3,
      'file-delete-request-0001',
    )

    expect(result.data.kind).toBe('file_delete')
    expect(requests[1]?.input).toBe(`/api/v1/files/${fileId}`)
    expect(requests[1]?.init?.method).toBe('DELETE')
    expect(requests[1]?.init?.headers).toMatchObject({
      'If-Match': '"3"',
      'Idempotency-Key': 'file-delete-request-0001',
      'X-CSRF-Token': 'csrf-file-delete',
    })
  })

  it('creates F20.02-B2A session-bound private file download tickets', async () => {
    const fileId = '12121212-1212-4212-8212-121212121212'
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        if (String(input) === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-private-download' },
            trace_id: 'csrf',
          })
        }
        return jsonResponse(200, {
          data: {
            ticket_url: '/api/v1/file-downloads/session-ticket',
            expires_at: '2026-10-27T10:01:00Z',
          },
          trace_id: 'file-ticket',
        })
      }) as unknown as typeof fetch,
    })

    const ticket = await client.createPrivateFileDownloadTicket(fileId)

    expect(ticket.data.ticket_url).toBe(
      '/api/v1/file-downloads/session-ticket',
    )
    expect(requests[1]?.input).toBe(
      `/api/v1/files/${fileId}/download-tickets`,
    )
    expect(requests[1]?.init?.method).toBe('POST')
    expect(requests[1]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-private-download',
    })
    expect(
      (requests[1]?.init?.headers as Record<string, string>)[
        'Idempotency-Key'
      ],
    ).toBeUndefined()
  })

  it('creates, reads and downloads F10.01-C import error exports', async () => {
    const importId = '99999999-9999-4999-8999-999999999999'
    const exportId = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
    const job = {
      id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
      kind: 'export_generate',
      status: 'pending' as const,
      processed: 0,
      succeeded: 0,
      failed: 0,
      resource: {
        type: 'export',
        id: exportId,
        url: `/api/v1/exports/${exportId}`,
      },
      result_resource: null,
      error_code: null,
      created_at: '2026-10-26T10:00:00Z',
      status_url: '/api/v1/jobs/bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
      version: 1,
    }
    const details = {
      id: exportId,
      dataset: 'import_errors' as const,
      status: 'succeeded' as const,
      file_id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
      expires_at: '2026-10-27T10:00:00Z',
      created_at: '2026-10-26T10:00:00Z',
      version: 2,
    }
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-export' },
            trace_id: 'csrf-export',
          })
        }
        if (path === '/api/v1/exports' && init?.method === 'POST') {
          return jsonResponse(202, { data: job, trace_id: 'export-create' })
        }
        if (path === `/api/v1/exports/${exportId}`) {
          return jsonResponse(200, { data: details, trace_id: 'export-read' })
        }
        if (path === `/api/v1/exports/${exportId}/download-tickets`) {
          return jsonResponse(200, {
            data: {
              ticket_url: '/api/v1/file-downloads/session-ticket',
              expires_at: '2026-10-26T10:01:00Z',
            },
            trace_id: 'download-ticket',
          })
        }
        return jsonResponse(500, {
          error: { code: 'unexpected', message: path },
        })
      }) as unknown as typeof fetch,
    })

    const created = await client.createImportErrorExport(
      {
        dataset: 'import_errors',
        filters: { import_id: importId },
        fields: ['row_number', 'error_codes', 'phone_masked'],
      },
      'import-error-export-0001',
    )
    const read = await client.getExport(exportId)
    const ticket = await client.createExportDownloadTicket(exportId)

    expect(created.data.kind).toBe('export_generate')
    expect(read.data.status).toBe('succeeded')
    expect(ticket.data.ticket_url).toBe('/api/v1/file-downloads/session-ticket')
    expect(requests[1]?.input).toBe('/api/v1/exports')
    expect(requests[1]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-export',
      'Idempotency-Key': 'import-error-export-0001',
    })
    expect(JSON.parse(String(requests[1]?.init?.body))).toEqual({
      dataset: 'import_errors',
      filters: { import_id: importId },
      fields: ['row_number', 'error_codes', 'phone_masked'],
    })
    expect(requests[3]?.input).toBe(
      `/api/v1/exports/${exportId}/download-tickets`,
    )
    expect(requests[3]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-export',
    })
  })

  it('creates F10.03-A authorized contact exports', async () => {
    const exportId = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd'
    const job = {
      id: 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',
      kind: 'export_generate',
      status: 'pending' as const,
      processed: 0,
      succeeded: 0,
      failed: 0,
      resource: {
        type: 'export',
        id: exportId,
        url: `/api/v1/exports/${exportId}`,
      },
      result_resource: null,
      error_code: null,
      created_at: '2026-10-26T10:00:00Z',
      status_url: '/api/v1/jobs/eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',
      version: 1,
    }
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-contact-export' },
            trace_id: 'csrf-contact-export',
          })
        }
        if (path === '/api/v1/exports' && init?.method === 'POST') {
          return jsonResponse(202, {
            data: job,
            trace_id: 'contact-export-create',
          })
        }
        return jsonResponse(500, {
          error: { code: 'unexpected', message: path },
        })
      }) as unknown as typeof fetch,
    })

    const created = await client.createExport(
      {
        dataset: 'contacts',
        filters: { tag: 'vip', source: 'manual', suppressed: false },
        include_full_phone: true,
      },
      'contact-export-0001',
    )

    expect(created.data.kind).toBe('export_generate')
    expect(requests[1]?.input).toBe('/api/v1/exports')
    expect(requests[1]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-contact-export',
      'Idempotency-Key': 'contact-export-0001',
    })
    expect(JSON.parse(String(requests[1]?.init?.body))).toEqual({
      dataset: 'contacts',
      filters: { tag: 'vip', source: 'manual', suppressed: false },
      include_full_phone: true,
    })
  })

  it('manages F07.01-A web-support conversations and member message cursors', async () => {
    const conversation = {
      id: '11111111-1111-4111-8111-111111111111',
      visitor_session_id: '22222222-2222-4222-8222-222222222222',
      visitor_label: '访客 22222222',
      publication_id: null,
      previous_conversation_id: null,
      assignee_id: null,
      status: 'open' as const,
      last_message_seq: 1,
      last_message_at: '2026-10-25T12:00:00Z',
      unread_count: 1,
      my_read_seq: 0,
      hidden_before_seq: 0,
      version: 1,
    }
    const message = {
      id: '33333333-3333-4333-8333-333333333333',
      conversation_id: conversation.id,
      sender_type: 'visitor' as const,
      sender_id: conversation.visitor_session_id,
      client_message_id: '44444444-4444-4444-8444-444444444444',
      seq: 1,
      text: '请问怎么购买？',
      occurred_at: '2026-10-25T12:00:00Z',
      version: 1,
    }
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-web-support' },
            trace_id: 'csrf-web-support',
          })
        }
        if (path === `/api/v1/visitor-conversations/${conversation.id}/messages`) {
          return jsonResponse(init?.method === 'POST' ? 201 : 200, {
            data: init?.method === 'POST'
              ? {
                  ...message,
                  id: '55555555-5555-4555-8555-555555555555',
                  sender_type: 'member',
                  sender_id: 'member-1',
                  seq: 2,
                  text: '您好，请讲。',
                }
              : [message],
            page: init?.method === 'POST'
              ? undefined
              : { limit: 100, next_cursor: null },
            trace_id: 'web-support-messages',
          })
        }
        if (path.endsWith('/hide-before')) return jsonResponse(204, null)
        return jsonResponse(200, {
          data: path === '/api/v1/visitor-conversations'
            ? [conversation]
            : { ...conversation, status: 'assigned', version: 2 },
          page: path === '/api/v1/visitor-conversations'
            ? { limit: 20, next_cursor: null }
            : undefined,
          trace_id: 'web-support',
        })
      }) as unknown as typeof fetch,
    })

    await client.listVisitorConversations({ status: 'open', limit: 20 })
    await client.getVisitorConversation(conversation.id)
    await client.claimVisitorConversation(conversation.id, 1)
    await client.listVisitorMessages(conversation.id, { limit: 100 })
    await client.sendVisitorMessage(
      conversation.id,
      {
        client_message_id: '66666666-6666-4666-8666-666666666666',
        text: '您好，请讲。',
      },
    )
    await client.markVisitorConversationRead(conversation.id, {
      message_id: message.id,
    })
    await client.hideVisitorMessages(conversation.id, {
      message_id: message.id,
    })

    expect(requests[0]?.input).toBe(
      '/api/v1/visitor-conversations?status=open&limit=20',
    )
    expect(requests[3]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-web-support',
      'If-Match': '"1"',
    })
    expect(JSON.parse(String(requests[5]?.init?.body))).toMatchObject({
      text: '您好，请讲。',
    })
    expect(requests[6]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-web-support',
    })
    expect(requests[7]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-web-support',
    })
  })

  it('manages F09 keyword rules, hits, baselines and scans', async () => {
    const rule = {
      id: '11111111-1111-4111-8111-111111111111',
      phrase: '报价',
      mode: 'contains' as const,
      enabled: true,
      rule_version: 1,
      version: 1,
    }
    const hit = {
      id: '22222222-2222-4222-8222-222222222222',
      rule_id: rule.id,
      rule_version: 1,
      message_id: '33333333-3333-4333-8333-333333333333',
      conversation_id: '44444444-4444-4444-8444-444444444444',
      hit_seq: 7,
      matched_at: '2026-10-23T12:00:00Z',
      body_preview: '请报价',
    }
    const scan = {
      id: '55555555-5555-4555-8555-555555555555',
      job_id: '66666666-6666-4666-8666-666666666666',
      mode: 'range' as const,
      status: 'pending' as const,
      from_at: '2026-10-23T11:00:00Z',
      to_at: '2026-10-23T12:00:00Z',
      processed: 0,
      succeeded: 0,
      failed: 0,
      error_code: null,
      last_success_watermark: null,
      created_at: '2026-10-23T12:00:01Z',
    }
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-keywords' },
            trace_id: 'csrf-keywords',
          })
        }
        if (path === '/api/v1/keyword-monitor/summary') {
          return jsonResponse(200, {
            data: {
              rule_count: 1,
              enabled_count: 1,
              hit_count: 1,
              new_count: 1,
              baseline_seq: 0,
              latest_hit_seq: 7,
              last_scan: null,
            },
            trace_id: 'keyword-summary',
          })
        }
        if (path.startsWith('/api/v1/keyword-hits?')) {
          return jsonResponse(200, {
            data: [hit],
            page: { limit: 20, next_cursor: null },
            trace_id: 'keyword-hits',
          })
        }
        if (path === '/api/v1/keyword-view-baselines') {
          return jsonResponse(200, {
            data: { baseline_seq: 7, version: 1 },
            trace_id: 'keyword-baseline',
          })
        }
        if (path === '/api/v1/keyword-scans' && init?.method === 'POST') {
          return jsonResponse(202, { data: scan, trace_id: 'keyword-scan-create' })
        }
        if (path === `/api/v1/keyword-scans/${scan.id}`) {
          return jsonResponse(200, {
            data: { ...scan, status: 'succeeded', processed: 1, succeeded: 1 },
            trace_id: 'keyword-scan-read',
          })
        }
        if (path === '/api/v1/keyword-rules' && init?.method === 'POST') {
          return jsonResponse(201, { data: rule, trace_id: 'keyword-create' })
        }
        if (path === `/api/v1/keyword-rules/${rule.id}` && init?.method === 'PATCH') {
          return jsonResponse(200, {
            data: { ...rule, phrase: '询价', version: 2, rule_version: 2 },
            trace_id: 'keyword-update',
          })
        }
        if (path === `/api/v1/keyword-rules/${rule.id}` && init?.method === 'DELETE') {
          return jsonResponse(204, null)
        }
        if (path.startsWith('/api/v1/keyword-rules?')) {
          return jsonResponse(200, {
            data: [rule],
            page: { limit: 20, next_cursor: null },
            trace_id: 'keyword-rules',
          })
        }
        return jsonResponse(500, { error: { code: 'unexpected', message: path } })
      }) as unknown as typeof fetch,
    })

    const rules = await client.listKeywordRules({
      q: '报价',
      enabled: true,
      limit: 20,
    })
    await client.createKeywordRule(
      { phrase: '报价', mode: 'contains', enabled: true },
      'keyword-create-123456',
    )
    await client.updateKeywordRule(rule.id, { phrase: '询价' }, 1)
    await client.disableKeywordRule(rule.id, 2)
    const summary = await client.getKeywordMonitorSummary()
    const hits = await client.listKeywordHits({
      only_new: true,
      chat_id_query: '_',
      content_query: '%',
      limit: 20,
    })
    await client.captureKeywordBaseline()
    const createdScan = await client.createKeywordScan({
      mode: 'range',
      from_at: scan.from_at,
      to_at: scan.to_at,
    })
    const readScan = await client.getKeywordScan(scan.id)

    expect(rules.data[0]?.phrase).toBe('报价')
    expect(summary.data.new_count).toBe(1)
    expect(hits.data[0]?.body_preview).toBe('请报价')
    expect(createdScan.data.status).toBe('pending')
    expect(readScan.data.status).toBe('succeeded')
    expect(requests[0]?.input).toBe(
      '/api/v1/keyword-rules?q=%E6%8A%A5%E4%BB%B7&enabled=true&limit=20',
    )
    expect(requests[2]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-keywords',
      'Idempotency-Key': 'keyword-create-123456',
    })
    expect(requests[3]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-keywords',
      'If-Match': '"1"',
    })
    expect(requests[6]?.input).toBe(
      '/api/v1/keyword-hits?only_new=true&chat_id_query=_&content_query=%25&limit=20',
    )
    expect(requests[7]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-keywords',
    })
    expect(JSON.parse(String(requests[8]?.init?.body))).toMatchObject({
      mode: 'range',
    })
  })

  it('sends X-Request-ID header for log correlation', async () => {
    let capturedHeaders: HeadersInit | undefined
    const client = new ApiClient({
      fetchImpl: (async (_input: unknown, init?: RequestInit) => {
        capturedHeaders = init?.headers
        return jsonResponse(200, { service_version: '0.1.0', api_version: '0.3.0' })
      }) as unknown as typeof fetch,
    })
    await client.getVersion()
    const headers = capturedHeaders as Record<string, string> | undefined
    expect(headers?.['X-Request-ID']).toBeTruthy()
  })

  it('throws ApiError with envelope code when present', async () => {
    const client = new ApiClient({
      fetchImpl: (async () =>
        jsonResponse(409, {
          error: { code: 'conflict', message: '资源冲突' },
          trace_id: 'r1',
        })) as unknown as typeof fetch,
    })
    await expect(client.getVersion()).rejects.toMatchObject({
      code: 'conflict',
      message: '资源冲突',
      status: 409,
    })
  })

  it('falls back to internal for non-json bodies', async () => {
    const client = new ApiClient({
      fetchImpl: (async () => jsonResponse(500, 'oops')) as unknown as typeof fetch,
    })
    await expect(client.getVersion()).rejects.toMatchObject({ code: 'internal' })
  })

  it('instance is an Error', async () => {
    const client = new ApiClient({
      fetchImpl: (async () => jsonResponse(500, 'oops')) as unknown as typeof fetch,
    })
    try {
      await client.getVersion()
    } catch (e) {
      expect(e).toBeInstanceOf(ApiError)
    }
  })

  it('posts tenant login with cookies and returns the session envelope', async () => {
    let captured: { input: unknown; init?: RequestInit } | undefined
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        captured = { input, init }
        return jsonResponse(200, { data: { tenant_code: 'acme' }, trace_id: 'r1' })
      }) as unknown as typeof fetch,
    })

    const result = await client.loginTenant({
      tenant_code: 'acme',
      username: 'owner@example.com',
      password: 'secret',
      remember: false,
    })

    expect('tenant_code' in result.data && result.data.tenant_code).toBe('acme')
    expect(captured?.input).toBe('/api/v1/auth/login')
    expect(captured?.init?.method).toBe('POST')
    expect(captured?.init?.credentials).toBe('include')
    expect(captured?.init?.headers).toMatchObject({ 'Content-Type': 'application/json' })
    expect(JSON.parse(String(captured?.init?.body))).toMatchObject({ tenant_code: 'acme' })
  })

  it('accepts an invitation through the public registration contract', async () => {
    let capturedBody = ''
    const client = new ApiClient({
      fetchImpl: (async (_input: unknown, init?: RequestInit) => {
        capturedBody = String(init?.body)
        return jsonResponse(201, { data: { id: 'member-1' }, trace_id: 'r2' })
      }) as unknown as typeof fetch,
    })

    const result = await client.acceptInvitation({
      invitation_token: 'token',
      login_name: 'owner',
      new_password: 'secret',
    })

    expect(result.data.id).toBe('member-1')
    expect(JSON.parse(capturedBody)).toEqual({
      invitation_token: 'token',
      login_name: 'owner',
      new_password: 'secret',
    })
  })

  it('verifies a tenant MFA challenge with the session cookie enabled', async () => {
    const client = new ApiClient({
      fetchImpl: (async (_input: unknown, init?: RequestInit) => {
        expect(init?.credentials).toBe('include')
        expect(JSON.parse(String(init?.body))).toEqual({ challenge_id: 'challenge-1', code: '123456' })
        return jsonResponse(200, { data: { tenant_code: 'acme' }, trace_id: 'r3' })
      }) as unknown as typeof fetch,
    })

    const result = await client.verifyTenantMfa({ challenge_id: 'challenge-1', code: '123456' })
    expect(result.data.tenant_code).toBe('acme')
  })

  it('fetches the JSON CSRF envelope and reuses it for mutation headers', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        if (requests.length === 1) {
          return jsonResponse(200, { data: { token: 'csrf-1' }, trace_id: 'csrf-trace' })
        }
        return jsonResponse(204, null)
      }) as unknown as typeof fetch,
    })

    await client.request('/api/v1/auth/logout', { method: 'POST' }, { csrf: true, ifMatch: '"7"', idempotencyKey: 'operation-123456' })

    expect(requests).toHaveLength(2)
    expect(requests[0]?.input).toBe('/api/v1/auth/csrf')
    expect(requests[1]?.init?.headers).toMatchObject({
      Accept: 'application/json',
      'X-CSRF-Token': 'csrf-1',
      'If-Match': '"7"',
      'Idempotency-Key': 'operation-123456',
    })
  })

  it('preserves trace details and Retry-After in ApiError', async () => {
    const client = new ApiClient({
      fetchImpl: (async () => ({
        ok: false,
        status: 429,
        headers: new Headers({ 'Retry-After': '17' }),
        json: async () => ({
          error: { code: 'RATE_LIMITED', message: '请求过于频繁', details: [{ field: 'login', reason: '稍后重试' }] },
          trace_id: 'trace-429',
        }),
      }) as unknown as Response) as unknown as typeof fetch,
    })

    await expect(client.getVersion()).rejects.toMatchObject({
      code: 'RATE_LIMITED',
      status: 429,
      traceId: 'trace-429',
      details: [{ field: 'login', reason: '稍后重试' }],
      retryAfterSeconds: 17,
    })
  })

  it('clears the cached CSRF token so a later mutation fetches a fresh token', async () => {
    let csrfCalls = 0
    const client = new ApiClient({
      fetchImpl: (async (input: unknown) => {
        if (input === '/api/v1/auth/csrf') {
          csrfCalls += 1
          return jsonResponse(200, { data: { token: `csrf-${csrfCalls}` }, trace_id: `trace-${csrfCalls}` })
        }
        return jsonResponse(204, null)
      }) as unknown as typeof fetch,
    })

    await client.request('/api/v1/auth/logout', { method: 'POST' }, { csrf: true })
    client.clearCsrf()
    await client.request('/api/v1/auth/logout', { method: 'POST' }, { csrf: true })

    expect(csrfCalls).toBe(2)
  })

  it('reads the current session from a single-resource JSON envelope', async () => {
    let capturedInput: unknown
    const client = new ApiClient({
      fetchImpl: (async (input: unknown) => {
        capturedInput = input
        return jsonResponse(200, {
          data: { tenant_code: 'acme', permissions: [], menus: [], expires_at: 'later', member: { id: 'member-1' } },
          trace_id: 'me-trace',
        })
      }) as unknown as typeof fetch,
    })

    const result = await client.getMe()

    expect(capturedInput).toBe('/api/v1/auth/me')
    expect(result.data.tenant_code).toBe('acme')
    expect(result.trace_id).toBe('me-trace')
  })

  it('lists sessions from the cursor list envelope', async () => {
    const client = new ApiClient({
      fetchImpl: (async (input: unknown) => {
        expect(input).toBe('/api/v1/auth/sessions')
        return jsonResponse(200, {
          data: [{ id: 'session-1', status: 'active', expires_at: 'later', last_seen_at: 'now' }],
          page: { limit: 20, next_cursor: null },
          trace_id: 'sessions-trace',
        })
      }) as unknown as typeof fetch,
    })

    const result = await client.listSessions()

    expect(result.data[0]?.id).toBe('session-1')
    expect(result.page.next_cursor).toBeNull()
  })

  it('sends CSRF on logout and session revocation, and accepts 204 without a JSON body', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        if (input === '/api/v1/auth/csrf') return jsonResponse(200, { data: { token: 'csrf-logout' }, trace_id: 'csrf' })
        return jsonResponse(204, null)
      }) as unknown as typeof fetch,
    })

    await client.logout()
    await client.revokeSession('session-1')

    expect(requests[1]?.input).toBe('/api/v1/auth/logout')
    expect(requests[1]?.init?.method).toBe('POST')
    expect(requests[1]?.init?.headers).toMatchObject({ 'X-CSRF-Token': 'csrf-logout' })
    expect(requests[2]?.input).toBe('/api/v1/auth/csrf')
    expect(requests[3]?.input).toBe('/api/v1/auth/sessions/session-1')
    expect(requests[3]?.init?.method).toBe('DELETE')
    expect(requests[3]?.init?.headers).toMatchObject({ 'X-CSRF-Token': 'csrf-logout' })
  })

  it('uses API02 JSON envelopes and mutation preconditions for organizations and members', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        if (input === '/api/v1/auth/csrf') return jsonResponse(200, { data: { token: 'csrf-api02' }, trace_id: 'csrf' })
        if (String(input).startsWith('/api/v1/organizations?')) return jsonResponse(200, { data: [], page: { limit: 20, next_cursor: null }, trace_id: 'org-list' })
        return jsonResponse(200, { data: { id: 'org-1', name: '销售部', parent_id: null, kind: 'department', enabled: true, version: 4 }, trace_id: 'org-write' })
      }) as unknown as typeof fetch,
    })

    const list = await client.listOrganizations({ limit: 20 })
    const created = await client.createOrganization({ name: '销售部', parent_id: null, kind: 'department' }, 'org-create-123456')
    const updated = await client.updateOrganization('org-1', { name: '新销售部' }, 4, 'org-update-123456')
    const disabled = await client.disableOrganization('org-1', 'org-disable-123456')

    expect(list.page.next_cursor).toBeNull()
    expect(created.data.id).toBe('org-1')
    expect(updated.data.version).toBe(4)
    expect(disabled.data.enabled).toBe(true)
    expect(requests[0]?.input).toBe('/api/v1/organizations?limit=20')
    expect(requests[1]?.input).toBe('/api/v1/auth/csrf')
    expect(requests[2]?.init?.headers).toMatchObject({ 'X-CSRF-Token': 'csrf-api02', 'Idempotency-Key': 'org-create-123456' })
    expect(requests[3]?.init?.headers).toMatchObject({ 'If-Match': '"4"', 'Idempotency-Key': 'org-update-123456' })
  })

  it('sends API02 invitation and member update JSON requests with exact fields', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        if (input === '/api/v1/auth/csrf') return jsonResponse(200, { data: { token: 'csrf-members' }, trace_id: 'csrf' })
        if (input === '/api/v1/members/invitations') return jsonResponse(202, { data: { id: 'job-1' }, invitation_token: 'once-token', trace_id: 'invite' })
        return jsonResponse(200, { data: { id: 'member-1', display_name: '成员', organization_id: 'org-1', status: 'active', role_ids: [], version: 2 }, trace_id: 'member' })
      }) as unknown as typeof fetch,
    })

    const invitation = await client.issueInvitation({ email: 'member@example.test', login_name: 'member', organization_id: 'org-1', role_ids: [] }, 'invite-123456')
    const member = await client.updateMember('member-1', { display_name: '新成员' }, 2, 'member-update-123456')

    expect(invitation.invitation_token).toBe('once-token')
    expect(member.data.version).toBe(2)
    expect(JSON.parse(String(requests[1]?.init?.body))).toEqual({ email: 'member@example.test', login_name: 'member', organization_id: 'org-1', role_ids: [] })
    expect(requests[2]?.init?.headers).toMatchObject({ 'If-Match': '"2"', 'Idempotency-Key': 'member-update-123456' })
  })

  it('reads API03 roles, permissions and menus through list JSON envelopes', async () => {
    const client = new ApiClient({
      fetchImpl: (async (input: unknown) => {
        const bodies: Record<string, unknown> = {
          '/api/v1/roles': { data: [], page: { limit: 20, next_cursor: null }, trace_id: 'roles' },
          '/api/v1/permissions': { data: [], page: { limit: 20, next_cursor: null }, trace_id: 'permissions' },
          '/api/v1/menus': { data: [], page: { limit: 20, next_cursor: null }, trace_id: 'menus' },
        }
        return jsonResponse(200, bodies[String(input)])
      }) as unknown as typeof fetch,
    })

    expect((await client.listRoles()).page.next_cursor).toBeNull()
    expect((await client.listPermissions()).trace_id).toBe('permissions')
    expect((await client.listMenus()).data).toEqual([])
  })

  it('uses API02 tenant/domain paths and preserves 201/202 JSON envelopes', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        if (input === '/api/v1/auth/csrf') return jsonResponse(200, { data: { token: 'csrf-tenants' }, trace_id: 'csrf' })
        if (String(input).startsWith('/api/v1/tenants?') || (input === '/api/v1/tenants/tenant-1/domains' && !init?.method)) return jsonResponse(200, { data: [], page: { limit: 20, next_cursor: null }, trace_id: 'tenants' })
        if (input === '/api/v1/tenants/tenant-1/domains') return jsonResponse(201, { data: { id: 'domain-1', host: 'example.test', version: 1, dns_verification_target: 'txt-value' }, trace_id: 'domain' })
        if (input === '/api/v1/tenants/tenant-1/domains/domain-1/verify') return jsonResponse(202, { data: { id: 'job-1', kind: 'domain.verify' }, trace_id: 'verify' })
        return jsonResponse(200, { data: { id: 'tenant-1', code: 'acme', name: 'Acme', status: 'active', timezone: 'UTC', version: 3 }, trace_id: 'tenant' })
      }) as unknown as typeof fetch,
    })

    const tenants = await client.listTenants({ limit: 20 })
    const created = await client.createTenant({ code: 'acme', name: 'Acme', timezone: 'UTC', plan_id: 'plan-1', admin_email: 'owner@example.test', expires_at: null }, 'tenant-create-123456')
    const updated = await client.updateTenant('tenant-1', { name: 'Acme Updated' }, 3, 'tenant-update-123456')
    const domains = await client.listTenantDomains('tenant-1')
    const domain = await client.createDomain('tenant-1', { host: 'example.test' }, 'domain-create-123456')
    const verification = await client.verifyDomain('tenant-1', 'domain-1', 'domain-verify-123456')

    expect(tenants.page.next_cursor).toBeNull()
    expect(created.data.id).toBe('tenant-1')
    expect(updated.data.version).toBe(3)
    expect(domains.data).toEqual([])
    expect(domain.data.dns_verification_target).toBe('txt-value')
    expect(verification.data.id).toBe('job-1')
    expect(requests.some(item => item.init?.headers && (item.init.headers as Record<string, string>)['If-Match'] === '"3"')).toBe(true)
    expect(requests.some(item => item.init?.headers && (item.init.headers as Record<string, string>)['Idempotency-Key'] === 'domain-verify-123456')).toBe(true)
  })

  it('keeps platform P authentication and CSRF paths separate from tenant M paths', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        if (input === '/api/v1/platform-auth/csrf') return jsonResponse(200, { data: { token: 'p-csrf' }, trace_id: 'p-csrf' })
        if (input === '/api/v1/platform-auth/login') return jsonResponse(202, { data: { challenge_kind: 'mfa', challenge_id: 'p-challenge', enrollment_challenge_id: null, expires_at: 'later' }, trace_id: 'p-login' })
        if (input === '/api/v1/platform-auth/mfa/verify') return jsonResponse(200, { data: { platform_member_id: 'platform-1', display_name: '平台管理员', permissions: ['platform.tenant.read'], authz_version: 2, expires_at: 'later' }, trace_id: 'p-mfa' })
        return jsonResponse(204, null)
      }) as unknown as typeof fetch,
    })

    const login = await client.loginPlatform({ email: 'platform@example.test', password: 'secret' })
    const session = await client.verifyPlatformMfa({ challenge_id: 'p-challenge', code: '123456' })
    await client.logoutPlatform()

    expect(login.data.challenge_id).toBe('p-challenge')
    expect(session.data.platform_member_id).toBe('platform-1')
    expect(requests.map(request => request.input)).toEqual([
      '/api/v1/platform-auth/login',
      '/api/v1/platform-auth/mfa/verify',
      '/api/v1/platform-auth/csrf',
      '/api/v1/platform-auth/logout',
    ])
    expect(requests[3]?.init?.headers).toMatchObject({ 'X-CSRF-Token': 'p-csrf' })
  })

  it('reads API06 conversations, messages and detail with cursor filters', async () => {
    const conversation = {
      id: 'conversation-1',
      connection_id: 'connection-1',
      contact_id: 'contact-1',
      contact_display_name: 'Alice',
      phone_masked: '+86****3210',
      external_chat_id: '8613800003210@s.whatsapp.net',
      last_message_at: '2026-10-23T08:00:00Z',
      last_inbound_at: '2026-10-23T08:00:00Z',
      unread_count: 2,
      archived: false,
      starred: true,
      assigned_membership_id: 'member-1',
      version: 3,
    }
    const message = {
      id: 'message-1',
      conversation_id: 'conversation-1',
      connection_id: 'connection-1',
      direction: 'inbound',
      kind: 'text',
      body: 'Hello',
      caption: null,
      file_id: null,
      external_message_id: 'wamid.1',
      occurred_at: '2026-10-23T08:00:00Z',
      status: null,
      version: 1,
    }
    const inputs: string[] = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown) => {
        const path = String(input)
        inputs.push(path)
        if (path.startsWith('/api/v1/conversations?')) {
          return jsonResponse(200, {
            data: [conversation],
            page: { limit: 25, next_cursor: 'conversation-next' },
            trace_id: 'conversation-list',
          })
        }
        if (path.startsWith('/api/v1/conversations/conversation-1/messages')) {
          return jsonResponse(200, {
            data: [message],
            page: { limit: 50, next_cursor: 'message-next' },
            trace_id: 'message-list',
          })
        }
        if (path === '/api/v1/conversations/conversation-1') {
          return jsonResponse(200, { data: conversation, trace_id: 'conversation-detail' })
        }
        if (path === '/api/v1/messages/message-1') {
          return jsonResponse(200, { data: message, trace_id: 'message-detail' })
        }
        throw new Error(`unexpected path: ${path}`)
      }) as unknown as typeof fetch,
    })

    const conversations = await client.listConversations({
      connection_id: 'connection-1',
      q: 'Alice',
      archived: false,
      starred: true,
      unread: true,
      limit: 25,
      cursor: 'conversation-cursor',
    })
    const detail = await client.getConversation('conversation-1')
    const messages = await client.listConversationMessages('conversation-1', {
      limit: 50,
      cursor: 'message-cursor',
    })
    const messageDetail = await client.getMessage('message-1')

    expect(conversations.data[0]?.unread_count).toBe(2)
    expect(detail.data.assigned_membership_id).toBe('member-1')
    expect(messages.page.next_cursor).toBe('message-next')
    expect(messageDetail.data.body).toBe('Hello')
    expect(inputs).toEqual([
      '/api/v1/conversations?connection_id=connection-1&q=Alice&archived=false&starred=true&unread=true&limit=25&cursor=conversation-cursor',
      '/api/v1/conversations/conversation-1',
      '/api/v1/conversations/conversation-1/messages?limit=50&cursor=message-cursor',
      '/api/v1/messages/message-1',
    ])
  })

  it('writes API06 archive, assignment and read state with exact preconditions', async () => {
    const conversation = {
      id: 'conversation-1',
      connection_id: 'connection-1',
      contact_id: 'contact-1',
      contact_display_name: 'Alice',
      phone_masked: null,
      external_chat_id: null,
      last_message_at: null,
      last_inbound_at: null,
      unread_count: 0,
      archived: true,
      starred: false,
      assigned_membership_id: 'member-2',
      version: 4,
    }
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        if (input === '/api/v1/auth/csrf') {
          return jsonResponse(200, { data: { token: 'csrf-conversation' }, trace_id: 'csrf' })
        }
        if (init?.method === 'PATCH' || String(input).endsWith('/assign')) {
          return jsonResponse(200, { data: conversation, trace_id: 'conversation-write' })
        }
        return jsonResponse(204, null)
      }) as unknown as typeof fetch,
    })

    const updated = await client.updateConversation(
      'conversation-1',
      { archived: true },
      3,
    )
    const assigned = await client.assignConversation(
      'conversation-1',
      { membership_id: 'member-2' },
      4,
    )
    await client.markConversationRead('conversation-1', {
      last_message_id: 'message-2',
    })

    expect(updated.data.archived).toBe(true)
    expect(assigned.data.assigned_membership_id).toBe('member-2')
    expect(requests[1]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-conversation',
      'If-Match': '"3"',
    })
    expect(JSON.parse(String(requests[1]?.init?.body))).toEqual({ archived: true })
    expect(requests[2]?.input).toBe('/api/v1/conversations/conversation-1/assign')
    expect(requests[2]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-conversation',
      'If-Match': '"4"',
    })
    expect(JSON.parse(String(requests[2]?.init?.body))).toEqual({
      membership_id: 'member-2',
    })
    expect(requests[3]?.input).toBe('/api/v1/conversations/conversation-1/read')
    expect(requests[3]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-conversation',
    })
    expect(JSON.parse(String(requests[3]?.init?.body))).toEqual({
      last_message_id: 'message-2',
    })
  })

  it('manages T05 API keys with CSRF, idempotency and CAS', async () => {
    const apiKey = {
      id: 'key-1',
      name: 'Server integration',
      prefix: 'AbCd1234',
      scopes: ['connections.read'],
      expires_at: '2026-11-23T00:00:00Z',
      status: 'active',
      version: 1,
    }
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-api-key' },
            trace_id: 'csrf',
          })
        }
        if (path === '/api/v1/api-keys' && init?.method === 'POST') {
          return jsonResponse(201, {
            data: {
              key: apiKey,
              secret: 'wak_AbCd1234_secret-once',
              secret_available: true,
            },
            trace_id: 'api-key-create',
          })
        }
        if (path.endsWith('/rotate')) {
          return jsonResponse(200, {
            data: {
              key: { ...apiKey, prefix: 'NewPrefix', version: 2 },
              secret: null,
              secret_available: false,
            },
            trace_id: 'api-key-rotate',
          })
        }
        if (init?.method === 'DELETE') return jsonResponse(204, null)
        if (path === '/api/v1/api-keys') {
          return jsonResponse(200, {
            data: [apiKey],
            page: { limit: 20, next_cursor: null },
            trace_id: 'api-key-list',
          })
        }
        throw new Error(`unexpected path: ${path}`)
      }) as unknown as typeof fetch,
    })

    const listed = await client.listApiKeys()
    const created = await client.createApiKey(
      {
        name: 'Server integration',
        scopes: ['connections.read'],
        resource_scope: { connection_ids: ['connection-1'] },
        expires_at: '2026-11-23T00:00:00Z',
      },
      'api-key-create-123456',
    )
    const rotated = await client.rotateApiKey('key-1', 1, 'api-key-rotate-123456')
    await client.revokeApiKey('key-1')

    expect(listed.data[0]?.prefix).toBe('AbCd1234')
    expect(created.data.secret_available).toBe(true)
    expect(rotated.data.key.version).toBe(2)
    expect(requests[1]?.input).toBe('/api/v1/auth/csrf')
    expect(requests[2]?.input).toBe('/api/v1/api-keys')
    expect(requests[2]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-api-key',
      'Idempotency-Key': 'api-key-create-123456',
    })
    expect(JSON.parse(String(requests[2]?.init?.body))).toEqual({
      name: 'Server integration',
      scopes: ['connections.read'],
      resource_scope: { connection_ids: ['connection-1'] },
      expires_at: '2026-11-23T00:00:00Z',
    })
    expect(requests[3]?.input).toBe('/api/v1/api-keys/key-1/rotate')
    expect(requests[3]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-api-key',
      'Idempotency-Key': 'api-key-rotate-123456',
      'If-Match': '"1"',
    })
    expect(requests[4]?.init?.method).toBe('DELETE')
    expect(requests[4]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-api-key',
    })
  })

  it('lists T05 API requests with normalized filter query parameters', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        return jsonResponse(200, {
          data: [{
            id: 'request-1',
            api_key_id: 'key-1',
            actor_id: 'key-1',
            route: '/api/v1/connections',
            method: 'GET',
            status_code: 200,
            duration_ms: 12,
            trace_id: 'trace-request',
            created_at: '2026-10-23T08:00:00Z',
          }],
          page: { limit: 20, next_cursor: 'cursor-1' },
          trace_id: 'api-requests',
        })
      }) as unknown as typeof fetch,
    })

    const result = await client.listApiRequests({
      from: '2026-10-23T00:00:00Z',
      to: '2026-10-23T23:59:59Z',
      key_id: 'key-1',
      actor_id: 'key-1',
      route: '/api/v1/connections',
      method: 'get',
      status_code: 200,
      limit: 20,
      cursor: 'next token',
    })

    expect(result.data[0]?.trace_id).toBe('trace-request')
    expect(requests[0]?.init?.headers).not.toHaveProperty('X-API-Key')
    expect(requests[0]?.init?.headers).not.toHaveProperty('Authorization')
    expect(String(requests[0]?.input)).toBe(
      '/api/v1/api-requests?from=2026-10-23T00%3A00%3A00Z'
      + '&to=2026-10-23T23%3A59%3A59Z'
      + '&key_id=key-1&actor_id=key-1'
      + '&route=%2Fapi%2Fv1%2Fconnections&method=get'
      + '&status_code=200&limit=20&cursor=next+token',
    )
  })

  it('creates only the fixed F08.03-A read_connection API test', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        if (String(input) === '/api/v1/auth/csrf') {
          return jsonResponse(200, { data: { token: 'csrf-api-test' }, trace_id: 'csrf' })
        }
        return jsonResponse(202, {
          data: {
            id: 'job-1', kind: 'api_test_read_connection', status: 'pending',
            processed: 0, succeeded: 0, failed: 0,
            resource: { type: 'connection', id: 'connection-1', url: '/api/v1/connections/connection-1' },
            result_resource: null, error_code: null, created_at: '2026-10-30T00:00:00Z',
            status_url: '/api/v1/jobs/job-1', version: 1, retry_of_job_id: null, cancel_requested_at: null,
          },
          trace_id: 'api-test',
        })
      }) as unknown as typeof fetch,
    })

    const result = await client.createApiTest({
      connection_id: 'connection-1',
      scenario: 'read_connection',
    })

    expect(result.data.kind).toBe('api_test_read_connection')
    expect(requests[1]?.input).toBe('/api/v1/api-tests')
    expect(requests[1]?.init?.headers).toMatchObject({ 'X-CSRF-Token': 'csrf-api-test' })
    expect(JSON.parse(String(requests[1]?.init?.body))).toEqual({
      connection_id: 'connection-1', scenario: 'read_connection',
    })
  })

  it('gets T05 API usage grouped by route without inventing metrics', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        return jsonResponse(200, {
          data: {
            from: '2026-10-23T00:00:00Z',
            to: '2026-10-23T23:59:59Z',
            group_by: 'route',
            totals: {
              request_count: 0,
              success_count: 0,
              client_error_count: 0,
              server_error_count: 0,
              other_count: 0,
              success_rate: null,
              average_duration_ms: null,
              max_duration_ms: null,
            },
            groups: [],
          },
          trace_id: 'api-usage',
        })
      }) as unknown as typeof fetch,
    })

    const result = await client.getApiUsage({
      from: '2026-10-23T00:00:00Z',
      to: '2026-10-23T23:59:59Z',
      key_id: 'key-1',
      actor_id: 'key-1',
      group_by: 'route',
      limit: 10,
    })

    expect(result.data.totals.success_rate).toBeNull()
    expect(String(requests[0]?.input)).toBe(
      '/api/v1/api-usage?from=2026-10-23T00%3A00%3A00Z'
      + '&to=2026-10-23T23%3A59%3A59Z'
      + '&key_id=key-1&actor_id=key-1&group_by=route&limit=10',
    )
  })

  it('reads F06.02A reply bases and queues text with CSRF and idempotency', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-f0602a' },
            trace_id: 'csrf',
          })
        }
        if (path === '/api/v1/conversations/conversation-1/reply-bases') {
          return jsonResponse(200, {
            data: {
              conversation_id: 'conversation-1',
              connection_ready: true,
              allowed_purposes: ['service'],
              bases: [{
                type: 'inbound_reply',
                id: 'message-1',
                body_preview: 'Hello',
                occurred_at: '2026-10-23T08:00:00Z',
              }],
            },
            trace_id: 'reply-bases',
          })
        }
        if (
          path === '/api/v1/conversations/conversation-1/messages' &&
          init?.method === 'POST'
        ) {
          return jsonResponse(202, {
            data: {
              id: 'message-outbound',
              conversation_id: 'conversation-1',
              connection_id: 'connection-1',
              direction: 'outbound',
              kind: 'text',
              body: 'Reply text',
              caption: null,
              file_id: null,
              external_message_id: null,
              occurred_at: '2026-10-23T08:01:00Z',
              status: 'queued',
              version: 1,
            },
            trace_id: 'message-send',
          })
        }
        throw new Error(`unexpected path: ${path}`)
      }) as unknown as typeof fetch,
    })

    const bases = await client.getConversationReplyBases('conversation-1')
    const queued = await client.sendConversationText(
      'conversation-1',
      {
        client_message_id: '3af2ce38-bcbe-44cd-a8fb-a172a6b2f11d',
        kind: 'text',
        text: 'Reply text',
        purpose: 'service',
        business_basis: {
          type: 'inbound_reply',
          id: 'message-1',
        },
      },
      'send-idempotency-123456',
    )

    expect(bases.data.bases[0]?.body_preview).toBe('Hello')
    expect(queued.data.status).toBe('queued')
    expect(requests[0]?.input).toBe(
      '/api/v1/conversations/conversation-1/reply-bases',
    )
    expect(requests[1]?.input).toBe('/api/v1/auth/csrf')
    expect(requests[2]?.input).toBe(
      '/api/v1/conversations/conversation-1/messages',
    )
    expect(requests[2]?.init?.method).toBe('POST')
    expect(requests[2]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-f0602a',
      'Idempotency-Key': 'send-idempotency-123456',
    })
    expect(JSON.parse(String(requests[2]?.init?.body))).toEqual({
      client_message_id: '3af2ce38-bcbe-44cd-a8fb-a172a6b2f11d',
      kind: 'text',
      text: 'Reply text',
      purpose: 'service',
      business_basis: {
        type: 'inbound_reply',
        id: 'message-1',
      },
    })
  })

  it('issues and downloads a session-bound message attachment ticket', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const content = new Blob(['image-bytes'], { type: 'image/png' })
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-media' },
            trace_id: 'csrf-media',
          })
        }
        if (path === '/api/v1/messages/message-media-1/attachment-tickets') {
          return jsonResponse(200, {
            data: {
              ticket_url: '/api/v1/file-downloads/media-ticket',
              expires_at: '2026-11-20T10:01:00Z',
            },
            trace_id: 'media-ticket',
          })
        }
        if (path === '/api/v1/file-downloads/media-ticket') {
          return new Response(content, {
            status: 200,
            headers: { 'Content-Type': 'image/png' },
          })
        }
        return jsonResponse(500, {
          error: { code: 'unexpected', message: path },
        })
      }) as unknown as typeof fetch,
    })

    const issued = await client.createMessageAttachmentTicket('message-media-1')
    const blob = await client.downloadPrivateBlob(issued.data.ticket_url)
    expect(await blob.text()).toBe('image-bytes')
    expect(requests[1]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-media',
    })
    expect(requests[2]?.init?.credentials).toBe('include')
  })

  it('writes API03 roles with CSRF, idempotency and If-Match headers', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        if (input === '/api/v1/auth/csrf') return jsonResponse(200, { data: { token: 'csrf-role' }, trace_id: 'csrf' })
        return jsonResponse(200, { data: { id: 'role-1', name: '客服', permission_codes: ['members.read'], enabled: true, version: 2 }, trace_id: 'role' })
      }) as unknown as typeof fetch,
    })

    const created = await client.createRole({ name: '客服', permission_codes: ['members.read'], enabled: true }, 'role-create-123456')
    const updated = await client.updateRole('role-1', { name: '高级客服', permission_codes: ['members.read'], enabled: true }, 2, 'role-update-123456')

    expect(created.data.id).toBe('role-1')
    expect(updated.data.version).toBe(2)
    expect(requests[1]?.init?.headers).toMatchObject({ 'X-CSRF-Token': 'csrf-role', 'Idempotency-Key': 'role-create-123456' })
    expect(requests[2]?.init?.headers).toMatchObject({ 'If-Match': '"2"', 'Idempotency-Key': 'role-update-123456' })
  })
})

describe('F21.03-A privacy request client', () => {
  it('creates, lists, approves and rejects privacy requests', async () => {
    const privacy = {
      id: '80000000-0000-4000-8000-000000000001',
      subject_type: 'contact' as const,
      subject_id: '70000000-0000-4000-8000-000000000001',
      action: 'erase' as const,
      reason: 'synthetic privacy request',
      decision: 'pending' as const,
      requested_by: '90000000-0000-4000-8000-000000000001',
      job_id: null,
      decided_by: null,
      decided_at: null,
      decision_reason: null,
      created_at: '2026-10-28T12:00:00Z',
      version: 1,
    }
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-privacy' },
            trace_id: 'csrf-privacy',
          })
        }
        if (path.endsWith('/approve')) {
          return jsonResponse(202, {
            data: {
              request: { ...privacy, decision: 'approved', version: 2 },
              job: {
                id: 'a0000000-0000-4000-8000-000000000001',
                kind: 'privacy_erase',
                status: 'pending',
                processed: 0,
                succeeded: 0,
                failed: 0,
                resource: { type: 'privacy_request', id: privacy.id, url: null },
                result_resource: null,
                error_code: null,
                created_at: '2026-10-28T12:00:00Z',
                status_url: `/api/v1/jobs/${privacy.id}`,
                version: 1,
                retry_of_job_id: null,
                cancel_requested_at: null,
              },
            },
            trace_id: 'privacy-approve',
          })
        }
        if (path.endsWith('/reject')) {
          return jsonResponse(200, {
            data: {
              ...privacy,
              decision: 'rejected',
              decision_reason: 'insufficient evidence',
              version: 2,
            },
            trace_id: 'privacy-reject',
          })
        }
        if (init?.method === 'POST') {
          return jsonResponse(201, { data: privacy, trace_id: 'privacy-create' })
        }
        return jsonResponse(200, {
          data: [privacy],
          page: { limit: 20, next_cursor: null },
          trace_id: 'privacy-list',
        })
      }) as unknown as typeof fetch,
    })

    const listed = await client.listPrivacyRequests({ decision: 'pending', limit: 20 })
    const created = await client.createPrivacyRequest(
      {
        subject_type: 'contact',
        subject_id: privacy.subject_id,
        action: 'erase',
        reason: privacy.reason,
      },
      'privacy-create-key-0001',
    )
    const approved = await client.approvePrivacyRequest(privacy.id, 1)
    const rejected = await client.rejectPrivacyRequest(
      privacy.id,
      1,
      { reason: 'insufficient evidence' },
    )

    expect(listed.data[0]?.decision).toBe('pending')
    expect(created.data.id).toBe(privacy.id)
    expect(approved.data.job.status).toBe('pending')
    expect(rejected.data.decision).toBe('rejected')
    expect(requests.map(call => call.input)).toContain(
      '/api/v1/privacy-requests?decision=pending&limit=20',
    )
  })
})

describe('F21.03-B1 privacy export client', () => {
  it('reads export status and requests a session-bound download ticket', async () => {
    const calls: Array<{ input: unknown; init?: RequestInit }> = []
    const exportView = {
      request_id: '80000000-0000-4000-8000-000000000001',
      status: 'succeeded' as const,
      file_id: 'a0000000-0000-4000-8000-000000000001',
      filename: 'contact-privacy.json',
      size_bytes: 512,
      sha256: 'a'.repeat(64),
      expires_at: '2026-10-29T12:00:00Z',
      error_code: null,
      download_available: true,
    }
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        calls.push({ input, init })
        if (input === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-privacy' },
            trace_id: 'csrf-privacy',
          })
        }
        if (String(input).endsWith('/download-tickets')) {
          return jsonResponse(200, {
            data: {
              ticket_url: '/api/v1/file-downloads/privacy-ticket',
              expires_at: '2026-10-28T12:01:00Z',
            },
            trace_id: 'privacy-ticket',
          })
        }
        return jsonResponse(200, {
          data: exportView,
          trace_id: 'privacy-export',
        })
      }) as unknown as typeof fetch,
    })

    const status = await client.getPrivacyExport(exportView.request_id)
    const ticket = await client.createPrivacyExportDownloadTicket(
      exportView.request_id,
    )

    expect(status.data.download_available).toBe(true)
    expect(ticket.data.ticket_url).toBe(
      '/api/v1/file-downloads/privacy-ticket',
    )
    expect(calls.map(call => call.input)).toContain(
      `/api/v1/privacy-requests/${exportView.request_id}/export`,
    )
    const ticketCall = calls.find(
      call => call.input ===
        `/api/v1/privacy-requests/${exportView.request_id}/download-tickets`,
    )
    expect(ticketCall?.init?.method).toBe('POST')
    expect(
      (ticketCall?.init?.headers as Record<string, string>)['X-CSRF-Token'],
    ).toBe('csrf-privacy')
  })
})

describe('F21.03-B2 privacy erase client', () => {
  it('reads PII-free erase status and the remote-copy notice', async () => {
    const requestId = '80000000-0000-4000-8000-000000000001'
    const calls: unknown[] = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown) => {
        calls.push(input)
        return jsonResponse(200, {
          data: {
            request_id: requestId,
            status: 'succeeded',
            counts: {
              consents: 1,
              conversations: 1,
              files: 2,
              identities: 1,
              import_rows: 1,
              keyword_hits: 1,
              messages: 2,
            },
            files_deleted: 2,
            completed_at: '2026-10-28T12:10:00Z',
            error_code: null,
            remote_copy_notice:
              'WhatsApp/Evolution 远端副本不由此操作撤回，备份按保留期淘汰。',
          },
          trace_id: 'privacy-erase',
        })
      }) as unknown as typeof fetch,
    })

    const result = await client.getPrivacyErase(requestId)

    expect(calls).toEqual([
      `/api/v1/privacy-requests/${requestId}/erase`,
    ])
    expect(result.data.status).toBe('succeeded')
    expect(result.data.files_deleted).toBe(2)
    expect(result.data.remote_copy_notice).toContain('WhatsApp')
  })
})

describe('API03 grant and support transport', () => {
  it('restores the current S view through its dedicated authenticated endpoint', async () => {
    const calls: unknown[] = []
    const view = { support_session_id: 's1', grant_id: 'g1', tenant_code: 'acme', allowed_actions: ['members.read'], resource_scope: {}, expires_at: 'later' }
    const client = new ApiClient({ fetchImpl: (async (input: unknown, init?: RequestInit) => {
      calls.push(input)
      expect(init?.credentials).toBe('include')
      return jsonResponse(200, { data: view, trace_id: 'me' })
    }) as typeof fetch })
    expect((await client.getSupportMe()).data).toEqual(view)
    expect(calls).toEqual(['/api/v1/support-auth/me'])
  })
  it('uses separate resource grant and support-session routes with separate CSRF scope', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        if (input === '/api/v1/auth/csrf') return jsonResponse(200, { data: { token: 'm-csrf' }, trace_id: 'm-csrf' })
        if (input === '/api/v1/support-auth/csrf') return jsonResponse(200, { data: { token: 's-csrf' }, trace_id: 's-csrf' })
        if (input === '/api/v1/resource-grants') return jsonResponse(201, { data: { id: 'grant-1', subject_type: 'member', subject_id: 'member-1', resource_type: 'organization', resource_id: 'org-1', actions: ['read'], expires_at: null, version: 1 }, trace_id: 'grant' })
        return jsonResponse(204, null)
      }) as unknown as typeof fetch,
    })

    const grant = await client.createResourceGrant({ subject_type: 'member', subject_id: 'member-1', resource_type: 'organization', resource_id: 'org-1', actions: ['read'], expires_at: null }, 'grant-create-123456')
    await client.logoutSupportSession('support-1')

    expect(grant.data.id).toBe('grant-1')
    expect(requests[1]?.init?.headers).toMatchObject({ 'X-CSRF-Token': 'm-csrf', 'Idempotency-Key': 'grant-create-123456' })
    expect(requests[2]?.input).toBe('/api/v1/support-auth/csrf')
    expect(requests[3]?.init?.headers).toMatchObject({ 'X-CSRF-Token': 's-csrf' })
  })
})

describe('API05 connection transport', () => {
  it('uses the frozen connection routes, query filters and mutation headers', async () => {
    const calls: Array<{ path: string; method: string; headers?: Record<string, string> }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        const path = String(input)
        calls.push({ path, method: init?.method ?? 'GET', headers: init?.headers as Record<string, string> | undefined })
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, { data: { token: 'csrf-connections' }, trace_id: 'csrf' })
        }
        if (path.startsWith('/api/v1/provider-configs') || path === '/api/v1/connections') {
          return jsonResponse(200, { data: [], page: { limit: 20, next_cursor: null }, trace_id: 'list' })
        }
        return jsonResponse(200, {
          data: {
            ok: true,
            intent_id: '00000000-0000-4000-8000-000000000101',
            connection_id: '00000000-0000-4000-8000-000000000102',
            status: 'pending_authorization',
            qr_code: null,
            expires_at: '2026-10-22T00:00:00Z',
          },
          trace_id: 'single',
        })
      }) as unknown as typeof fetch,
    })
    const connectionId = '00000000-0000-4000-8000-000000000102'
    const providerConfigId = '00000000-0000-4000-8000-000000000103'

    await client.listConnections({ q: 'Main', status: 'pending_authorization', limit: 20 })
    await client.createProviderConfig({ name: 'Evolution', provider: 'evolution' }, 'provider-create-123456')
    await client.startConnectionOnboarding(connectionId, 'onboarding-create-123456')
    await client.revokeConnection(connectionId, 'connection-revoke-123456')
    await client.createConnection({ name: 'Main', provider_config_id: providerConfigId }, 'connection-create-123456')

    expect(calls.map(call => [call.method, call.path])).toEqual([
      ['GET', '/api/v1/connections?q=Main&status=pending_authorization&limit=20'],
      ['GET', '/api/v1/auth/csrf'],
      ['POST', '/api/v1/provider-configs'],
      ['POST', `/api/v1/connections/${connectionId}/onboarding`],
      ['POST', `/api/v1/connections/${connectionId}/revoke`],
      ['POST', '/api/v1/connections'],
    ])
    expect(calls[2]?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-connections',
      'Idempotency-Key': 'provider-create-123456',
    })
    expect(calls[3]?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-connections',
      'Idempotency-Key': 'onboarding-create-123456',
    })
    expect(calls[4]?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-connections',
      'Idempotency-Key': 'connection-revoke-123456',
    })
  })
})

describe('F20.03-A announcement transport', () => {
  it('uses tenant routes, idempotency and exact announcement CAS versions', async () => {
    const announcement = {
      id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      title: '维护公告',
      body: '本周六维护。',
      published: false,
      expires_at: '2026-10-30T12:00:00.000000Z',
      organizations: [
        {
          id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
          name: '客服部',
          enabled: true,
        },
      ],
      version: 1,
    }
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-announcements' },
            trace_id: 'csrf-announcements',
          })
        }
        if (path === '/api/v1/announcements/organizations') {
          return jsonResponse(200, {
            data: announcement.organizations,
            page: { limit: 1, next_cursor: null },
            trace_id: 'announcement-organizations',
          })
        }
        if (path === '/api/v1/announcements' && init?.method === 'POST') {
          return jsonResponse(201, {
            data: announcement,
            trace_id: 'announcement-create',
          })
        }
        if (
          path === `/api/v1/announcements/${announcement.id}` &&
          init?.method === 'PATCH'
        ) {
          return jsonResponse(200, {
            data: { ...announcement, published: true, version: 2 },
            trace_id: 'announcement-patch',
          })
        }
        if (
          path === `/api/v1/announcements/${announcement.id}` &&
          init?.method === 'DELETE'
        ) {
          return jsonResponse(204, null)
        }
        return jsonResponse(200, {
          data: [announcement],
          page: { limit: 20, next_cursor: null },
          trace_id: 'announcement-list',
        })
      }) as unknown as typeof fetch,
    })

    const organizations = await client.listAnnouncementOrganizations()
    const listed = await client.listAnnouncements({
      q: '维护',
      published: false,
      limit: 20,
    })
    const created = await client.createAnnouncement(
      {
        title: '维护公告',
        body: '本周六维护。',
        organization_ids: [announcement.organizations[0]!.id],
        expires_at: announcement.expires_at,
      },
      'announcement-create-123456',
    )
    const published = await client.updateAnnouncement(
      announcement.id,
      { published: true },
      1,
    )
    await client.stopAnnouncement(announcement.id, 2)

    expect(organizations.data[0]?.name).toBe('客服部')
    expect(listed.data[0]?.title).toBe('维护公告')
    expect(created.data.version).toBe(1)
    expect(published.data.published).toBe(true)
    expect(requests[0]?.input).toBe('/api/v1/announcements/organizations')
    expect(requests[1]?.input).toBe(
      '/api/v1/announcements?q=%E7%BB%B4%E6%8A%A4&published=false&limit=20',
    )
    expect(requests[2]?.input).toBe('/api/v1/auth/csrf')
    expect(requests[3]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-announcements',
      'Idempotency-Key': 'announcement-create-123456',
    })
    expect(requests[4]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-announcements',
      'If-Match': '"1"',
    })
    expect(requests[5]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-announcements',
      'If-Match': '"2"',
    })
  })
})

describe('F20.03-B dictionary transport', () => {
  it('uses fixed dictionary filters, idempotency and exact CAS versions', async () => {
    const dictionary = {
      id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
      category: 'contact_source' as const,
      code: 'offline_event',
      label: '线下活动',
      enabled: true,
      version: 1,
    }
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-dictionaries' },
            trace_id: 'csrf-dictionaries',
          })
        }
        if (path === '/api/v1/dictionaries' && init?.method === 'POST') {
          return jsonResponse(201, {
            data: dictionary,
            trace_id: 'dictionary-create',
          })
        }
        if (
          path === `/api/v1/dictionaries/${dictionary.id}` &&
          init?.method === 'PATCH'
        ) {
          return jsonResponse(200, {
            data: { ...dictionary, label: '线下会议', version: 2 },
            trace_id: 'dictionary-patch',
          })
        }
        if (path === `/api/v1/dictionaries/${dictionary.id}`) {
          return jsonResponse(200, {
            data: dictionary,
            trace_id: 'dictionary-detail',
          })
        }
        return jsonResponse(200, {
          data: [dictionary],
          page: { limit: 20, next_cursor: null },
          trace_id: 'dictionary-list',
        })
      }) as unknown as typeof fetch,
    })

    const listed = await client.listDictionaries({
      q: '线下',
      category: 'contact_source',
      enabled: true,
      limit: 20,
    })
    const created = await client.createDictionaryValue(
      {
        category: 'contact_source',
        code: 'offline_event',
        label: '线下活动',
        enabled: true,
      },
      'dictionary-create-123456',
    )
    const updated = await client.updateDictionaryValue(
      dictionary.id,
      { label: '线下会议' },
      1,
    )
    const detail = await client.getDictionary(dictionary.id)

    expect(listed.data[0]?.code).toBe('offline_event')
    expect(created.data.category).toBe('contact_source')
    expect(updated.data.version).toBe(2)
    expect(detail.data.id).toBe(dictionary.id)
    expect(requests[0]?.input).toBe(
      '/api/v1/dictionaries?q=%E7%BA%BF%E4%B8%8B&category=contact_source&enabled=true&limit=20',
    )
    expect(requests[2]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-dictionaries',
      'Idempotency-Key': 'dictionary-create-123456',
    })
    expect(requests[3]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-dictionaries',
      'If-Match': '"1"',
    })
  })

  it('reads tenant audit logs with the frozen filter and cursor query', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        return jsonResponse(200, {
          data: [{
            id: '40000000-0000-4000-8000-000000000003',
            created_at: '2026-10-20T11:00:00Z',
            actor_type: 'member',
            actor_id: '50000000-0000-4000-8000-000000000001',
            action: 'support_access.approve',
            resource_type: 'support_access_request',
            resource_id: '41000000-0000-4000-8000-000000000003',
            result: 'success',
            trace_id: 'trace-audit',
            redacted_diff: {
              decision: { from: 'pending', to: 'approved' },
            },
          }],
          page: { limit: 20, next_cursor: 'audit-next' },
          trace_id: 'audit-list',
        })
      }) as unknown as typeof fetch,
    })

    const result = await client.listAuditLogs({
      actor: '50000000-0000-4000-8000-000000000001',
      action: 'support_access.approve',
      from: '2026-10-01T00:00:00Z',
      to: '2026-10-31T23:59:59Z',
      result: 'success',
      limit: 20,
      cursor: 'audit-prev',
    })

    expect(result.data[0]?.action).toBe('support_access.approve')
    expect(result.page.next_cursor).toBe('audit-next')
    expect(requests[0]?.input).toBe(
      '/api/v1/audit-logs?actor=50000000-0000-4000-8000-000000000001&action=support_access.approve&from=2026-10-01T00%3A00%3A00Z&to=2026-10-31T23%3A59%3A59Z&result=success&limit=20&cursor=audit-prev',
    )
    expect(requests[0]?.init?.method).toBeUndefined()
  })

  it('reads platform authentication failures with the frozen P query', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        return jsonResponse(200, {
          data: [{
            id: '40000000-0000-4000-8000-000000000004',
            created_at: '2026-10-29T10:00:00Z',
            actor_type: 'system',
            actor_id: null,
            action: 'auth.login_failed',
            target_tenant_id: '10000000-0000-4000-8000-000000000001',
            resource_type: 'auth',
            resource_id: null,
            result: 'failure',
            trace_id: 'trace-platform-auth-failure',
            redacted_metadata: {
              realm: 'tenant',
              stage: 'password',
              reason: 'invalid_password',
            },
          }],
          page: { limit: 20, next_cursor: 'platform-audit-next' },
          trace_id: 'platform-audit-list',
        })
      }) as unknown as typeof fetch,
    })

    const result = await client.listPlatformAuditLogs({
      action: 'auth.login_failed',
      target_tenant_id: '10000000-0000-4000-8000-000000000001',
      from: '2026-10-01T00:00:00Z',
      to: '2026-10-31T23:59:59Z',
      result: 'failure',
      limit: 20,
      cursor: 'platform-audit-prev',
    })

    expect(result.data[0]?.target_tenant_id).toBe(
      '10000000-0000-4000-8000-000000000001',
    )
    expect(result.data[0]?.redacted_metadata).toEqual({
      realm: 'tenant',
      stage: 'password',
      reason: 'invalid_password',
    })
    expect(result.page.next_cursor).toBe('platform-audit-next')
    expect(requests[0]?.input).toBe(
      '/api/v1/platform-audit-logs?action=auth.login_failed&target_tenant_id=10000000-0000-4000-8000-000000000001&from=2026-10-01T00%3A00%3A00Z&to=2026-10-31T23%3A59%3A59Z&result=failure&limit=20&cursor=platform-audit-prev',
    )
    expect(requests[0]?.init?.method).toBeUndefined()
  })

  it('reads and retries notification logs with CAS and idempotency', async () => {
    const notification = {
      id: '70000000-0000-4000-8000-000000000001',
      kind: 'member_invitation' as const,
      channel: 'email' as const,
      destination_masked: 'm***@example.com',
      status: 'failed' as const,
      attempt_count: 2,
      retryable: true,
      next_attempt_at: null,
      provider_id: null,
      last_error_code: 'SMTP_UNAVAILABLE',
      created_at: '2026-10-29T10:00:00Z',
      updated_at: '2026-10-29T10:01:00Z',
      version: 2,
      attempts: [],
    }
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        if (String(input) === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-test' },
            trace_id: 'csrf-notification',
          })
        }
        if (String(input).endsWith('/retry')) {
          return jsonResponse(202, {
            data: { ...notification, status: 'pending', version: 3 },
            trace_id: 'notification-retry',
          })
        }
        return jsonResponse(200, {
          data: [notification],
          page: { limit: 20, next_cursor: 'notification-next' },
          trace_id: 'notification-list',
        })
      }) as unknown as typeof fetch,
    })

    const listed = await client.listNotificationLogs({
      kind: 'member_invitation',
      status: 'failed',
      limit: 20,
    })
    const retried = await client.retryNotification(
      notification.id,
      2,
      'notification-retry-key-0001',
    )

    expect(listed.data[0]?.destination_masked).toBe('m***@example.com')
    expect(listed.page.next_cursor).toBe('notification-next')
    expect(requests[0]?.input).toBe(
      '/api/v1/notification-logs?kind=member_invitation&status=failed&limit=20',
    )
    expect(retried.data.status).toBe('pending')
    expect(requests[2]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-test',
      'If-Match': '"2"',
      'Idempotency-Key': 'notification-retry-key-0001',
    })
  })

  it('lists tenant jobs with the frozen filter and cursor query', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        return jsonResponse(200, {
          data: [{
            id: '60000000-0000-4000-8000-000000000001',
            kind: 'member_invitation',
            status: 'succeeded',
            processed: 1,
            succeeded: 1,
            failed: 0,
            resource: {
              type: 'invitation',
              id: '70000000-0000-4000-8000-000000000001',
              url: '/api/v1/members/invitations/70000000-0000-4000-8000-000000000001',
            },
            result_resource: null,
            error_code: null,
            created_at: '2026-10-21T10:00:00Z',
            status_url: '/api/v1/jobs/60000000-0000-4000-8000-000000000001',
            version: 1,
          }],
          page: { limit: 20, next_cursor: 'job-next' },
          trace_id: 'job-list',
        })
      }) as unknown as typeof fetch,
    })

    const result = await client.listJobs({
      status: 'succeeded',
      kind: 'member_invitation',
      from: '2026-10-01T00:00:00Z',
      to: '2026-10-31T23:59:59Z',
      limit: 20,
      cursor: 'job-prev',
    })

    expect(result.data[0]?.kind).toBe('member_invitation')
    expect(result.page.next_cursor).toBe('job-next')
    expect(requests[0]?.input).toBe(
      '/api/v1/jobs?status=succeeded&kind=member_invitation&from=2026-10-01T00%3A00%3A00Z&to=2026-10-31T23%3A59%3A59Z&limit=20&cursor=job-prev',
    )
    expect(requests[0]?.init?.method).toBeUndefined()
  })

  it('lists and reads P-only platform jobs', async () => {
    const platformJob = {
      id: '60000000-0000-4000-8000-000000000099',
      kind: 'template_validation',
      status: 'failed' as const,
      processed: 1,
      succeeded: 0,
      failed: 1,
      resource: {
        type: 'template_version',
        id: '70000000-0000-4000-8000-000000000099',
        url: null,
      },
      result_resource: null,
      error_code: 'PROVIDER_REJECTED',
      created_at: '2026-10-21T10:00:00Z',
      status_url:
        '/api/v1/platform-jobs/60000000-0000-4000-8000-000000000099',
      version: 2,
    }
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        if (String(input).startsWith('/api/v1/platform-jobs?')) {
          return jsonResponse(200, {
            data: [platformJob],
            page: { limit: 20, next_cursor: 'platform-job-next' },
            trace_id: 'platform-job-list',
          })
        }
        return jsonResponse(200, {
          data: platformJob,
          trace_id: 'platform-job-detail',
        })
      }) as unknown as typeof fetch,
    })

    const listed = await client.listPlatformJobs({
      status: 'failed',
      kind: 'template_validation',
      from: '2026-10-01T00:00:00Z',
      to: '2026-10-31T23:59:59Z',
      limit: 20,
      cursor: 'platform-job-prev',
    })
    const detail = await client.getPlatformJob(platformJob.id)

    expect(listed.data[0]?.resource.url).toBeNull()
    expect(listed.page.next_cursor).toBe('platform-job-next')
    expect(detail.data.kind).toBe('template_validation')
    expect(requests[0]?.input).toBe(
      '/api/v1/platform-jobs?status=failed&kind=template_validation&from=2026-10-01T00%3A00%3A00Z&to=2026-10-31T23%3A59%3A59Z&limit=20&cursor=platform-job-prev',
    )
    expect(requests[1]?.input).toBe(
      `/api/v1/platform-jobs/${platformJob.id}`,
    )
  })

  it('cancels and retries Platform Jobs with P-scope guards', async () => {
    const baseJob = {
      kind: 'domain_verification',
      processed: 1,
      succeeded: 0,
      failed: 1,
      resource: {
        type: 'domain',
        id: '70000000-0000-4000-8000-000000000111',
        url: null,
      },
      result_resource: null,
      error_code: 'DNS_RETRY_EXHAUSTED',
      created_at: '2026-11-02T10:00:00Z',
      status_url: '/api/v1/platform-jobs/60000000-0000-4000-8000-000000000111',
      retry_of_job_id: null,
      cancel_requested_at: null,
    }
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/platform-auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-platform-job' },
            trace_id: 'csrf-platform-job',
          })
        }
        if (path.endsWith('/retry')) {
          return jsonResponse(202, {
            data: {
              ...baseJob,
              id: '60000000-0000-4000-8000-000000000222',
              status: 'pending',
              processed: 0,
              failed: 0,
              error_code: null,
              retry_of_job_id: '60000000-0000-4000-8000-000000000111',
              version: 1,
            },
            trace_id: 'platform-retry',
          })
        }
        return jsonResponse(200, {
          data: {
            ...baseJob,
            id: '60000000-0000-4000-8000-000000000111',
            status: 'cancelled',
            cancel_requested_at: '2026-11-02T10:01:00Z',
            version: 2,
          },
          trace_id: 'platform-cancel',
        })
      }) as unknown as typeof fetch,
    })

    const cancelled = await client.cancelPlatformJob(
      '60000000-0000-4000-8000-000000000111',
      1,
    )
    const retried = await client.retryPlatformJob(
      '60000000-0000-4000-8000-000000000111',
      2,
      'platform-retry-0001',
    )

    expect(cancelled.data.status).toBe('cancelled')
    expect(retried.data.retry_of_job_id).toBe(
      '60000000-0000-4000-8000-000000000111',
    )
    expect(requests[0]?.input).toBe('/api/v1/platform-auth/csrf')
    expect(requests[1]?.input).toBe(
      '/api/v1/platform-jobs/60000000-0000-4000-8000-000000000111/cancel',
    )
    expect(requests[1]?.init?.method).toBe('POST')
    expect(requests[1]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-platform-job',
      'If-Match': '"1"',
    })
    expect(requests[2]?.input).toBe(
      '/api/v1/platform-jobs/60000000-0000-4000-8000-000000000111/retry',
    )
    expect(requests[2]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-platform-job',
      'If-Match': '"2"',
      'Idempotency-Key': 'platform-retry-0001',
    })
  })

  it('cancels a pending Job with CSRF and exact If-Match', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-job-cancel' },
            trace_id: 'csrf-job-cancel',
          })
        }
        return jsonResponse(200, {
          data: {
            id: '60000000-0000-4000-8000-000000000001',
            kind: 'file_scan',
            status: 'cancelled',
            processed: 0,
            succeeded: 0,
            failed: 0,
            resource: {
              type: 'file',
              id: '70000000-0000-4000-8000-000000000001',
              url: '/api/v1/files/70000000-0000-4000-8000-000000000001',
            },
            result_resource: null,
            error_code: null,
            created_at: '2026-10-21T10:00:00Z',
            status_url: '/api/v1/jobs/60000000-0000-4000-8000-000000000001',
            version: 2,
          },
          trace_id: 'job-cancel',
        })
      }) as unknown as typeof fetch,
    })

    const result = await client.cancelJob(
      '60000000-0000-4000-8000-000000000001',
      1,
    )
    expect(result.data.status).toBe('cancelled')
    expect(result.data.version).toBe(2)
    expect(requests[1]?.input).toBe(
      '/api/v1/jobs/60000000-0000-4000-8000-000000000001/cancel',
    )
    expect(requests[1]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-job-cancel',
      'If-Match': '"1"',
    })
  })

  it('accepts a 202 running Job cancellation request', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        if (String(input) === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-job-cancel-request' },
            trace_id: 'csrf-job-cancel-request',
          })
        }
        return jsonResponse(202, {
          data: {
            id: '60000000-0000-4000-8000-000000000008',
            kind: 'contact_import_apply',
            status: 'running',
            processed: 0,
            succeeded: 0,
            failed: 0,
            resource: {
              type: 'contact_import',
              id: '70000000-0000-4000-8000-000000000008',
              url: '/api/v1/contact-imports/70000000-0000-4000-8000-000000000008',
            },
            result_resource: null,
            error_code: null,
            created_at: '2026-10-21T10:00:00Z',
            status_url: '/api/v1/jobs/60000000-0000-4000-8000-000000000008',
            version: 2,
            cancel_requested_at: '2026-10-29T02:30:00Z',
          },
          trace_id: 'job-cancel-request',
        })
      }) as unknown as typeof fetch,
    })

    const result = await client.cancelJob(
      '60000000-0000-4000-8000-000000000008',
      1,
    )

    expect(result.data.status).toBe('running')
    expect(result.data.cancel_requested_at).toBe('2026-10-29T02:30:00Z')
    expect(result.data.version).toBe(2)
    expect(requests[1]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-job-cancel-request',
      'If-Match': '"1"',
    })
  })

  it('retries a failed internal Job with CSRF, exact If-Match and idempotency key', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-job-retry' },
            trace_id: 'csrf-job-retry',
          })
        }
        return jsonResponse(202, {
          data: {
            id: '60000000-0000-4000-8000-000000000003',
            kind: 'file_scan',
            status: 'pending',
            processed: 0,
            succeeded: 0,
            failed: 0,
            resource: {
              type: 'file',
              id: '70000000-0000-4000-8000-000000000003',
              url: '/api/v1/files/70000000-0000-4000-8000-000000000003',
            },
            result_resource: null,
            error_code: null,
            created_at: '2026-10-21T10:00:00Z',
            status_url: '/api/v1/jobs/60000000-0000-4000-8000-000000000003',
            version: 1,
            retry_of_job_id: '60000000-0000-4000-8000-000000000001',
          },
          trace_id: 'job-retry',
        })
      }) as unknown as typeof fetch,
    })

    const result = await client.retryJob(
      '60000000-0000-4000-8000-000000000001',
      3,
      'job-retry-client-key-0001',
    )

    expect(result.data.retry_of_job_id).toBe(
      '60000000-0000-4000-8000-000000000001',
    )
    expect(requests[1]?.input).toBe(
      '/api/v1/jobs/60000000-0000-4000-8000-000000000001/retry',
    )
    expect(requests[1]?.init?.method).toBe('POST')
    expect(requests[1]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-job-retry',
      'If-Match': '"3"',
      'Idempotency-Key': 'job-retry-client-key-0001',
    })
  })

  it('manages F11.01-A templates and campaign validation with exact mutation headers', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-f11' },
            trace_id: 'csrf-f11',
          })
        }
        if (path === '/api/v1/message-templates/sync') {
          return jsonResponse(202, {
            data: {
              id: 'job-sync',
              kind: 'message_template_sync',
              status: 'failed',
              processed: 1,
              succeeded: 0,
              failed: 1,
              resource: {
                type: 'connection',
                id: 'connection-1',
                url: null,
              },
              result_resource: null,
              error_code: 'PROVIDER_CAPABILITY_UNSUPPORTED',
              created_at: '2026-11-03T00:00:00Z',
              status_url: '/api/v1/jobs/job-sync',
              version: 1,
            },
            trace_id: 'sync-f11',
          })
        }
        if (path === '/api/v1/campaigns/campaign-1/validate') {
          return jsonResponse(202, {
            data: {
              id: 'job-validate',
              kind: 'campaign_validate',
              status: 'pending',
              processed: 0,
              succeeded: 0,
              failed: 0,
              resource: { type: 'campaign', id: 'campaign-1', url: null },
              result_resource: null,
              error_code: null,
              created_at: '2026-11-03T00:00:00Z',
              status_url: '/api/v1/jobs/job-validate',
              version: 1,
            },
            trace_id: 'validate-f11',
          })
        }
        if (path === '/api/v1/campaigns/campaign-1/validations/validation-1') {
          return jsonResponse(200, {
            data: {
              id: 'validation-1',
              campaign_id: 'campaign-1',
              campaign_version: 1,
              config_hash: 'hash',
              validation_token: 'signed-token',
              expires_at: '2026-11-03T00:15:00Z',
              eligible_count: 2,
              suppressed_count: 1,
              errors: [],
              campaign: {
                id: 'campaign-1',
                connection_id: 'connection-1',
                message_template_id: 'template-1',
                name: 'Spring campaign',
                locale: 'zh-CN',
                variable_bindings: {
                  first_name: {
                    source: 'recipient.variables.first_name',
                    fallback: 'customer',
                  },
                },
                recipient_filter: { tags: ['vip'], contact_ids: [], import_id: null },
                config_hash: 'hash',
                status: 'draft',
                version: 1,
              },
            },
            trace_id: 'validation-f11',
          })
        }
        return jsonResponse(200, {
          data: [],
          page: { limit: 20, next_cursor: null },
          trace_id: 'list-f11',
        })
      }) as unknown as typeof fetch,
    })

    await client.syncMessageTemplates('connection-1', 'sync-key-0000000001')
    await client.validateCampaign('campaign-1', 1, 'validate-key-00000001')
    const validation = await client.getCampaignValidation(
      'campaign-1',
      'validation-1',
    )

    expect(requests[1]?.input).toBe('/api/v1/message-templates/sync')
    expect(requests[1]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-f11',
      'Idempotency-Key': 'sync-key-0000000001',
    })
    expect(requests[2]?.input).toBe('/api/v1/campaigns/campaign-1/validate')
    expect(requests[2]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-f11',
      'If-Match': '"1"',
      'Idempotency-Key': 'validate-key-00000001',
    })
    expect(validation.data.eligible_count).toBe(2)
    expect(validation.data.campaign.status).toBe('draft')
  })

  it('lists campaign recipient previews with exact cursor query', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        return jsonResponse(200, {
          data: [
            {
              contact_id: 'contact-1',
              display_name: 'Alice',
              phone_masked: '+15****0001',
              eligibility: 'eligible',
              reason_code: null,
              variables: { first_name: 'Alice' },
              missing_variables: [],
              snapshot_hash: 'a'.repeat(64),
            },
          ],
          page: { limit: 20, next_cursor: 'preview-next' },
          trace_id: 'recipient-preview',
        })
      }) as unknown as typeof fetch,
    })

    const result = await client.listCampaignRecipientPreviews('campaign-1', {
      contact_id: 'contact-1',
      limit: 20,
      cursor: 'preview-cursor',
    })

    expect(requests[0]?.input).toBe(
      '/api/v1/campaigns/campaign-1/recipient-previews' +
        '?contact_id=contact-1&limit=20&cursor=preview-cursor',
    )
    expect(result.data[0]?.phone_masked).toBe('+15****0001')
    expect(result.page.next_cursor).toBe('preview-next')
  })

  it('manages local content presets with exact paths and CAS headers', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const preset = {
      id: 'preset-1',
      name: 'Welcome',
      body: 'Hello {{first_name}}',
      locale: 'zh-CN',
      variable_keys: ['first_name'],
      version: 1,
      enabled: true,
      provider_approved: false,
    }
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        if (String(input) === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-presets' },
            trace_id: 'csrf-presets',
          })
        }
        if (init?.method === 'DELETE') {
          return { ok: true, status: 204, json: async () => ({}) } as Response
        }
        if (init?.method === 'POST' || init?.method === 'PATCH') {
          return jsonResponse(200, { data: preset, trace_id: 'preset' })
        }
        return jsonResponse(200, {
          data: [preset],
          page: { limit: 20, next_cursor: 'preset-next' },
          trace_id: 'presets',
        })
      }) as unknown as typeof fetch,
    })

    await client.listContentPresets({
      q: 'Welcome',
      enabled: true,
      limit: 20,
      cursor: 'preset-cursor',
    })
    await client.getContentPreset('preset-1')
    await client.createContentPreset({
      name: 'Welcome',
      body: 'Hello {{first_name}}',
      locale: 'zh-CN',
      variable_keys: ['first_name'],
    })
    await client.updateContentPreset(
      'preset-1',
      { body: 'Hi {{first_name}}', variable_keys: ['first_name'] },
      1,
    )
    await client.archiveContentPreset('preset-1')

    expect(requests[0]?.input).toBe(
      '/api/v1/content-presets?q=Welcome&enabled=true&limit=20&cursor=preset-cursor',
    )
    expect(requests[1]?.input).toBe('/api/v1/content-presets/preset-1')
    const createRequest = requests.find(request => request.init?.method === 'POST')
    const patchRequest = requests.find(request => request.init?.method === 'PATCH')
    const deleteRequest = requests.find(request => request.init?.method === 'DELETE')
    expect(createRequest?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-presets',
    })
    expect(patchRequest?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-presets',
      'If-Match': '"1"',
    })
    expect(deleteRequest?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-presets',
    })
  })
})

describe('F19.01-A branding settings transport', () => {
  it('uses strict per-key, revision, validation and activation contracts', async () => {
    const requests: Array<{ input: RequestInfo | URL; init?: RequestInit }> = []
    const client = new ApiClient({
      baseUrl: 'http://api.test',
      fetchImpl: (async (input, init) => {
        const path = String(input)
        requests.push({ input, init })
        if (path.endsWith('/auth/csrf')) {
          return jsonResponse(200, {
            data: { token: 'csrf-settings' },
            trace_id: 'csrf',
          })
        }
        if (path.endsWith('/settings/branding') && !init?.method) {
          return jsonResponse(200, {
            data: {
              namespace: 'branding',
              active_revision: 1,
              version: 1,
              entries: [{ key: 'system_name', value: 'ACME' }],
            },
            trace_id: 'settings',
          })
        }
        if (path.includes('/settings/branding/footer_text')) {
          return jsonResponse(201, {
            data: {
              candidate_version: 2,
              base_version: 1,
              validation: 'pending',
            },
            trace_id: 'candidate',
          })
        }
        if (path.includes('/settings/branding/validate')) {
          return jsonResponse(202, {
            data: {
              id: '11111111-1111-4111-8111-111111111111',
              kind: 'settings_validate',
              status: 'succeeded',
              processed: 1,
              succeeded: 1,
              failed: 0,
              resource: {
                type: 'setting_revision',
                id: '22222222-2222-4222-8222-222222222222',
                url: null,
              },
              result_resource: null,
              error_code: null,
              created_at: '2026-11-22T12:00:00Z',
              status_url: '/api/v1/jobs/11111111-1111-4111-8111-111111111111',
              version: 1,
            },
            trace_id: 'validate',
          })
        }
        if (path.includes('/settings/branding/revisions/2')) {
          return jsonResponse(200, {
            data: {
              candidate_version: 2,
              base_version: 1,
              validation: 'passed',
              validation_errors: [],
              origin: 'candidate',
              active: false,
              values: { footer_text: '页脚' },
              validation_job_id: '11111111-1111-4111-8111-111111111111',
              created_at: '2026-11-22T12:00:00Z',
              version: 2,
            },
            trace_id: 'revision',
          })
        }
        if (path.includes('/settings/branding/revisions?')) {
          return jsonResponse(200, {
            data: [],
            page: { limit: 20, next_cursor: null },
            trace_id: 'revisions',
          })
        }
        if (path.includes('/settings/branding/activate')) {
          return jsonResponse(200, {
            data: {
              namespace: 'branding',
              active_revision: 2,
              version: 2,
              entries: [],
            },
            trace_id: 'activate',
          })
        }
        if (path.includes('/settings/branding/rollback')) {
          return jsonResponse(201, {
            data: {
              candidate_version: 3,
              base_version: 2,
              validation: 'pending',
            },
            trace_id: 'rollback',
          })
        }
        if (path.includes('/settings/branding/defaults')) {
          return jsonResponse(201, {
            data: {
              candidate_version: 4,
              base_version: 2,
              validation: 'pending',
            },
            trace_id: 'defaults',
          })
        }
        throw new Error(`unexpected request ${path}`)
      }) as typeof fetch,
    })

    const active = await client.getSettings('branding')
    const candidate = await client.createSettingCandidate(
      'branding',
      'footer_text',
      '页脚',
      1,
      'settings-candidate-01',
    )
    const job = await client.validateSettingCandidate(
      'branding',
      2,
      'settings-validate-001',
    )
    const revision = await client.getSettingRevision('branding', 2)
    const listed = await client.listSettingRevisions('branding', { limit: 20 })
    const activated = await client.activateSettingCandidate('branding', 2, 1)
    const rollback = await client.rollbackSettingRevision(
      'branding',
      1,
      2,
      'settings-rollback-001',
    )
    const defaults = await client.restoreBrandingDefaults(
      2,
      'settings-defaults-001',
    )

    expect(active.data.active_revision).toBe(1)
    expect(candidate.data.candidate_version).toBe(2)
    expect(job.data.kind).toBe('settings_validate')
    expect(revision.data.validation).toBe('passed')
    expect(listed.page.next_cursor).toBeNull()
    expect(activated.data.active_revision).toBe(2)
    expect(rollback.data.candidate_version).toBe(3)
    expect(defaults.data.candidate_version).toBe(4)
    const writeHeaders = requests
      .map(item => item.init?.headers)
      .filter((headers): headers is HeadersInit => Boolean(headers))
      .map(headers => new Headers(headers))
    expect(writeHeaders.some(headers => headers.get('If-Match') === '"1"')).toBe(true)
    expect(writeHeaders.some(headers => headers.get('Idempotency-Key') === 'settings-candidate-01')).toBe(true)
    expect(writeHeaders.some(headers => headers.get('X-CSRF-Token') === 'csrf-settings')).toBe(true)
  })
  it('sends a template message with CSRF and idempotency headers', async () => {
    const requests: Array<{ input: unknown; init?: RequestInit }> = []
    const client = new ApiClient({
      fetchImpl: (async (input: unknown, init?: RequestInit) => {
        requests.push({ input, init })
        const path = String(input)
        if (path === '/api/v1/auth/csrf') {
          return jsonResponse(200, {
            data: { token: 'csrf-template' },
            trace_id: 'csrf-template',
          })
        }
        if (path === '/api/v1/conversations/conversation-1/messages') {
          return jsonResponse(202, {
            data: {
              id: 'message-template-1',
              conversation_id: 'conversation-1',
              connection_id: 'connection-1',
              direction: 'outbound',
              kind: 'template',
              body: null,
              caption: null,
              file_id: null,
              external_message_id: null,
              message_template_id: 'template-1',
              template_version: 1,
              locale: 'zh_CN',
              occurred_at: '2026-11-25T12:00:00Z',
              status: 'queued',
              version: 1,
            },
            trace_id: 'template-send',
          })
        }
        throw new Error(`unexpected request ${path}`)
      }) as unknown as typeof fetch,
    })

    const result = await client.sendConversationTemplate(
      'conversation-1',
      {
        kind: 'template',
        client_message_id: 'client-template-1',
        message_template_id: 'template-1',
        locale: 'zh_CN',
        variables: { name: '张三' },
        purpose: 'service',
        business_basis: { type: 'inbound_reply', id: 'basis-1' },
      },
      'template-send-1234567890',
    )

    expect(result.data.kind).toBe('template')
    expect(requests[0]?.input).toBe('/api/v1/auth/csrf')
    expect(requests[1]?.input).toBe('/api/v1/conversations/conversation-1/messages')
    expect(requests[1]?.init?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf-template',
      'Idempotency-Key': 'template-send-1234567890',
      'Content-Type': 'application/json',
    })
    const payload = JSON.parse(String(requests[1]?.init?.body)) as { kind: string; message_template_id: string }
    expect(payload.kind).toBe('template')
    expect(payload.message_template_id).toBe('template-1')
  })

})
