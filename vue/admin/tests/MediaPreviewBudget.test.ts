import { afterEach, describe, expect, it } from 'vitest'
import {
  acquireImagePreviewSlot,
  releaseImagePreviewSlot,
  resetMediaPreviewBudget,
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

  it('hands out exactly eight image slots and queues the ninth', async () => {
    for (let index = 0; index < 8; index += 1) {
      await acquireImagePreviewSlot()
    }
    expect(retainedPreviewCount()).toBe(8)

    let ninth = false
    const queued = acquireImagePreviewSlot().then(() => {
      ninth = true
    })
    await Promise.resolve()
    expect(ninth).toBe(false)
    expect(retainedPreviewCount()).toBe(8)

    releaseImagePreviewSlot()
    await queued
    expect(ninth).toBe(true)
    expect(retainedPreviewCount()).toBe(8)
  })

  it('serves queued waiters in FIFO order without exceeding the cap', async () => {
    for (let index = 0; index < 8; index += 1) {
      await acquireImagePreviewSlot()
    }
    const order: number[] = []
    const first = acquireImagePreviewSlot().then(() => order.push(1))
    const second = acquireImagePreviewSlot().then(() => order.push(2))

    releaseImagePreviewSlot()
    await first
    expect(order).toEqual([1])
    expect(retainedPreviewCount()).toBe(8)

    releaseImagePreviewSlot()
    await second
    expect(order).toEqual([1, 2])
    expect(retainedPreviewCount()).toBe(8)
  })

  it('releases a slot when there is no waiter', async () => {
    await acquireImagePreviewSlot()
    expect(retainedPreviewCount()).toBe(1)
    releaseImagePreviewSlot()
    expect(retainedPreviewCount()).toBe(0)
  })
})
