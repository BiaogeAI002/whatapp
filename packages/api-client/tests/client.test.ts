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
})
