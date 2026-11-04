import { describe, expect, it } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import type { CampaignRecipientPreviewView } from '@wa/api-client'
import RecipientPreviewTable from '../src/features/workspace/views/RecipientPreviewTable.vue'

const rows: CampaignRecipientPreviewView[] = [
  {
    contact_id: 'contact-1',
    display_name: 'Alice',
    phone_masked: '+15****0001',
    eligibility: 'eligible' as const,
    reason_code: null,
    variables: { first_name: 'Alice' },
    missing_variables: [],
    snapshot_hash: 'a'.repeat(64),
  },
  {
    contact_id: 'contact-2',
    display_name: 'Missing name',
    phone_masked: '+15****0002',
    eligibility: 'pending' as const,
    reason_code: 'variable_missing',
    variables: {} as Record<string, string>,
    missing_variables: ['first_name'],
    snapshot_hash: 'b'.repeat(64),
  },
]

describe('RecipientPreviewTable', () => {
  it('renders masked snapshots and emits the server cursor', async () => {
    const wrapper = mount(RecipientPreviewTable, {
      props: {
        campaignId: 'campaign-1',
        source: rows,
        nextCursor: 'preview-next',
        loading: false,
      },
      global: { plugins: [ElementPlus] },
      attachTo: document.body,
    })
    await flushPromises()

    expect(wrapper.text()).toContain('Alice')
    expect(wrapper.text()).toContain('+15****0001')
    expect(wrapper.text()).not.toContain('+15550000001')
    expect(wrapper.text()).toContain('eligible')
    expect(wrapper.text()).toContain('variable_missing')
    expect(wrapper.text()).toContain('first_name')
    expect(wrapper.text()).toContain('a'.repeat(64))
    expect(wrapper.text()).not.toContain('发送')
    expect(wrapper.text()).not.toContain('排期')

    await wrapper.find('[data-test="preview-next"]').trigger('click')
    expect(wrapper.emitted('load-next')).toEqual([[]])
    wrapper.unmount()
  })

  it('shows an explicit empty state', () => {
    const wrapper = mount(RecipientPreviewTable, {
      props: {
        campaignId: 'campaign-1',
        source: [],
        nextCursor: null,
        loading: false,
      },
      global: { plugins: [ElementPlus] },
    })

    expect(wrapper.text()).toContain('当前预检没有可预览收件人')
  })
})
