import { describe, expect, it, vi } from 'vitest'

const chain = { use: vi.fn((..._args: unknown[]) => chain), mount: vi.fn() }
const createApp = vi.fn((..._args: unknown[]) => chain)

vi.mock('vue', async importOriginal => {
  const actual = await importOriginal<typeof import('vue')>()
  return { ...actual, createApp }
})
vi.mock('pinia', () => ({ createPinia: () => ({ __pinia: true }) }))
vi.mock('element-plus', () => ({ default: { __elementPlus: true } }))
vi.mock('element-plus/es/locale/lang/zh-cn', () => ({ default: { name: 'zh-cn' } }))
vi.mock('../src/App.vue', () => ({ default: { name: 'AppStub', render: () => null } }))
vi.mock('../src/app/router', () => ({ default: { __router: true } }))

describe('admin bootstrap', () => {
  it('mounts the admin app on #app with pinia, router and Element Plus in zh-CN', async () => {
    await import('../src/main')

    expect(createApp).toHaveBeenCalledTimes(1)
    expect(createApp.mock.calls[0]![0]).toMatchObject({ name: 'AppStub' })
    // 依次安装 pinia、router、Element Plus：少一个插件页面就起不来
    expect(chain.use).toHaveBeenCalledTimes(3)
    expect(chain.use.mock.calls[0]![0]).toEqual({ __pinia: true })
    expect(chain.use.mock.calls[1]![0]).toEqual({ __router: true })
    expect(chain.use.mock.calls[2]![0]).toEqual({ __elementPlus: true })
    expect(chain.use.mock.calls[2]![1]).toMatchObject({ locale: { name: 'zh-cn' } })
    // 挂载点必须是 index.html 里的 #app
    expect(chain.mount).toHaveBeenCalledWith('#app')
  })
})
