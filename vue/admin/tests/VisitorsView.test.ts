import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import VisitorsView from '../src/features/workspace/views/VisitorsView.vue'
import { visitorDemo } from '../src/features/workspace/visitorDemo'

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(VisitorsView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}
function visitorRow(label: string) {
  return Array.from(document.body.querySelectorAll('.el-table__body tr')).find(
    row => row.textContent?.includes(label),
  ) as HTMLTableRowElement | undefined
}
function rowButton(label: string, text: string) {
  const row = visitorRow(label)
  return Array.from(row?.querySelectorAll('button') ?? []).find(
    button => button.textContent?.trim() === text,
  ) as HTMLButtonElement | undefined
}
function bodyButton(text: string) {
  return Array.from(document.body.querySelectorAll('button')).find(
    item => item.textContent?.trim() === text,
  ) as HTMLButtonElement | undefined
}
function switchRoot() {
  return document.body.querySelector('.el-switch') as HTMLElement
}

beforeEach(() => {
  visitorDemo.reset()
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})

describe('VisitorsView invitation and termination state machine', () => {
  it('invites an online visitor once and blocks a duplicate pending invitation', async () => {
    render()
    await flushPromises()

    expect(rowButton('访客 8F2A', '邀请客服')?.disabled).toBe(false)
    rowButton('访客 8F2A', '邀请客服')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('邀请只显示在本站会话中')
    bodyButton('创建邀请')?.click()
    await flushPromises()

    expect(visitorDemo.invitations).toHaveLength(1)
    expect(visitorDemo.invitations[0]).toMatchObject({
      visitorId: 'visitor-101',
      status: 'pending',
    })
    expect(document.body.textContent).toContain('等待访客决定')

    rowButton('访客 8F2A', '邀请客服')?.click()
    await flushPromises()
    bodyButton('创建邀请')?.click()
    await flushPromises()

    expect(visitorDemo.invitations).toHaveLength(1)
    expect(document.body.textContent).toContain('该访客已有待处理邀请')
  })

  it('keeps offline and terminated visitors out of the invitation flow', async () => {
    const wrapper = render()
    await flushPromises()

    expect(rowButton('访客 3C91', '邀请客服')?.disabled).toBe(true)
    expect(rowButton('访客 8F2A', '邀请客服')?.disabled).toBe(false)

    rowButton('访客 8F2A', '终止')?.click()
    await flushPromises()
    bodyButton('终止本站会话')?.click()
    await flushPromises()

    expect(
      visitorDemo.visitors.find(item => item.id === 'visitor-101')?.status,
    ).toBe('terminated')
    expect(rowButton('访客 8F2A', '邀请客服')?.disabled).toBe(true)
    expect(rowButton('访客 8F2A', '终止')?.disabled).toBe(true)

    rowButton('访客 8F2A', '邀请客服')?.click()
    await flushPromises()
    // 提示在弹窗里：取「本页容器 + 当前弹窗」文本
    const inviteText = wrapper.text() + (document.body.querySelector('.el-dialog')?.textContent ?? '')
    expect(inviteText).not.toContain('邀请只显示在本站会话中')
  })

  it('terminates with a version-protected reason and cancels a pending invitation', async () => {
    render()
    await flushPromises()

    rowButton('访客 8F2A', '邀请客服')?.click()
    await flushPromises()
    bodyButton('创建邀请')?.click()
    await flushPromises()
    expect(visitorDemo.invitations[0]?.status).toBe('pending')

    rowButton('访客 8F2A', '终止')?.click()
    await flushPromises()
    const reason = document.body.querySelector(
      '.visitor-reason textarea',
    ) as HTMLTextAreaElement
    expect(reason.value).toBe('用户请求关闭本站会话')
    reason.value = '演示终止'
    reason.dispatchEvent(new Event('input'))
    bodyButton('终止本站会话')?.click()
    await flushPromises()

    const visitor = visitorDemo.visitors.find(item => item.id === 'visitor-101')!
    expect(visitor.status).toBe('terminated')
    expect(visitor.terminationReason).toBe('演示终止')
    expect(visitor.tabs.every(tab => tab.revoked)).toBe(true)
    expect(visitorDemo.presenceOf('visitor-101')).toBe('offline')
    expect(visitorDemo.invitations[0]?.status).toBe('cancelled')
    expect(document.body.textContent).toContain('会话终止，已取消')
  })

  it('moves monitoring between connected and paused without touching visitor presence', async () => {
    render()
    await flushPromises()

    expect(visitorDemo.monitoring).toMatchObject({
      enabled: true,
      transport: 'connected',
    })
    expect(bodyButton('刷新快照')?.disabled).toBe(false)

    switchRoot().click()
    await flushPromises()

    expect(visitorDemo.monitoring).toMatchObject({
      enabled: false,
      transport: 'paused',
    })
    expect(bodyButton('刷新快照')?.disabled).toBe(true)
    expect(document.body.textContent).toContain('已暂停')
    expect(visitorDemo.presenceOf('visitor-101')).toBe('online')

    switchRoot().click()
    await flushPromises()

    expect(visitorDemo.monitoring).toMatchObject({
      enabled: true,
      transport: 'connected',
    })
    expect(document.body.textContent).toContain('已连接')

    bodyButton('刷新快照')?.click()
    await flushPromises()
    expect(visitorDemo.monitoring.refreshedAt).toBe('本地刷新时间')
  })
})
