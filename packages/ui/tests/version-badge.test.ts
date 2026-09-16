import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { VersionBadge } from '../src/index'

describe('VersionBadge', () => {
  it('renders version with v prefix', () => {
    const wrapper = mount(VersionBadge, { props: { version: '0.1.0' } })
    expect(wrapper.text()).toBe('v0.1.0')
  })
})
