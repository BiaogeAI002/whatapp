// B2-b: shared budget for inline media previews in the conversation timeline.
// It bounds how many private Blobs are fetched at once, keeps at most eight
// object URLs alive, and only starts a load when the attachment is near the
// viewport. A single oversized image still decodes at its intrinsic size; the
// hard bound for that is the server-side downscale slice (B2-c).

const MAX_CONCURRENT_LOADS = 3
const MAX_RETAINED_PREVIEWS = 8
const NEAR_VIEWPORT_MARGIN = '200px'

let activeLoads = 0
const waiting: Array<() => void> = []

type RetainedPreview = {
  id: string
  revoke: () => void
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

export function retainPreview(id: string, revoke: () => void) {
  retained = retained.filter(entry => entry.id !== id)
  retained.push({ id, revoke })
  while (retained.length > MAX_RETAINED_PREVIEWS) {
    const oldest = retained.shift()
    oldest?.revoke()
  }
}

export function releasePreview(id: string) {
  retained = retained.filter(entry => entry.id !== id)
}

export function retainedPreviewCount(): number {
  return retained.length
}

type NearViewportCallback = () => void

// Calls `onNear` whenever the element enters the viewport plus a margin. The
// element is re-evaluated on later entries, so an evicted preview can reload.
export function observeNearViewport(
  element: unknown,
  onNear: NearViewportCallback,
): () => void {
  if (typeof IntersectionObserver === 'undefined') {
    onNear()
    return () => {}
  }
  const observer = new IntersectionObserver(
    entries => {
      if (entries.some(entry => entry.isIntersecting)) onNear()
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
