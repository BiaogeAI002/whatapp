import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError } from '@wa/api-client'

const mocks = vi.hoisted(() => ({
  createResourceGrant: vi.fn(),
  revokeResourceGrant: vi.fn(),
}))

vi.mock('../src/features/workspace/authorizationSupportAdapters', async () => {
  const actual = await vi.importActual<
    typeof import('../src/features/workspace/authorizationSupportAdapters')
  >('../src/features/workspace/authorizationSupportAdapters')
  return {
    ...actual,
    authorizationApiAdapter: actual.createAuthorizationApiAdapter({
      createResourceGrant: mocks.createResourceGrant,
      revokeResourceGrant: mocks.revokeResourceGrant,
    }),
  }
})

import ResourceGrantsView from '../src/features/workspace/views/ResourceGrantsView.vue'
import { authorizationApiAdapter } from '../src/features/workspace/authorizationSupportAdapters'

const grant = {
  id: 'grant-1',
  subject_type: 'member' as const,
  subject_id: 'member-42',
  resource_type: 'organization',
  resource_id: 'org-1',
  actions: ['read', 'download'],
  expires_at: null,
  version: 1,
}

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(ResourceGrantsView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}
function formInputs() {
  return Array.from(
    document.body.querySelectorAll('form input'),
  ) as HTMLInputElement[]
}
function setInput(index: number, value: string) {
  const input = formInputs()[index]!
  input.value = value
  input.dispatchEvent(new Event('input'))
}
function bodyButton(text: string) {
  return Array.from(document.body.querySelectorAll('button')).find(
    item => item.textContent?.trim() === text,
  ) as HTMLButtonElement | undefined
}
async function fillDraft() {
  setInput(0, 'member-42')
  setInput(1, 'organization')
  setInput(2, 'org-1')
  setInput(3, 'read, download')
  bodyButton('创建授权')?.click()
  await flushPromises()
}

beforeEach(() => {
  mocks.createResourceGrant.mockReset()
  mocks.revokeResourceGrant.mockReset()
  authorizationApiAdapter.grants.splice(0)
  authorizationApiAdapter.state = 'idle'
  authorizationApiAdapter.error = undefined
  vi.stubGlobal('crypto', {
    randomUUID: () => 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
  })
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message').forEach(node => node.remove())
  vi.unstubAllGlobals()
})

describe('ResourceGrantsView API03 writes', () => {
  it('creates a grant with parsed actions, a null expiry and the idempotency key', async () => {
    mocks.createResourceGrant.mockResolvedValue({
      data: grant,
      trace_id: 'grant-create',
    })
    render()
    await flushPromises()

    await fillDraft()

    expect(mocks.createResourceGrant).toHaveBeenCalledWith(
      {
        subject_type: 'member',
        subject_id: 'member-42',
        resource_type: 'organization',
        resource_id: 'org-1',
        actions: ['read', 'download'],
        expires_at: null,
      },
      'grant-create-aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
    )
    expect(authorizationApiAdapter.grants).toEqual([grant])
    expect(authorizationApiAdapter.state).toBe('ready')
    expect(document.body.textContent).toContain('资源授权已创建')
    expect(document.body.textContent).toContain('member-42')
    expect(document.body.textContent).toContain('read, download')
  })

  it('shows a forbidden failure once and lets the user resubmit the same form', async () => {
    mocks.createResourceGrant
      .mockRejectedValueOnce(
        new ApiError('FORBIDDEN', '当前账号没有资源授权创建权限', 403),
      )
      .mockResolvedValueOnce({ data: grant, trace_id: 'grant-retry' })
    render()
    await flushPromises()

    await fillDraft()

    expect(mocks.createResourceGrant).toHaveBeenCalledTimes(1)
    expect(authorizationApiAdapter.state).toBe('forbidden')
    expect(document.body.textContent).toContain('当前账号没有资源授权创建权限')
    expect(bodyButton('创建授权')?.disabled).toBe(false)

    await flushPromises()
    expect(mocks.createResourceGrant).toHaveBeenCalledTimes(1)

    bodyButton('创建授权')?.click()
    await flushPromises()

    expect(mocks.createResourceGrant).toHaveBeenCalledTimes(2)
    expect(authorizationApiAdapter.state).toBe('ready')
    expect(authorizationApiAdapter.grants).toEqual([grant])
  })

  it.each([
    [409, 'VERSION_CONFLICT', '资源授权版本冲突，请刷新后重试'],
    [428, 'PRECONDITION_REQUIRED', '资源授权需要重新确认前置条件'],
  ])(
    'surfaces a %i conflict without auto-retrying and keeps the submit enabled',
    async (status, code, message) => {
      mocks.createResourceGrant.mockRejectedValueOnce(
        new ApiError(code, message, status),
      )
      render()
      await flushPromises()

      await fillDraft()

      expect(mocks.createResourceGrant).toHaveBeenCalledTimes(1)
      expect(authorizationApiAdapter.state).toBe('conflict')
      expect(document.body.textContent).toContain(message)
      expect(bodyButton('创建授权')?.disabled).toBe(false)

      await flushPromises()
      expect(mocks.createResourceGrant).toHaveBeenCalledTimes(1)
    },
  )

  it('revokes a grant and keeps the row when the server forbids the revoke', async () => {
    authorizationApiAdapter.grants.push({ ...grant })
    mocks.revokeResourceGrant.mockResolvedValueOnce(undefined)
    render()
    await flushPromises()

    bodyButton('撤销')?.click()
    await flushPromises()

    expect(mocks.revokeResourceGrant).toHaveBeenCalledWith('grant-1')
    expect(authorizationApiAdapter.grants).toHaveLength(0)

    authorizationApiAdapter.grants.push({ ...grant })
    mocks.revokeResourceGrant.mockRejectedValueOnce(
      new ApiError('FORBIDDEN', '没有撤销资源授权的权限', 403),
    )
    await flushPromises()

    bodyButton('撤销')?.click()
    await flushPromises()

    expect(mocks.revokeResourceGrant).toHaveBeenCalledTimes(2)
    expect(authorizationApiAdapter.state).toBe('forbidden')
    expect(authorizationApiAdapter.grants).toHaveLength(1)
  })
})
