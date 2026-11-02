<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ApiError,
  api,
  type ConsentEventView,
  type ContactView,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const contacts = ref<ContactView[]>([])
const selectedId = ref('')
const selectedContact = ref<ContactView>()
const history = ref<ConsentEventView[]>([])
const historyCursor = ref<string | null>(null)
const loadingHistory = ref(false)
const loading = ref(false)
const submitting = ref(false)
const error = ref('')
let selectionGeneration = 0
const consentForm = reactive({
  channel: 'whatsapp',
  purpose: 'marketing' as 'service' | 'marketing',
  action: 'grant' as 'grant' | 'withdraw',
  source: '',
  evidenceRef: '',
  policyVersion: '',
})
const optOutForm = reactive({
  channel: 'whatsapp',
  reason: '',
})

const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canRead = computed(() => permissions.value.has('contacts.read'))
const canConsent = computed(() => permissions.value.has('contacts.consent'))

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '同意记录操作失败'
}

function contactLabel(contact: ContactView) {
  return `${contact.display_name || '未命名'} · ${
    contact.phone || contact.phone_masked || '无号码'
  }`
}

function actionLabel(action: 'grant' | 'withdraw') {
  return action === 'grant' ? '同意' : '撤回'
}

function formatTime(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

async function selectContact(id: string) {
  const generation = ++selectionGeneration
  selectedId.value = id
  selectedContact.value = undefined
  history.value = []
  historyCursor.value = null
  loadingHistory.value = false
  if (!id) {
    selectedContact.value = undefined
    history.value = []
    return
  }
  loading.value = true
  error.value = ''
  try {
    const [contactResult, historyResult] = await Promise.all([
      api.getContact(id),
      api.listConsents(id),
    ])
    // 切换联系人后，旧请求不能覆盖当前对象，避免把 A 的证据展示在 B 的操作入口下。
    if (generation !== selectionGeneration) return
    selectedContact.value = contactResult.data
    history.value = historyResult.data
    historyCursor.value = historyResult.page.next_cursor ?? null
  } catch (caught) {
    if (generation !== selectionGeneration) return
    selectedContact.value = undefined
    history.value = []
    error.value = describe(caught)
  } finally {
    if (generation === selectionGeneration) loading.value = false
  }
}

async function loadMoreHistory() {
  if (!historyCursor.value || loadingHistory.value) return
  const generation = selectionGeneration
  loadingHistory.value = true
  try {
    const result = await api.listConsents(selectedId.value, { cursor: historyCursor.value })
    if (generation !== selectionGeneration) return
    history.value = [...history.value, ...result.data]
    historyCursor.value = result.page.next_cursor ?? null
  } catch (caught) {
    if (generation === selectionGeneration) error.value = describe(caught)
  } finally {
    if (generation === selectionGeneration) loadingHistory.value = false
  }
}

async function loadContacts() {
  loading.value = true
  error.value = ''
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    if (!canRead.value) {
      throw new ApiError('FORBIDDEN', '缺少联系人读取权限', 403)
    }
    const result = await api.listContacts({ limit: 100 })
    contacts.value = result.data
    if (result.data[0]) await selectContact(result.data[0].id)
    else {
      selectedId.value = ''
      selectedContact.value = undefined
      history.value = []
    }
  } catch (caught) {
    contacts.value = []
    selectedId.value = ''
    selectedContact.value = undefined
    history.value = []
    error.value = describe(caught)
  } finally {
    loading.value = false
  }
}

async function submitConsent() {
  if (!selectedId.value) {
    error.value = '请先选择联系人'
    return
  }
  if (
    !consentForm.source.trim()
    || !consentForm.evidenceRef.trim()
    || !consentForm.policyVersion.trim()
  ) {
    error.value = '请填写来源、证据引用和政策版本'
    return
  }
  submitting.value = true
  error.value = ''
  try {
    await api.createConsent(selectedId.value, {
      channel: consentForm.channel.trim(),
      purpose: consentForm.purpose,
      action: consentForm.action,
      source: consentForm.source.trim(),
      evidence_ref: consentForm.evidenceRef.trim(),
      policy_version: consentForm.policyVersion.trim(),
      occurred_at: new Date().toISOString(),
    })
    ElMessage.success('同意事件已追加')
    consentForm.source = ''
    consentForm.evidenceRef = ''
    await selectContact(selectedId.value)
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    submitting.value = false
  }
}

async function optOut() {
  if (!selectedId.value) {
    error.value = '请先选择联系人'
    return
  }
  if (!optOutForm.channel.trim() || !optOutForm.reason.trim()) {
    error.value = '请填写退订渠道和原因'
    return
  }
  const contactId = selectedId.value
  const generation = selectionGeneration
  const payload = { channel: optOutForm.channel.trim(), reason: optOutForm.reason.trim() }
  try {
    await ElMessageBox.confirm(
      '退订会追加一条不可删除的营销撤回事件，并立即阻止后续营销资格。',
      '登记退订',
      { type: 'warning' },
    )
  } catch {
    return
  }
  // 确认框只确认打开时的联系人；中途切换对象必须重新确认，不能把退订落到另一个人。
  if (generation !== selectionGeneration || selectedId.value !== contactId) return
  submitting.value = true
  error.value = ''
  try {
    await api.optOutContact(contactId, payload)
    ElMessage.success('退订已登记')
    optOutForm.reason = ''
    await selectContact(selectedId.value)
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  void loadContacts()
})
</script>

<template>
  <section class="workspace-page consents-page">
    <div class="page-heading">
      <div>
        <h1>同意与退订</h1>
        <p>同意历史只追加；同一用途按事件时间和序号决定当前发送资格。</p>
      </div>
      <el-tag type="success" effect="plain">F10-A · connected</el-tag>
    </div>

    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon />
    <el-alert
      v-if="authStore.status === 'authenticated' && !canConsent"
      title="当前成员仅可查看同意历史，不能登记事件或退订。"
      type="info"
      :closable="false"
      show-icon
    />

    <el-card shadow="never" class="query-card">
      <el-select
        v-model="selectedId"
        aria-label="选择联系人"
        filterable
        placeholder="选择联系人"
        :loading="loading"
        @change="selectContact"
      >
        <el-option
          v-for="contact in contacts"
          :key="contact.id"
          :label="contactLabel(contact)"
          :value="contact.id"
        />
      </el-select>
    </el-card>

    <el-skeleton v-if="loading" :rows="7" animated />
    <el-empty v-else-if="!selectedContact" description="暂无联系人，请先在联系人页创建" />
    <template v-else>
      <el-card shadow="never" class="contact-summary">
        <template #header>
          <div class="summary-heading">
            <strong>{{ selectedContact.display_name || '未命名联系人' }}</strong>
            <el-tag
              :type="selectedContact.suppressed ? 'danger' : 'success'"
              effect="plain"
            >
              {{ selectedContact.suppressed ? '已屏蔽' : '未屏蔽' }}
            </el-tag>
          </div>
        </template>
        <dl>
          <div>
            <dt>号码</dt>
            <dd>{{ selectedContact.phone || selectedContact.phone_masked || '未保存' }}</dd>
          </div>
          <div>
            <dt>标签</dt>
            <dd>{{ selectedContact.tags.join('、') || '—' }}</dd>
          </div>
          <div>
            <dt>联系人版本</dt>
            <dd>{{ selectedContact.version }}</dd>
          </div>
        </dl>
      </el-card>

      <el-card shadow="never">
        <template #header><strong>追加式同意历史</strong></template>
        <el-empty v-if="!history.length" description="该联系人还没有同意事件" />
        <el-table v-else :data="history" stripe>
          <el-table-column label="决定" width="90">
            <template #default="{ row }">
              <el-tag :type="row.action === 'grant' ? 'success' : 'danger'" effect="plain">
                {{ actionLabel(row.action) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="purpose" label="目的" width="110" />
          <el-table-column prop="channel" label="渠道" width="110" />
          <el-table-column prop="source" label="来源" min-width="130" />
          <el-table-column prop="evidence_ref" label="证据引用" min-width="150" />
          <el-table-column prop="policy_version" label="政策版本" min-width="120" />
          <el-table-column label="事件时间" min-width="180">
            <template #default="{ row }">{{ formatTime(row.occurred_at) }}</template>
          </el-table-column>
        </el-table>
        <el-button v-if="historyCursor" :loading="loadingHistory" @click="loadMoreHistory">
          加载更多同意事件
        </el-button>
      </el-card>

      <div v-if="canConsent" class="consent-forms">
        <el-card shadow="never">
          <template #header><strong>登记同意或撤回</strong></template>
          <el-form label-position="top" @submit.prevent="submitConsent">
            <div class="form-grid">
              <el-form-item label="动作">
                <select v-model="consentForm.action" class="native-select" aria-label="同意动作">
                  <option value="grant">同意</option>
                  <option value="withdraw">撤回</option>
                </select>
              </el-form-item>
              <el-form-item label="目的">
                <select v-model="consentForm.purpose" class="native-select" aria-label="同意目的">
                  <option value="marketing">营销</option>
                  <option value="service">服务</option>
                </select>
              </el-form-item>
              <el-form-item label="渠道">
                <el-input v-model="consentForm.channel" aria-label="同意渠道" maxlength="32" />
              </el-form-item>
              <el-form-item label="来源">
                <el-input v-model="consentForm.source" aria-label="同意来源" maxlength="100" />
              </el-form-item>
            </div>
            <el-form-item label="证据引用">
              <el-input
                v-model="consentForm.evidenceRef"
                aria-label="证据引用"
                maxlength="255"
              />
            </el-form-item>
            <el-form-item label="政策版本">
              <el-input
                v-model="consentForm.policyVersion"
                aria-label="政策版本"
                maxlength="40"
              />
            </el-form-item>
            <el-button type="primary" :loading="submitting" @click="submitConsent">
              登记同意事件
            </el-button>
          </el-form>
        </el-card>

        <el-card shadow="never">
          <template #header><strong>登记退订</strong></template>
          <el-form label-position="top" @submit.prevent="optOut">
            <el-form-item label="渠道">
              <el-input v-model="optOutForm.channel" aria-label="退订渠道" maxlength="32" />
            </el-form-item>
            <el-form-item label="退订原因">
              <el-input
                v-model="optOutForm.reason"
                aria-label="退订原因"
                maxlength="255"
              />
            </el-form-item>
            <el-button type="danger" plain :loading="submitting" @click="optOut">
              登记退订
            </el-button>
          </el-form>
        </el-card>
      </div>
    </template>
  </section>
</template>

<style scoped>
.summary-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.contact-summary dl {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  margin: 0;
}

.contact-summary dt {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.contact-summary dd {
  margin: 6px 0 0;
}

.consent-forms {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(280px, 1fr);
  gap: 16px;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 14px;
}

.native-select {
  width: 100%;
  min-height: 32px;
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
  padding: 0 11px;
  background: var(--el-fill-color-blank);
}

@media (max-width: 900px) {
  .contact-summary dl,
  .consent-forms,
  .form-grid {
    grid-template-columns: 1fr;
  }
}
</style>
