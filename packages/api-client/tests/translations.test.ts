import { describe, expect, it } from 'vitest'
import { ApiError } from '../src/client'
import {
  createTranslationsAdapter,
  TRANSLATION_POLL_DEADLINE_MS,
  TRANSLATION_POLL_INTERVAL_MS,
  type TranslationView,
} from '../src/translations'

const MESSAGE_ID = '11111111-1111-4111-8111-111111111111'

function view(overrides: Partial<TranslationView> = {}): TranslationView {
  return {
    job_id: 'job-1',
    message_id: MESSAGE_ID,
    source_channel: 'whatsapp',
    target_locale: 'en',
    translated_text: null,
    provider: 'mock',
    status: 'pending',
    error_code: null,
    confirmed_at: null,
    created_at: '2026-11-30T06:00:00Z',
    version: 1,
    ...overrides,
  }
}

function fakeRequest(responses: Array<TranslationView | Error>) {
  const calls: Array<{ path: string; init?: RequestInit; mutation?: unknown }> = []
  let index = 0
  const request = (async (path: string, init?: RequestInit, mutation?: unknown) => {
    calls.push({ path, init, mutation })
    const next = responses[Math.min(index, responses.length - 1)]
    index += 1
    if (next instanceof Error) throw next
    return { data: next, trace_id: 'trace' }
  }) as never
  return { request, calls }
}

describe('API07 翻译适配层', () => {
  it('posts to the message path with only whatsapp + target_locale and csrf', async () => {
    const { request, calls } = fakeRequest([view()])
    await createTranslationsAdapter(request).create(MESSAGE_ID, {
      source_channel: 'whatsapp',
      target_locale: 'ja',
    })

    expect(calls[0].path).toBe(`/api/v1/messages/${MESSAGE_ID}/translations`)
    expect(calls[0].init?.method).toBe('POST')
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({
      source_channel: 'whatsapp',
      target_locale: 'ja',
    })
    expect(calls[0].mutation).toEqual({ csrf: true })
  })

  it('uses job_id from the 202 response for read and confirm', async () => {
    const { request, calls } = fakeRequest([view(), view({ status: 'succeeded', translated_text: 'Hi' })])
    const adapter = createTranslationsAdapter(request)
    const created = await adapter.create(MESSAGE_ID, { source_channel: 'whatsapp', target_locale: 'en' })
    await adapter.get(created.job_id)
    await adapter.confirm(created.job_id)

    expect(created.job_id).toBe('job-1')
    expect(calls[1].path).toBe('/api/v1/translations/job-1')
    expect(calls[2].path).toBe('/api/v1/translations/job-1/confirm')
    expect(calls[2].init?.method).toBe('POST')
    expect(calls[2].mutation).toEqual({ csrf: true })
  })

  it('polls pending → running → succeeded at the real 500ms interval inside the 15s deadline', async () => {
    const { request, calls } = fakeRequest([
      view({ status: 'running' }),
      view({ status: 'pending' }),
      view({ status: 'succeeded', translated_text: 'Hi' }),
    ])
    const slept: number[] = []
    const result = await createTranslationsAdapter(request).poll('job-1', {
      sleep: async ms => { slept.push(ms) },
      now: () => 0,
    })

    expect(result.status).toBe('succeeded')
    expect(calls).toHaveLength(3)
    expect(slept).toEqual([TRANSLATION_POLL_INTERVAL_MS, TRANSLATION_POLL_INTERVAL_MS])
    expect(TRANSLATION_POLL_INTERVAL_MS).toBe(500)
    expect(TRANSLATION_POLL_DEADLINE_MS).toBe(15_000)
  })

  it('stops polling when the caller is no longer current', async () => {
    let current = true
    const { request, calls } = fakeRequest([view({ status: 'running' }), view({ status: 'succeeded' })])
    const result = await createTranslationsAdapter(request).poll('job-1', {
      isCurrent: () => current,
      sleep: async () => { current = false },
      now: () => 0,
    })

    expect(result.status).toBe('running')
    expect(calls).toHaveLength(1)
  })

  it('times out with TRANSLATION_POLL_TIMEOUT instead of polling forever', async () => {
    let clock = 0
    const { request } = fakeRequest([view({ status: 'pending' })])
    const adapter = createTranslationsAdapter(request)

    await expect(
      adapter.poll('job-1', { now: () => (clock += 5_000), sleep: async () => {} }),
    ).rejects.toMatchObject({ code: 'TRANSLATION_POLL_TIMEOUT', status: 504 })
  })

  it('preserves failed error_code and confirmed_at as the confirmation marker', async () => {
    const { request } = fakeRequest([
      view({ status: 'failed', error_code: 'TRANSLATION_PROVIDER_ERROR' }),
      view({ status: 'succeeded', translated_text: 'Hi', confirmed_at: '2026-11-30T06:05:00Z' }),
    ])
    const adapter = createTranslationsAdapter(request)

    expect((await adapter.get('job-1')).error_code).toBe('TRANSLATION_PROVIDER_ERROR')
    const confirmed = await adapter.confirm('job-1')
    expect(confirmed.status).toBe('succeeded')
    expect(confirmed.confirmed_at).toBe('2026-11-30T06:05:00Z')
  })

  it('does not turn arbitrary 409 into provider-unavailable', async () => {
    const { request } = fakeRequest([new ApiError('TRANSLATION_CONFLICT', '状态冲突', 409)])
    const adapter = createTranslationsAdapter(request)

    await expect(adapter.confirm('job-1')).rejects.toMatchObject({ code: 'TRANSLATION_CONFLICT' })
  })
})
