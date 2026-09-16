import { describe, expect, it } from 'vitest'
import { SKELETON_TAG } from '../src/index'

describe('SKELETON_TAG', () => {
  it('equals skeleton', () => {
    expect(SKELETON_TAG).toBe('skeleton')
  })
})
