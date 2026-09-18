import type { components } from './generated/schema'

export type VersionInfo = components['schemas']['VersionInfo']

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === 'object' && v !== null

export class ApiError extends Error {
  constructor(
    public readonly code: string,
    message: string,
    public readonly status: number,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

export interface ClientOptions {
  baseUrl?: string
  fetchImpl?: typeof fetch
}

export class ApiClient {
  constructor(private readonly options: ClientOptions = {}) {}

  private async request<T>(path: string): Promise<T> {
    const fetchFn = this.options.fetchImpl ?? fetch
    // 每次请求生成关联 ID 并透传：后端 X-Request-ID 中间件回显到响应头/日志/错误封套，
    // 前端上报时可用它把用户侧错误与后端日志对上（随机兜底用于无 crypto 的运行时）
    const requestId =
      typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? crypto.randomUUID()
        : Math.random().toString(16).slice(2, 10)
    const res = await fetchFn(`${this.options.baseUrl ?? ''}${path}`, {
      headers: { Accept: 'application/json', 'X-Request-ID': requestId },
    })
    let body: unknown
    try {
      body = await res.json()
    } catch {
      body = null
    }
    if (!res.ok) {
      // 后端错误统一包在 {error:{code,message,details}, trace_id}；非该形状按 internal 兜底
      const errBody = isRecord(body) && isRecord(body.error) ? body.error : null
      const code = errBody && typeof errBody.code === 'string' ? errBody.code : 'internal'
      const message =
        errBody && typeof errBody.message === 'string' ? errBody.message : `HTTP ${res.status}`
      throw new ApiError(code, message, res.status)
    }
    return body as T
  }

  getVersion(): Promise<VersionInfo> {
    return this.request<VersionInfo>('/version')
  }
}

export const api = new ApiClient({
  baseUrl: import.meta.env.VITE_SERVICE_BASE_URL || undefined,
})
