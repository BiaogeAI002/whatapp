import { ApiError, api } from './client'
import type { components } from './generated/schema'

/**
 * API07 翻译适配层（锁 4fc19a9，唯一权威）。
 *
 * - POST /api/v1/messages/{message_id}/translations
 *   body 只有 source_channel:"whatsapp" + target_locale；202 返回 TranslationView，
 *   响应里的 job_id 就是后续路径 id（响应没有单独的 id 字段）。
 * - GET  /api/v1/translations/{job_id}：11 字段、无 source_text；
 *   status ∈ pending|running|succeeded|failed；translated_text 只在 succeeded 出现。
 * - POST /api/v1/translations/{job_id}/confirm：只接受 succeeded，幂等；
 *   确认后仍是 succeeded，用 confirmed_at 判断是否已确认；确认不触发发送。
 */

export type TranslationView = components['schemas']['TranslationView']
export type CreateTranslationRequest = components['schemas']['CreateTranslationRequest']

export interface Envelope<T> {
  data: T
  trace_id?: string
}

/** 与 ApiClient.request 同形；测试注入假实现，生产用真实 api。 */
export type TranslationsRequest = <T>(
  path: string,
  init?: RequestInit,
  mutation?: { csrf?: boolean; csrfScope?: 'tenant' | 'platform' | 'support' },
) => Promise<T>

export const TRANSLATION_POLL_INTERVAL_MS = 500
export const TRANSLATION_POLL_DEADLINE_MS = 15_000
/** 供应商未启用的稳定错误码（409）；其他 409 码不得当成未启用。 */
export const TRANSLATION_PROVIDER_UNAVAILABLE = 'TRANSLATION_PROVIDER_UNAVAILABLE'

export interface TranslationPollOptions {
  intervalMs?: number
  deadlineMs?: number
  /** 返回 false 时停止轮询并丢弃结果（切换消息后旧响应不得落库）。 */
  isCurrent?: () => boolean
  now?: () => number
  sleep?: (ms: number) => Promise<void>
}

export interface TranslationsAdapter {
  create(messageId: string, body: CreateTranslationRequest): Promise<TranslationView>
  get(jobId: string): Promise<TranslationView>
  confirm(jobId: string): Promise<TranslationView>
  /** 轮询 pending|running 到终态；超时抛 TRANSLATION_POLL_TIMEOUT。 */
  poll(jobId: string, options?: TranslationPollOptions): Promise<TranslationView>
}

export function createTranslationsAdapter(request: TranslationsRequest): TranslationsAdapter {
  const unwrap = <T>(envelope: Envelope<T>): T => envelope.data

  const get = async (jobId: string) =>
    unwrap(
      await request<Envelope<TranslationView>>(
        `/api/v1/translations/${encodeURIComponent(jobId)}`,
      ),
    )

  return {
    async create(messageId, body) {
      return unwrap(
        await request<Envelope<TranslationView>>(
          `/api/v1/messages/${encodeURIComponent(messageId)}/translations`,
          {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              source_channel: 'whatsapp',
              target_locale: body.target_locale,
            }),
          },
          { csrf: true },
        ),
      )
    },

    get,

    async confirm(jobId) {
      return unwrap(
        await request<Envelope<TranslationView>>(
          `/api/v1/translations/${encodeURIComponent(jobId)}/confirm`,
          { method: 'POST' },
          { csrf: true },
        ),
      )
    },

    async poll(jobId, options = {}) {
      const intervalMs = options.intervalMs ?? TRANSLATION_POLL_INTERVAL_MS
      const deadlineMs = options.deadlineMs ?? TRANSLATION_POLL_DEADLINE_MS
      const now = options.now ?? (() => Date.now())
      const sleep = options.sleep ?? (ms => new Promise<void>(resolve => setTimeout(resolve, ms)))
      const isCurrent = options.isCurrent ?? (() => true)
      const deadline = now() + deadlineMs

      let current = await get(jobId)
      while (current.status === 'pending' || current.status === 'running') {
        if (!isCurrent()) return current
        if (now() >= deadline) {
          // 本地轮询超时不是服务端错误，不带 5xx 状态，避免被显示成 HTTP 504。
          throw new ApiError('TRANSLATION_POLL_TIMEOUT', '本地轮询超时', 0)
        }
        if (intervalMs > 0) await sleep(intervalMs)
        // 等待期间切了消息就不再发请求，也不覆盖界面。
        if (!isCurrent()) return current
        current = await get(jobId)
      }
      return current
    },
  }
}

/** 生产实例：复用 api 的请求管线（baseUrl / CSRF / trace 透传）。 */
export const translationsAdapter: TranslationsAdapter = createTranslationsAdapter(
  (path, init, mutation) => api.request(path, init, mutation),
)
