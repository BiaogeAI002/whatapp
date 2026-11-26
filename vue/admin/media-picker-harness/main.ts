// Real-browser harness for the D11 attachment picker: mounts the real
// ConversationsView and drives open -> load more -> use -> send while every API
// call is recorded by the stub.

import { createApp, h } from 'vue'
import ElementPlus from 'element-plus'
import ConversationsView from '../src/features/workspace/views/ConversationsView.vue'

type Call = { method: string; args: unknown[] }

function sleep(ms: number) {
  return new Promise(resolve => setTimeout(resolve, ms))
}

async function waitFor<T>(read: () => T | null | undefined, timeoutMs = 8000) {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    try {
      const value = read()
      if (value) return value
    } catch {
      // node not ready yet
    }
    await sleep(100)
  }
  throw new Error('waitFor timeout')
}

function calls(): Call[] {
  return (window as unknown as { __apiCalls?: Call[] }).__apiCalls ?? []
}

function byMethod(method: string): Call[] {
  return calls().filter(call => call.method === method)
}

function libraryText() {
  return document.querySelector('[data-test="media-library"]')?.textContent ?? ''
}

function itemCount() {
  return document.querySelectorAll('[data-test="media-library-use"]').length
}

const app = createApp({ render: () => h(ConversationsView) })
app.use(ElementPlus)
app.mount('#app')
;(window as unknown as { __RUN_ID: string }).__RUN_ID =
  new URLSearchParams(location.search).get('run') ?? ''
;(window as unknown as { __ready: boolean }).__ready = true

async function run() {
  const result: Record<string, unknown> = {
    ua: navigator.userAgent,
    steps: [],
  }
  const steps = result.steps as string[]

  await waitFor(() => document.querySelector('[data-test="open-media-dialog"]'))
  await sleep(1000)
  steps.push('conversation-loaded')

  const open = document.querySelector(
    '[data-test="open-media-dialog"]',
  ) as HTMLButtonElement
  open.click()
  await waitFor(() => document.querySelector('[data-test="media-library"]'))
  await sleep(500)
  steps.push('dialog-open-and-library-loaded')

  const firstCalls = byMethod('listMessageAttachments')
  const firstPage = {
    calls: firstCalls.map(call => call.args[0]),
    itemCount: itemCount(),
    hasMore: Boolean(document.querySelector('[data-test="media-library-more"]')),
    text: libraryText(),
  }
  result.firstPage = firstPage

  const more = document.querySelector(
    '[data-test="media-library-more"]',
  ) as HTMLButtonElement | null
  more?.click()
  await sleep(700)
  steps.push('load-more-clicked')
  const secondCalls = byMethod('listMessageAttachments')
  result.afterMore = {
    calls: secondCalls.map(call => call.args[0]),
    itemCount: itemCount(),
    text: libraryText(),
  }

  const use = document.querySelector(
    '[data-test="media-library-use"]',
  ) as HTMLButtonElement
  use.click()
  await sleep(400)
  steps.push('use-clicked')
  const send = document.querySelector(
    '[data-test="send-media"]',
  ) as HTMLButtonElement | null
  result.staged = {
    text: document.querySelector('[data-test="media-files"]')?.textContent ?? '',
    sendExists: Boolean(send),
    sendDisabled: send?.disabled ?? null,
    uploadIntentCallsBeforeSend: byMethod('createFileUploadIntent').length,
  }

  send?.click()
  await sleep(900)
  steps.push('send-clicked')
  const sendCalls = byMethod('sendConversationMedia')
  result.send = {
    calls: sendCalls.map(call => ({
      conversationId: call.args[0],
      body: call.args[1],
      idempotencyKey: call.args[2],
    })),
    uploadIntentCalls: byMethod('createFileUploadIntent').length,
    uploadCalls: byMethod('uploadPrivateFile').length,
    completeCalls: byMethod('completePrivateFile').length,
    messageAppeared: (document.body.textContent ?? '').includes('现场照片'),
    stagedAfterSend:
      document.querySelector('[data-test="media-files"]')?.textContent ?? '',
  }

  const firstListCall = (firstPage.calls[0] ?? {}) as {
    limit?: number
    cursor?: string
  }
  const moreCall = (secondCalls[1]?.args[0] ?? null) as {
    limit?: number
    cursor?: string
  } | null
  const sendCall = (result.send as { calls: Array<{ body: Record<string, unknown> }> })
    .calls[0]

  result.assertions = {
    libraryFetchedOnOpen: firstCalls.length === 1,
    firstLimitIs20: firstListCall.limit === 20,
    firstPageHasNoCursor: firstListCall.cursor === undefined,
    firstPageRendered:
      firstPage.itemCount === 2
      && String(firstPage.text).includes('invoice.pdf')
      && String(firstPage.text).includes('photo.png'),
    moreButtonShown: firstPage.hasMore === true,
    moreSendsExactOpaqueCursor:
      moreCall?.cursor === 'eyJ2IjoxLCJhbmNob3IiOiJhYmMifQ_-'
      && moreCall?.limit === 20,
    secondPageAppended:
      (result.afterMore as { itemCount: number }).itemCount === 3
      && String((result.afterMore as { text: string }).text).includes(
        'contract.pdf',
      ),
    useStagesWithoutUpload:
      String((result.staged as { text: string }).text).includes('invoice.pdf')
      && (result.staged as { uploadIntentCallsBeforeSend: number })
        .uploadIntentCallsBeforeSend === 0,
    sendButtonEnabled: (result.staged as { sendDisabled: boolean | null })
      .sendDisabled === false,
    sentOnce: sendCalls.length === 1,
    sendsOriginalFileId: sendCall?.body?.file_id === 'lib-file-1',
    sendsAsServiceMedia: sendCall?.body?.kind === 'media'
      && sendCall?.body?.purpose === 'service',
    noReupload:
      (result.send as { uploadIntentCalls: number }).uploadIntentCalls === 0
      && (result.send as { uploadCalls: number }).uploadCalls === 0
      && (result.send as { completeCalls: number }).completeCalls === 0,
    messageAppended: (result.send as { messageAppeared: boolean }).messageAppeared,
  }
  return result
}

;(window as unknown as { __run: typeof run }).__run = run
