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
    const res = await fetchFn(`${this.options.baseUrl ?? ''}${path}`, {
      headers: { Accept: 'application/json' },
    })
    let body: unknown
    try {
      body = await res.json()
    } catch {
      body = null
    }
    if (!res.ok) {
      const code = isRecord(body) && typeof body.code === 'string' ? body.code : 'internal'
      const message =
        isRecord(body) && typeof body.message === 'string' ? body.message : `HTTP ${res.status}`
      throw new ApiError(code, message, res.status)
    }
    return body as T
  }

  getVersion(): Promise<VersionInfo> {
    return this.request<VersionInfo>('/version')
  }
}

export const api = new ApiClient()
