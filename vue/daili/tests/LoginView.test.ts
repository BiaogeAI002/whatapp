import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import LoginView from '../src/features/auth/views/LoginView.vue'

describe('LoginView shell', () => {
  it('renders placeholder login card', () => {
    const wrapper = mount(LoginView)
    expect(wrapper.text()).toContain('登录（骨架占位）')
  })
})
