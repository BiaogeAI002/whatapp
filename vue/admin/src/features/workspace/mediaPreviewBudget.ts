// B2-b: shared budget for inline image previews in the conversation timeline.
// Only images take a preview slot: PDFs and documents are explicit single
// previews and never compete for one. At most eight image previews may hold a
// slot at once; a ninth waits in FIFO order for a slot to free (a preview that
// leaves the viewport or unmounts), so visible previews are never evicted and
// the hard cap is never exceeded. A single oversized image still decodes at its
// intrinsic size; the hard bound for that is B2-c.

const MAX_CONCURRENT_LOADS = 3
const MAX_RETAINED_PREVIEWS = 8
const NEAR_VIEWPORT_MARGIN = '200px'

let activeLoads = 0
const waiting: Array<() => void> = []

let usedPreviewSlots = 0
const slotWaiters: Array<() => void> = []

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

export async function acquireImagePreviewSlot(): Promise<void> {
  if (usedPreviewSlots < MAX_RETAINED_PREVIEWS) {
    usedPreviewSlots += 1
    return
  }
  // No slot: wait until one is released. The release hands the slot over
  // directly, so a freshly released slot cannot be stolen before this waiter
  // resumes and the cap stays exact.
  await new Promise<void>(resolve => slotWaiters.push(resolve))
}

export function releaseImagePreviewSlot() {
  if (slotWaiters.length > 0) {
    slotWaiters.shift()!()
    return
  }
  if (usedPreviewSlots > 0) usedPreviewSlots -= 1
}

export function retainedPreviewCount(): number {
  return usedPreviewSlots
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
  activeLoads = 0
  waiting.length = 0
  usedPreviewSlots = 0
  slotWaiters.length = 0
}
