import { reactive } from 'vue'

/**
 * Shared reactive route for the `vi.mock('vue-router')` factories.
 *
 * A plain-object mock never notifies Vue, so component code such as
 * `watch(() => route.path, ...)` (ResourceView, AnalyticsView) could never
 * fire in tests. One reactive instance keeps those route-driven resets
 * reachable; tests set `route.path` in beforeEach before mounting.
 */
export const route = reactive<{ path: string; query: Record<string, unknown> }>({
  path: '',
  query: {},
})
