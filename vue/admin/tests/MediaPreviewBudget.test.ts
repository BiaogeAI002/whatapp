import { afterEach, describe, expect, it } from 'vitest'
import {
  releasePreview,
  resetMediaPreviewBudget,
  retainPreview,
  retainedPreviewCount,
  withPreviewSlot,
} from '../src/features/workspace/mediaPreviewBudget'

afterEach(() => resetMediaPreviewBudget())

describe('media preview budget', () => {
  it('runs at most three private loads at once and drains the queue', async () => {
    let active = 0
    let maxActive = 0
    const resolvers: Array<() => void> = []
    const tasks = Array.from({ length: 6 }, (_, index) =>
      withPreviewSlot(async () => {
        active += 1
        maxActive = Math.max(maxActive, active)
        await new Promise<void>(resolve => resolvers.push(resolve))
        active -= 1
        return index
      }),
    )

    expect(resolvers).toHaveLength(3)

    while (resolvers.length > 0) {
      resolvers.shift()!()
      await Promise.resolve()
      await Promise.resolve()
    }
    await Promise.all(tasks)

    expect(maxActive).toBe(3)
  })

  it('keeps at most eight previews and revokes the oldest ones', () => {
    const revoked: string[] = []
    for (let index = 0; index < 10; index += 1) {
      retainPreview(`preview-${index}`, () => revoked.push(`preview-${index}`))
    }

    expect(retainedPreviewCount()).toBe(8)
    expect(revoked).toEqual(['preview-0', 'preview-1'])
  })

  it('releases a preview without revoking it and does not double count', () => {
    const revoked: string[] = []
    retainPreview('preview-a', () => revoked.push('preview-a'))
    retainPreview('preview-a', () => revoked.push('preview-a'))
    expect(retainedPreviewCount()).toBe(1)

    releasePreview('preview-a')
    expect(retainedPreviewCount()).toBe(0)
    expect(revoked).toEqual([])
  })
})
