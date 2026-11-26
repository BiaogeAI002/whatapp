// Real-backend variant of the picker harness: talks to the FastAPI service
// through the Vite proxy (same-origin, real session cookie, real MySQL rows).
// Start the service yourself; this page only logs in and drives the UI.

import { createApp, h } from 'vue'
import ElementPlus from 'element-plus'
import { api } from '@wa/api-client'
import ConversationsView from '../src/features/workspace/views/ConversationsView.vue'

type Call = { method: string; args: unknown[] }

const params = new URLSearchParams(location.search)
const tenantCode = params.get('tenant') ?? ''
const username = params.get('user') ?? 'picker'
const password = params.get('pass') ?? ''

const calls: Call[] = []
const uploadIntents: unknown[] = []
let firstPageResponse: unknown = null
let firstPageItems: Array<{ id: string; filename: string }> = []
let sentEnvelope: unknown = null
let sendError: string | null = null

function sleep(ms: number) {
  return new Promise(resolve => setTimeout(resolve, ms))
}

async function waitFor<T>(read: () => T | null | undefined, timeoutMs = 15000) {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    try {
      const value = read()
      if (value) return value
    } catch {
      // not ready yet
    }
    await sleep(100)
  }
  throw new Error('waitFor timeout')
}

// Wrap the real client so the page can report what actually went over HTTP.
const realList = api.listMessageAttachments.bind(api)
api.listMessageAttachments = (async (input: { limit?: number; cursor?: string }) => {
  const response = await realList(input)
  calls.push({ method: 'listMessageAttachments', args: [input] })
  if (firstPageResponse === null) {
    firstPageResponse = response
    firstPageItems = response.data.map(item => ({
      id: item.id,
      filename: item.filename ?? '',
    }))
  }
  return response
}) as typeof api.listMessageAttachments

const realUploadIntent = api.createFileUploadIntent.bind(api)
api.createFileUploadIntent = (async (input: unknown) => {
  uploadIntents.push(input)
  return realUploadIntent(input as never)
}) as typeof api.createFileUploadIntent

const realSendMedia = api.sendConversationMedia.bind(api)
api.sendConversationMedia = (async (...args: never[]) => {
  const response = await realSendMedia(...args)
  sentEnvelope = response
  return response
}) as typeof api.sendConversationMedia

function libraryText() {
  return document.querySelector('[data-test="media-library"]')?.textContent ?? ''
}

function itemCount() {
  return document.querySelectorAll('[data-test="media-library-use"]').length
}

async function run() {
  await api.loginTenant({
    tenant_code: tenantCode,
    username,
    password,
  } as never)
  const me = await api.getMe()
  const session = (me as { data?: { member?: { id?: string } } }).data
  const sessionMemberId = session?.member?.id ?? null

  const app = createApp({ render: () => h(ConversationsView) })
  app.use(ElementPlus)
  app.mount('#app')
  await waitFor(() => document.querySelector('[data-test="open-media-dialog"]'))
  await sleep(1200)

  ;(document.querySelector('[data-test="open-media-dialog"]') as HTMLElement).click()
  await waitFor(() => document.querySelector('[data-test="media-library"]'))
  await sleep(600)

  const page1 = {
    itemCount: itemCount(),
    hasMore: Boolean(document.querySelector('[data-test="media-library-more"]')),
    text: libraryText(),
  }
  const firstCall = calls[0]?.args[0] as { limit?: number; cursor?: string } | undefined
  const page1Cursor = (firstPageResponse as { page?: { next_cursor?: string } } | null)
    ?.page?.next_cursor ?? null

  ;(document.querySelector('[data-test="media-library-more"]') as HTMLElement)?.click()
  await sleep(900)
  const page2 = {
    itemCount: itemCount(),
    hasMore: Boolean(document.querySelector('[data-test="media-library-more"]')),
    text: libraryText(),
  }
  const secondCall = calls[1]?.args[0] as { limit?: number; cursor?: string } | undefined

  const firstItem = firstPageItems[0]
  ;(document.querySelector('[data-test="media-library-use"]') as HTMLElement).click()
  await sleep(400)
  const send = document.querySelector(
    '[data-test="send-media"]',
  ) as HTMLButtonElement | null
  const staged = {
    text: document.querySelector('[data-test="media-files"]')?.textContent ?? '',
    sendDisabled: send?.disabled ?? null,
    uploadIntentsAfterUse: uploadIntents.length,
  }
  send?.click()
  await sleep(2000)
  const body = document.body.textContent ?? ''
  const sent = (sentEnvelope as { data?: { id?: string; kind?: string; file_id?: string; status?: string } } | null)
    ?.data

  const assertions = {
    loginAccepted: sessionMemberId !== null,
    firstPageHasTwenty: page1.itemCount === 20,
    firstCallLimitTwentyNoCursor: firstCall?.limit === 20 && firstCall?.cursor === undefined,
    firstPageHasMore: page1.hasMore === true,
    realCursorIsStrictBase64Url:
      typeof page1Cursor === 'string' && /^[A-Za-z0-9_-]+$/.test(page1Cursor),
    secondCallReusesServerCursor: secondCall?.cursor === page1Cursor,
    secondPageAppended: page2.itemCount === 23,
    noMoreAfterSecondPage: page2.hasMore === false,
    stagedWithoutUpload:
      firstItem !== undefined
      && staged.text.includes(firstItem.filename)
      && staged.uploadIntentsAfterUse === 0,
    sendButtonEnabled: staged.sendDisabled === false,
    sendAcceptedAsQueuedMedia:
      sent?.kind === 'media' && sent?.status === 'queued' && sendError === null,
    sendUsesLibraryFileId: firstItem !== undefined && sent?.file_id === firstItem.id,
    noReupload: uploadIntents.length === 0,
    messageVisibleAfterReload: body.includes('媒体消息'),
  }
  return {
    ua: navigator.userAgent,
    sessionMemberId,
    page1Cursor,
    page1: { itemCount: page1.itemCount, hasMore: page1.hasMore },
    page2: { itemCount: page2.itemCount, hasMore: page2.hasMore },
    firstCall,
    secondCall,
    staged,
    sent,
    assertions,
  }
}

;(window as unknown as { __run: typeof run }).__run = run
;(window as unknown as { __RUN_ID: string }).__RUN_ID = 'picker-real'
;(window as unknown as { __ready: boolean }).__ready = true
