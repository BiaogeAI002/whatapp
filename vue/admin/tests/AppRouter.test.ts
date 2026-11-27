import { beforeEach, describe, expect, it, vi } from 'vitest'
import { pages } from '../src/features/workspace/catalog'
import { authStore } from '../src/features/auth/authStore'
import router, { workspaceViews } from '../src/app/router'

vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return { authStore: reactive({ status: 'unknown', session: undefined, initialize: vi.fn() }) }
})

beforeEach(async () => {
  vi.mocked(authStore.initialize).mockReset()
  Object.assign(authStore, { status: 'unknown', session: undefined })
  // Always start from a public route so each case performs a real navigation
  // (vue-router aborts a duplicated push, which would silently skip the guard).
  await router.replace('/login')
})

describe('app router table', () => {
  it('registers every catalog page with its own path, name and permission meta', () => {
    const records = router.getRoutes()
    for (const page of pages) {
      const record = records.find(item => item.name === page.id)
      expect(record, `missing route for ${page.id}`).toBeTruthy()
      expect(record!.path).toBe(page.path)
      expect(record!.meta.feature).toBe(page.feature)
      expect(record!.meta.title).toBe(page.title)
      expect(record!.meta.requiresAuth).toBe(['security', 'sessions'].includes(page.id))
    }
  })

  it('keeps the auth routes, the dashboard child and the catch-all fallback', () => {
    const records = router.getRoutes()
    const names = records.map(item => item.name)

    for (const name of ['login', 'register', 'forgot-password', 'reset-password', 'dashboard']) {
      expect(names, `missing ${name}`).toContain(name)
    }
    expect(records.find(item => item.name === 'login')?.path).toBe('/login')
    expect(records.find(item => item.name === 'dashboard')?.path).toBe('/')

    const catchAll = records.find(item => item.path === '/:pathMatch(.*)*')
    expect(catchAll, 'missing catch-all route').toBeTruthy()
    expect(catchAll!.components?.default).toBeTruthy()

    expect(records.filter(item => item.path === '/login')).toHaveLength(1)
    expect(records.filter(item => item.path === '/security')).toHaveLength(1)
  })

  it('maps every auth route to its own view component identity', async () => {
    const expected: Record<string, string> = {
      login: 'LoginView',
      register: 'RegisterView',
      'forgot-password': 'ForgotPasswordView',
      'reset-password': 'ResetPasswordView',
    }
    const records = router.getRoutes()

    for (const [name, viewName] of Object.entries(expected)) {
      const record = records.find(item => item.name === name)
      expect(record, `missing ${name}`).toBeTruthy()

      // A route that was already navigated to holds the resolved component,
      // while untouched lazy routes still hold their loader function.
      const raw = record!.components?.default as unknown
      const load = raw as () => Promise<{ default?: unknown }>
      const component = typeof raw === 'function' ? (await load()).default : raw
      const view = component as { __name?: string; __file?: string } | undefined
      expect(view, `${name} has no component`).toBeTruthy()
      expect(view!.__name, `${name} must render ${viewName}, not a shared stand-in`).toBe(viewName)
      expect(view!.__file ?? '', `${name} must load ${viewName}.vue`).toContain(`${viewName}.vue`)
    }
  })
})

describe('app router guard', () => {
  it('redirects an unauthenticated session to login and keeps the target path', async () => {
    Object.assign(authStore, { status: 'unauthenticated', session: undefined })

    await router.push('/security')

    expect(router.currentRoute.value.path).toBe('/login')
    expect(router.currentRoute.value.query.redirect).toBe('/security')
    expect(authStore.initialize).not.toHaveBeenCalled()
  })

  it('lets public routes through without touching the session', async () => {
    Object.assign(authStore, { status: 'unauthenticated', session: undefined })

    await router.push('/register')

    expect(router.currentRoute.value.path).toBe('/register')
    expect(authStore.initialize).not.toHaveBeenCalled()
    expect(router.currentRoute.value.query.redirect).toBeUndefined()
  })

  it('initializes an unknown session once and then follows the resolved status', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, { status: 'authenticated', session: { permissions: [] } })
    })

    await router.push('/sessions')

    expect(authStore.initialize).toHaveBeenCalledTimes(1)
    expect(router.currentRoute.value.path).toBe('/sessions')
  })

  it('redirects when initialization leaves the session unauthenticated', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, { status: 'unauthenticated', session: undefined })
    })

    await router.push('/sessions')

    expect(authStore.initialize).toHaveBeenCalledTimes(1)
    expect(router.currentRoute.value.path).toBe('/login')
    expect(router.currentRoute.value.query.redirect).toBe('/sessions')
  })
})

describe('app router lazy views', () => {
  it('resolves every workspace loader to a component module', async () => {
    const entries = Object.entries(workspaceViews)
    expect(entries.length).toBeGreaterThan(0)

    for (const [kind, load] of entries) {
      const module = await load()
      expect(module.default, `loader for ${kind} returned no component`).toBeTruthy()
    }
  })

  it('resolves the auth, layout and dashboard route loaders too', async () => {
    const loaders = router.getRoutes()
      .map(record => record.components?.default)
      .filter((component): component is () => Promise<{ default: unknown }> => typeof component === 'function')
    expect(loaders.length).toBeGreaterThan(0)

    for (const load of loaders) {
      const module = await load()
      expect(module.default, 'route loader returned no component').toBeTruthy()
    }
  })

  it('renders the not-found view for an unknown path instead of a page', async () => {
    Object.assign(authStore, { status: 'authenticated', session: { permissions: [] } })

    await router.push('/definitely-not-a-page')

    expect(router.currentRoute.value.matched).toHaveLength(1)
    expect(router.currentRoute.value.matched[0].path).toBe('/:pathMatch(.*)*')
    expect(router.currentRoute.value.name).toBeUndefined()
  })
})
