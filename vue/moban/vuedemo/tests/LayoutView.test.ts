import { afterEach, expect, it } from 'vitest'
import { enableAutoUnmount, mount } from '@vue/test-utils'
import { SKELETON_TAG } from '@wa/features'
import LayoutView from '../src/app/layout/LayoutView.vue'

enableAutoUnmount(afterEach)

it('renders the workspace heading and shared package marker', () => {
  const wrapper = mount(LayoutView)
  expect(wrapper.get('h1').text()).toBe('工作台（骨架占位）')
  expect(wrapper.get('p').text()).toBe(`共享包标记：${SKELETON_TAG}`)
})
