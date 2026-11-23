<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  ApiError,
  api,
  type JobView,
  type SettingNamespaceView,
  type SettingRevisionSummaryView,
  type SettingRevisionView,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const fields = [
  { key: 'system_name', label: '系统名称', maxlength: 80, multiline: false },
  { key: 'description', label: '系统描述', maxlength: 500, multiline: true },
  { key: 'footer_text', label: '页脚文字', maxlength: 120, multiline: false },
  { key: 'footer_link', label: '页脚链接', maxlength: 500, multiline: false },
  { key: 'copyright', label: '版权信息', maxlength: 200, multiline: false },
  { key: 'filing_number', label: '备案号', maxlength: 80, multiline: false },
] as const

const loading = ref(false)
const submitting = ref(false)
const error = ref('')
const active = ref<SettingNamespaceView>()
const revisions = ref<SettingRevisionSummaryView[]>([])
const nextCursor = ref<string | null>(null)
const selected = ref<SettingRevisionView>()
const editingKey = ref<string | null>(null)
const editValue = ref('')
const validationJob = ref<JobView>()

const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canWrite = computed(() => permissions.value.has('settings.write'))
const activeValues = computed(() =>
  Object.fromEntries(active.value?.entries.map(item => [item.key, item.value]) ?? []),
)

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '品牌配置操作失败'
}

function newIdempotencyKey() {
  if (
    typeof globalThis.crypto !== 'undefined' &&
    typeof globalThis.crypto.randomUUID === 'function'
  ) {
    return globalThis.crypto.randomUUID()
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, char => {
    const value = Math.floor(Math.random() * 16)
    return (char === 'x' ? value : (value & 0x3) | 0x8).toString(16)
  })
}

function validationLabel(value: string) {
  return value === 'pending' ? '待验证' : value === 'passed' ? '验证通过' : '验证失败'
}

function validationType(value: string) {
  return value === 'passed' ? 'success' : value === 'failed' ? 'danger' : 'warning'
}

function originLabel(value: string) {
  return value === 'candidate'
    ? '字段候选'
    : value === 'defaults'
      ? '默认值候选'
      : value === 'rollback'
        ? '回滚候选'
        : '初始配置'
}

function safeFooterLink(value: string) {
  try {
    const url = new globalThis.URL(value)
    return ['http:', 'https:'].includes(url.protocol) &&
      Boolean(url.hostname) &&
      !url.username &&
      !url.password
      ? value
      : ''
  } catch {
    return ''
  }
}

function jobIdFromStatusUrl(statusUrl: string) {
  const id = statusUrl.split(/[?#]/, 1)[0]?.replace(/\/$/, '').split('/').pop()
  if (!id || !/^[0-9a-f-]{36}$/i.test(id)) {
    throw new Error('验证作业缺少可读取的作业 ID')
  }
  return id
}

function terminalJobStatus(status: JobView['status']) {
  return ['succeeded', 'failed', 'cancelled'].includes(status)
}

async function followValidationJob(initial: JobView) {
  const jobId = jobIdFromStatusUrl(initial.status_url)
  let current = initial
  validationJob.value = current
  for (let attempt = 0; attempt < 10 && !terminalJobStatus(current.status); attempt += 1) {
    current = (await api.getJob(jobId)).data
    validationJob.value = current
    if (!terminalJobStatus(current.status)) {
      await new Promise(resolve => globalThis.setTimeout(resolve, 500))
    }
  }
  if (!terminalJobStatus(current.status)) {
    throw new Error('验证作业仍在处理中，请稍后刷新')
  }
  return current
}

function jobAlertType(status: JobView['status']) {
  return status === 'succeeded'
    ? 'success'
    : status === 'failed' || status === 'cancelled'
      ? 'error'
      : 'warning'
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    if (!permissions.value.has('settings.read')) {
      throw new ApiError('FORBIDDEN', '缺少品牌配置读取权限', 403)
    }
    const [namespace, revisionPage] = await Promise.all([
      api.getSettings('branding'),
      api.listSettingRevisions('branding', { limit: 20 }),
    ])
    active.value = namespace.data
    revisions.value = revisionPage.data
    nextCursor.value = revisionPage.page.next_cursor ?? null
    selected.value = undefined
    editingKey.value = null
    validationJob.value = undefined
  } catch (caught) {
    active.value = undefined
    revisions.value = []
    error.value = describe(caught)
  } finally {
    loading.value = false
  }
}

async function loadMore() {
  if (!nextCursor.value) return
  try {
    const page = await api.listSettingRevisions('branding', {
      limit: 20,
      cursor: nextCursor.value,
    })
    revisions.value = [...revisions.value, ...page.data]
    nextCursor.value = page.page.next_cursor ?? null
  } catch (caught) {
    error.value = describe(caught)
  }
}

function startEdit(key: string) {
  editingKey.value = key
  editValue.value = activeValues.value[key] ?? ''
  selected.value = undefined
  validationJob.value = undefined
}

function cancelEdit() {
  editingKey.value = null
  editValue.value = ''
}

async function createCandidate() {
  if (!active.value || !editingKey.value) return
  if (editValue.value === activeValues.value[editingKey.value]) {
    error.value = '当前字段尚未修改'
    return
  }
  submitting.value = true
  error.value = ''
  try {
    const created = await api.createSettingCandidate(
      'branding',
      editingKey.value,
      editValue.value,
      active.value.version,
      newIdempotencyKey(),
    )
    selected.value = (
      await api.getSettingRevision('branding', created.data.candidate_version)
    ).data
    validationJob.value = undefined
    editingKey.value = null
    editValue.value = ''
    ElMessage.success('候选已创建，当前生效配置未改变')
    await loadRevisions()
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    submitting.value = false
  }
}

async function loadRevisions() {
  const page = await api.listSettingRevisions('branding', { limit: 20 })
  revisions.value = page.data
  nextCursor.value = page.page.next_cursor ?? null
}

async function validateCandidate(revision = selected.value) {
  if (!revision || !active.value) return
  submitting.value = true
  error.value = ''
  validationJob.value = undefined
  try {
    const response = await api.validateSettingCandidate(
      'branding',
      revision.candidate_version,
      newIdempotencyKey(),
    )
    const job = await followValidationJob(response.data)
    if (job.status === 'failed') {
      throw new Error(
        `验证作业失败${job.error_code ? `：${job.error_code}` : ''}`,
      )
    }
    selected.value = (
      await api.getSettingRevision(
        'branding',
        revision.candidate_version,
      )
    ).data
    await loadRevisions()
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    submitting.value = false
  }
}

async function activateCandidate(revision = selected.value) {
  if (!revision || !active.value) return
  submitting.value = true
  error.value = ''
  try {
    active.value = (
      await api.activateSettingCandidate(
        'branding',
        revision.candidate_version,
        active.value.version,
      )
    ).data
    selected.value = (
      await api.getSettingRevision('branding', revision.candidate_version)
    ).data
    validationJob.value = undefined
    await loadRevisions()
    ElMessage.success(`已激活修订 v${revision.candidate_version}`)
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    submitting.value = false
  }
}

async function restoreDefaults() {
  if (!active.value) return
  submitting.value = true
  error.value = ''
  try {
    const created = await api.restoreBrandingDefaults(
      active.value.version,
      newIdempotencyKey(),
    )
    selected.value = (
      await api.getSettingRevision('branding', created.data.candidate_version)
    ).data
    validationJob.value = undefined
    await loadRevisions()
    ElMessage.success('默认值候选已创建，仍需验证和激活')
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    submitting.value = false
  }
}

async function rollback(revision: SettingRevisionSummaryView) {
  if (!active.value) return
  submitting.value = true
  error.value = ''
  try {
    const created = await api.rollbackSettingRevision(
      'branding',
      revision.candidate_version,
      active.value.version,
      newIdempotencyKey(),
    )
    selected.value = (
      await api.getSettingRevision('branding', created.data.candidate_version)
    ).data
    validationJob.value = undefined
    await loadRevisions()
    ElMessage.success('回滚候选已创建，仍需验证和激活')
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    submitting.value = false
  }
}

async function showRevision(revision: SettingRevisionSummaryView) {
  try {
    selected.value = (
      await api.getSettingRevision('branding', revision.candidate_version)
    ).data
    validationJob.value = undefined
  } catch (caught) {
    error.value = describe(caught)
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <section class="workspace-page settings-page">
    <div class="page-heading">
      <div>
        <h1>品牌与系统设置</h1>
        <p>按字段创建候选，验证通过后再激活；候选不会直接覆盖当前品牌。</p>
      </div>
      <el-tag type="success" effect="plain">F19.01-A · branding</el-tag>
    </div>

    <el-alert
      title="本切片只支持六个文本字段；每次只能保存一个字段，不支持整表单原子提交。"
      type="info"
      :closable="false"
      show-icon
    />
    <el-alert
      v-if="error"
      type="error"
      :title="error"
      :closable="false"
      show-icon
    />
    <el-alert
      v-if="validationJob"
      :title="`验证作业 ${validationJob.status}`"
      :description="`${validationJob.id} · 已处理 ${validationJob.processed} · 成功 ${validationJob.succeeded} · 失败 ${validationJob.failed}${validationJob.error_code ? ` · ${validationJob.error_code}` : ''}`"
      :type="jobAlertType(validationJob.status)"
      :closable="false"
      show-icon
    />
    <el-skeleton v-if="loading" :rows="8" animated />

    <template v-else-if="active">
      <el-card shadow="never" class="settings-specialized-card">
        <div class="settings-version-bar">
          <div><span>当前生效修订</span><strong>v{{ active.active_revision }}</strong></div>
          <div><span>并发版本</span><strong>{{ active.version }}</strong></div>
          <el-button v-if="canWrite" @click="restoreDefaults">恢复默认值候选</el-button>
        </div>

        <div class="settings-specialized-grid">
          <div class="settings-editor">
            <article
              v-for="field in fields"
              :key="field.key"
              class="settings-field-row"
            >
              <div>
                <strong>{{ field.label }}</strong>
                <span>{{ activeValues[field.key] || '未配置' }}</span>
              </div>
              <template v-if="editingKey === field.key">
                <el-input
                  v-model="editValue"
                  :aria-label="field.label"
                  :maxlength="field.maxlength"
                  :type="field.multiline ? 'textarea' : 'text'"
                />
                <div class="settings-actions">
                  <el-button type="primary" :loading="submitting" @click="createCandidate">
                    创建此字段候选
                  </el-button>
                  <el-button @click="cancelEdit">取消</el-button>
                </div>
              </template>
              <el-button v-else-if="canWrite" link type="primary" @click="startEdit(field.key)">
                编辑此字段
              </el-button>
            </article>
          </div>

          <aside class="settings-preview" aria-label="品牌预览">
            <span class="brand-mark">wa</span>
            <h2>{{ activeValues.system_name || '未命名系统' }}</h2>
            <p>{{ activeValues.description || '暂无系统描述' }}</p>
            <div class="settings-preview-footer">
              <a
                v-if="safeFooterLink(activeValues.footer_link || '')"
                :href="safeFooterLink(activeValues.footer_link || '')"
                target="_blank"
                rel="noreferrer"
              >
                {{ activeValues.footer_text || activeValues.footer_link }}
              </a>
              <span v-else>{{ activeValues.footer_text || '暂无页脚文字' }}</span>
              <small>{{ activeValues.copyright }} {{ activeValues.filing_number }}</small>
            </div>
          </aside>
        </div>
      </el-card>

      <el-card v-if="selected" shadow="never" class="settings-candidate-card">
        <template #header>
          <div class="market-section-heading">
            <h2>候选 v{{ selected.candidate_version }}</h2>
            <el-tag :type="validationType(selected.validation)" effect="plain">
              {{ validationLabel(selected.validation) }}
            </el-tag>
          </div>
        </template>
        <p>
          {{ originLabel(selected.origin) }} · 基于版本 {{ selected.base_version }}
          · {{ selected.created_at }}
        </p>
        <dl class="settings-candidate-values">
          <template v-for="field in fields" :key="field.key">
            <dt>{{ field.label }}</dt>
            <dd>{{ selected.values[field.key] || '未配置' }}</dd>
          </template>
        </dl>
        <el-alert
          v-for="item in selected.validation_errors"
          :key="`${item.field}-${item.reason}`"
          type="error"
          :title="`${item.field}：${item.reason}`"
          :closable="false"
        />
        <div class="settings-actions">
          <el-button
            v-if="canWrite && selected.validation === 'pending'"
            type="primary"
            :loading="submitting"
            @click="validateCandidate()"
          >
            验证候选
          </el-button>
          <el-button
            v-if="canWrite && selected.validation === 'passed' && !selected.active"
            type="success"
            :loading="submitting"
            @click="activateCandidate()"
          >
            激活候选
          </el-button>
        </div>
      </el-card>

      <el-card shadow="never" class="settings-revisions-card">
        <template #header>
          <div class="market-section-heading"><h2>修订历史</h2></div>
        </template>
        <el-empty v-if="!revisions.length" description="尚无修订记录" />
        <div v-else class="settings-revision-list">
          <article v-for="revision in revisions" :key="revision.candidate_version">
            <div>
              <strong>v{{ revision.candidate_version }} · {{ originLabel(revision.origin) }}</strong>
              <span>基于版本 {{ revision.base_version }} · {{ revision.created_at }}</span>
            </div>
            <el-tag v-if="revision.active" type="success">当前生效</el-tag>
            <el-tag v-else :type="validationType(revision.validation)" effect="plain">
              {{ validationLabel(revision.validation) }}
            </el-tag>
            <div class="revision-actions">
              <el-button link type="primary" @click="showRevision(revision)">查看</el-button>
              <el-button
                v-if="canWrite && revision.validation === 'passed' && !revision.active"
                link
                type="warning"
                @click="rollback(revision)"
              >
                创建回滚候选
              </el-button>
            </div>
          </article>
        </div>
        <el-button v-if="nextCursor" @click="loadMore">加载更多</el-button>
      </el-card>
    </template>
  </section>
</template>
