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
})
