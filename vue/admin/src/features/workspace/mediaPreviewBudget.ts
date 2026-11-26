// B2-b: shared budget for inline image previews in the conversation timeline.
// Only images take a slot: PDFs and documents are single explicit previews and
// must never be evicted by an image. The budget bounds how many private image
// Blobs are fetched at once, keeps at most eight image object URLs alive, and
// never revokes a preview the user can currently see. A single oversized image
// still decodes at its intrinsic size; the hard bound for that is B2-c.

const MAX_CONCURRENT_LOADS = 3
const MAX_RETAINED_PREVIEWS = 8
const NEAR_VIEWPORT_MARGIN = '200px'

let activeLoads = 0
const waiting: Array<() => void> = []

type RetainedPreview = {
  id: string
  revoke: () => void
  isVisible: () => boolean
}

let retained: RetainedPreview[] = []

export async function withPreviewSlot<T>(task: () => Promise<T>): Promise<T> {
  if (activeLoads >= MAX_CONCURRENT_LOADS) {
    await new Promise<void>(resolve => waiting.push(resolve))
  }
  activeLoads += 1
  try {
    return await task()
  } finally {
    activeLoads -= 1
    waiting.shift()?.()
  }
}

export function retainPreview(
  id: string,
  revoke: () => void,
  isVisible: () => boolean = () => false,
) {
  retained = retained.filter(entry => entry.id !== id)
  retained.push({ id, revoke, isVisible })
  while (retained.length > MAX_RETAINED_PREVIEWS) {
    const evictable = retained.findIndex(entry => !entry.isVisible())
    if (evictable === -1) break
    const [oldest] = retained.splice(evictable, 1)
    oldest.revoke()
  }
}

export function releasePreview(id: string) {
  retained = retained.filter(entry => entry.id !== id)
}

export function retainedPreviewCount(): number {
  return retained.length
}

type ViewportHandlers = {
  onNear: () => void
  onLeave: () => void
}

// Tracks both entering and leaving the viewport plus a margin. When the browser
// has no IntersectionObserver the caller falls back to an explicit user action,
// never to automatic loading.
export function observeViewportProximity(
  element: unknown,
  handlers: ViewportHandlers,
): () => void {
  if (typeof IntersectionObserver === 'undefined') return () => {}
  const observer = new IntersectionObserver(
    entries => {
      for (const entry of entries) {
        if (entry.isIntersecting) handlers.onNear()
        else handlers.onLeave()
      }
    },
    { rootMargin: NEAR_VIEWPORT_MARGIN },
  )
  observer.observe(element as Element)
  return () => observer.disconnect()
}

// Test-only: clears module state so suites stay isolated.
export function resetMediaPreviewBudget() {
  retained = []
  activeLoads = 0
  waiting.length = 0
}
