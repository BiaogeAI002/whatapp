<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  ApiError,
  api,
  type ContactImportRowView,
  type ContactImportView,
  type JobView,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'
import {
  parseContactImportPlainNumbers,
  parseContactImportStructuredRows,
} from '../contactImportInput'

const mode = ref<'numbers' | 'structured'>('numbers')
const plainText = ref('')
const structuredText = ref('')
const defaultRegion = ref('CN')
const importData = ref<ContactImportView>()
const rows = ref<ContactImportRowView[]>([])
const job = ref<JobView>()
const busy = ref(false)
const loading = ref(false)
const loadingMore = ref(false)
const error = ref('')
const nextCursor = ref<string | null>(null)
const conflictSelections = ref<Record<string, string>>({})
let pollTimer: ReturnType<typeof globalThis.setTimeout> | undefined

const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canImport = computed(() => permissions.value.has('contacts.import'))
const canReadPii = computed(() => permissions.value.has('contacts.pii.read'))

const conflicts = computed(() => {
  const grouped = new Map<string, ContactImportRowView[]>()
  for (const row of rows.value) {
    if (row.disposition !== 'conflict' || !row.normalized_contact_ref) continue
    const group = grouped.get(row.normalized_contact_ref) ?? []
    group.push(row)
    grouped.set(row.normalized_contact_ref, group)
  }
  return [...grouped.entries()]
    .map(([ref, groupRows]) => ({
      ref,
      rows: groupRows.sort((left, right) => left.row_number - right.row_number),
      resolved: groupRows.some(row => row.selected),
    }))
    .filter(group => !group.resolved)
})

const canConfirm = computed(
  () =>
    canImport.value
    && importData.value?.status === 'ready'
    && (importData.value.counts.conflict ?? 0) === 0
    && !busy.value,
)

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '联系人导入失败'
}

function idempotencyKey() {
  if (
    typeof globalThis.crypto !== 'undefined'
    && typeof globalThis.crypto.randomUUID === 'function'
  ) {
    return globalThis.crypto.randomUUID()
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, character => {
    const value = Math.floor(Math.random() * 16)
    return (character === 'x' ? value : (value & 0x3) | 0x8).toString(16)
  })
}

function syncImportId(id: string | null) {
  const url = new globalThis.URL(globalThis.location.href)
  if (id) url.searchParams.set('import_id', id)
  else url.searchParams.delete('import_id')
  globalThis.history.replaceState({}, '', url)
}

function clearPoll() {
  if (pollTimer) globalThis.clearTimeout(pollTimer)
  pollTimer = undefined
}

function schedulePoll(jobId: string) {
  clearPoll()
  pollTimer = globalThis.setTimeout(() => {
    void pollJob(jobId)
  }, 1000)
}

async function loadRows(reset = true) {
  if (!importData.value) return
  loadingMore.value = !reset
  try {
    const result = await api.listContactImportRows(importData.value.id, {
      limit: 100,
      ...(!reset && nextCursor.value ? { cursor: nextCursor.value } : {}),
    })
    rows.value = reset ? result.data : [...rows.value, ...result.data]
    nextCursor.value = result.page.next_cursor ?? null
    if (reset) {
      const selections: Record<string, string> = {}
      for (const row of result.data) {
        if (row.disposition === 'conflict' && row.selected && row.normalized_contact_ref) {
          selections[row.normalized_contact_ref] = row.id
        }
      }
      conflictSelections.value = selections
    }
  } finally {
    loadingMore.value = false
  }
}

async function loadImport(id: string, reset = true) {
  loading.value = reset
  error.value = ''
  try {
    const result = await api.getContactImport(id)
    importData.value = result.data
    syncImportId(id)
    await loadRows(reset)
    if (['validating', 'processing'].includes(result.data.status)) {
      const pendingJobId =
        result.data.status === 'processing'
          ? result.data.processing_job_id
          : result.data.validation_job_id
      if (pendingJobId) schedulePoll(pendingJobId)
    }
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    loading.value = false
  }
}

async function pollJob(jobId: string) {
  try {
    const result = await api.getJob(jobId)
    job.value = result.data
    if (['pending', 'running', 'retrying'].includes(result.data.status)) {
      schedulePoll(jobId)
      return
    }
    if (result.data.status === 'failed') {
      error.value = `作业失败${result.data.error_code ? ` · ${result.data.error_code}` : ''}`
      return
    }
    await loadImport(result.data.resource.id)
  } catch (caught) {
    error.value = describe(caught)
  }
}

function parseSelectedInput() {
  const selectedValue =
    mode.value === 'numbers' ? plainText.value : structuredText.value
  const fallbackValue =
    mode.value === 'numbers' ? structuredText.value : plainText.value
  if (selectedValue.trim()) {
    return mode.value === 'numbers'
      ? parseContactImportPlainNumbers(selectedValue)
      : parseContactImportStructuredRows(selectedValue)
  }
  if (!fallbackValue.trim()) throw new Error('请至少输入一行联系人数据')
  return mode.value === 'numbers'
    ? parseContactImportStructuredRows(fallbackValue)
    : parseContactImportPlainNumbers(fallbackValue)
}

async function submit() {
  if (!canImport.value) {
    error.value = '缺少 contacts.import 权限'
    return
  }
  busy.value = true
  error.value = ''
  clearPoll()
  try {
    const inputRows = parseSelectedInput()
    if (inputRows.length > 1000) throw new Error('手工导入最多支持 1000 行')
    const result = await api.createManualContactImport(
      {
        rows: inputRows,
        default_region: defaultRegion.value.trim() || null,
      },
      idempotencyKey(),
    )
    job.value = result.data
    syncImportId(result.data.resource.id)
    await pollJob(result.data.id)
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    busy.value = false
  }
}

async function resolveConflicts() {
  if (!importData.value) return
  if (conflicts.value.some(group => !conflictSelections.value[group.ref])) {
    error.value = '请为每个冲突组选择保留行'
    return
  }
  busy.value = true
  error.value = ''
  try {
    const result = await api.resolveContactImport(
      importData.value.id,
      {
        choices: conflicts.value.map(group => ({
          normalized_contact_ref: group.ref,
          row_id: conflictSelections.value[group.ref]!,
        })),
      },
      importData.value.version,
    )
    job.value = result.data
    await loadImport(importData.value.id)
    await pollJob(result.data.id)
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    busy.value = false
  }
}

async function confirmImport() {
  if (!importData.value || !canConfirm.value) return
  busy.value = true
  error.value = ''
  try {
    const result = await api.confirmContactImport(
      importData.value.id,
      {
        source_hash: importData.value.source_hash,
        config_hash: importData.value.config_hash,
      },
      importData.value.version,
      idempotencyKey(),
    )
    job.value = result.data
    await loadImport(importData.value.id)
    await pollJob(result.data.id)
    ElMessage.success('联系人导入作业已提交')
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    busy.value = false
  }
}

async function loadMore() {
  await loadRows(false)
}

function resetWorkflow() {
  clearPoll()
  mode.value = 'numbers'
  plainText.value = ''
  structuredText.value = ''
  importData.value = undefined
  rows.value = []
  job.value = undefined
  nextCursor.value = null
  conflictSelections.value = {}
  error.value = ''
  syncImportId(null)
}

onMounted(async () => {
  await authStore.initialize()
  if (authStore.status !== 'authenticated') return
  if (!canImport.value) {
    error.value = '缺少 contacts.import 权限'
    return
  }
  const requested = new globalThis.URL(
    globalThis.location.href,
  ).searchParams.get('import_id')
  if (requested) await loadImport(requested)
})

onBeforeUnmount(clearPoll)
</script>

<template>
  <section class="workspace-page contact-import-page">
    <div class="page-heading">
      <div>
        <h1>联系人手工导入</h1>
        <p>最多 1000 行；校验不会创建联系人，确认后才复用或新建联系人。</p>
      </div>
      <el-tag type="success" effect="plain">F10.01-A · connected</el-tag>
    </div>

    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon />
    <el-alert
      title="CSV/XLSX 文件上传、扫描和下载票据属于 F10.01-B；本页不接受文件。"
      type="info"
      :closable="false"
      show-icon
    />

    <el-card v-if="canImport && !importData" shadow="never" class="import-panel">
      <template #header><strong>输入联系人</strong></template>
      <el-radio-group v-model="mode" aria-label="导入输入方式">
        <el-radio-button value="numbers">号码列表</el-radio-button>
        <el-radio-button value="structured">结构化行</el-radio-button>
      </el-radio-group>
      <div class="input-grid">
        <div v-show="mode === 'numbers'">
          <p class="field-help">每行一个号码，也可使用逗号或分号分隔。</p>
          <el-input
            v-model="plainText"
            aria-label="手工号码列表"
            type="textarea"
            :rows="8"
            placeholder="13900000001&#10;13900000002"
          />
        </div>
        <div v-show="mode === 'structured'">
          <p class="field-help">
            首行建议为 phone,display_name,first_name,last_name,other；其他表头会成为变量。
          </p>
          <el-input
            v-model="structuredText"
            aria-label="结构化联系人行"
            type="textarea"
            :rows="8"
            placeholder="phone,display_name,first_name&#10;13900000001,客户 A,Alice"
          />
        </div>
        <label class="region-field">
          <span>默认地区</span>
          <el-input v-model="defaultRegion" aria-label="导入默认地区" maxlength="2" />
        </label>
      </div>
      <el-button type="primary" :loading="busy" @click="submit">开始校验</el-button>
    </el-card>

    <el-skeleton v-if="loading" :rows="6" animated />
    <template v-else-if="importData">
      <div class="import-counts">
        <el-card v-for="item in [
          { label: '输入行', value: importData.counts.total },
          { label: '可导入', value: importData.counts.valid },
          { label: '格式错误', value: importData.counts.error },
          { label: '重复折叠', value: importData.counts.duplicate },
          { label: '待解决冲突', value: importData.counts.conflict },
        ]" :key="item.label" shadow="never">
          <span>{{ item.label }}</span>
          <strong>{{ item.value }}</strong>
        </el-card>
      </div>

      <el-card shadow="never">
        <div class="status-line">
          <span>Import {{ importData.id }}</span>
          <el-tag effect="plain">{{ importData.status }}</el-tag>
          <span v-if="job">Job · {{ job.status }}</span>
          <span>{{ canReadPii ? '完整号码权限' : '脱敏号码' }}</span>
        </div>
      </el-card>

      <el-card v-if="conflicts.length" shadow="never" class="conflict-panel">
        <template #header><strong>解决变量冲突</strong></template>
        <div v-for="(group, index) in conflicts" :key="group.ref" class="conflict-row">
          <div>
            <strong>{{ group.rows[0]?.phone_masked || '同一号码' }}</strong>
            <p>请选择要保留的联系人变量快照。</p>
          </div>
          <select
            v-model="conflictSelections[group.ref]"
            class="native-select"
            :aria-label="`冲突组 ${index + 1}`"
          >
            <option value="">请选择</option>
            <option v-for="row in group.rows" :key="row.id" :value="row.id">
              第 {{ row.row_number }} 行 · {{ row.display_name || '未命名' }}
            </option>
          </select>
        </div>
        <el-button type="primary" :loading="busy" @click="resolveConflicts">
          提交冲突选择
        </el-button>
      </el-card>

      <el-card shadow="never">
        <template #header><strong>逐行结果</strong></template>
        <el-table :data="rows" stripe>
          <el-table-column prop="row_number" label="行" width="70" />
          <el-table-column label="号码" min-width="150">
            <template #default="{ row }">{{ row.phone || row.phone_masked || '—' }}</template>
          </el-table-column>
          <el-table-column prop="display_name" label="名称" min-width="130" />
          <el-table-column label="变量" min-width="180">
            <template #default="{ row }">
              {{ Object.entries(row.variables).map(([key, value]) => `${key}=${value}`).join('；') || '—' }}
            </template>
          </el-table-column>
          <el-table-column label="结果" width="110">
            <template #default="{ row }">
              <el-tag
                :type="row.disposition === 'valid' ? 'success' : row.disposition === 'error' ? 'danger' : 'warning'"
                effect="plain"
              >
                {{ row.disposition }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="说明" min-width="220">
            <template #default="{ row }">{{ row.error_codes.join(', ') || '—' }}</template>
          </el-table-column>
        </el-table>
        <div v-if="nextCursor" class="load-more">
          <el-button :loading="loadingMore" @click="loadMore">加载更多行</el-button>
        </div>
      </el-card>

      <div class="import-actions">
        <el-button @click="resetWorkflow">开始新的导入</el-button>
        <el-button
          type="primary"
          :disabled="!canConfirm"
          :loading="busy"
          @click="confirmImport"
        >
          确认导入
        </el-button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.import-panel,
.conflict-panel {
  margin-bottom: 16px;
}

.input-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 180px;
  gap: 16px;
  margin: 16px 0;
}

.region-field {
  display: grid;
  align-content: start;
  gap: 8px;
  font-size: 13px;
}

.field-help {
  margin: 0 0 8px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.import-counts {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}

.import-counts :deep(.el-card__body) {
  display: grid;
  gap: 8px;
}

.import-counts span,
.status-line {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.import-counts strong {
  font-size: 24px;
}

.status-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}

.conflict-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(220px, 320px);
  gap: 16px;
  align-items: center;
  margin-bottom: 14px;
}

.conflict-row p {
  margin: 4px 0 0;
  color: var(--el-text-color-secondary);
}

.native-select {
  width: 100%;
  min-height: 32px;
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
  padding: 0 11px;
  background: var(--el-fill-color-blank);
}

.import-actions,
.load-more {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 16px;
}

@media (max-width: 900px) {
  .input-grid,
  .import-counts,
  .conflict-row {
    grid-template-columns: 1fr;
  }
}
</style>
