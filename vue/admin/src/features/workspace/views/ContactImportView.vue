<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  ApiError,
  api,
  type ContactImportFileColumns,
  type ContactImportRowView,
  type ContactImportView,
  type FileView,
  type ImportMapping,
  type JobView,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'
import {
  parseContactImportPlainNumbers,
  parseContactImportStructuredRows,
} from '../contactImportInput'

interface ContactImportBrowserFile {
  name: string
  size: number
  arrayBuffer: () => Promise<ArrayBuffer>
}

interface FileInputChangeEvent {
  target: {
    files?: ArrayLike<ContactImportBrowserFile> | null
  }
}

const mode = ref<'numbers' | 'structured' | 'file'>('numbers')
const plainText = ref('')
const structuredText = ref('')
const defaultRegion = ref('CN')
const selectedFile = ref<ContactImportBrowserFile>()
const fileView = ref<FileView>()
const fileColumns = ref<ContactImportFileColumns>()
const mapping = ref<ImportMapping>()
const customMappings = ref<Array<{ key: string; column: string }>>([])
const filePhase = ref<
  'idle' | 'uploading' | 'scanning' | 'mapping' | 'creating'
>('idle')
const fileInputVersion = ref(0)
const exportBusy = ref(false)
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
const canReadFiles = computed(() => permissions.value.has('files.read'))
const canWriteFiles = computed(() => permissions.value.has('files.write'))
const canUseFileMode = computed(
  () => canImport.value && canReadFiles.value && canWriteFiles.value,
)
const canReadPii = computed(() => permissions.value.has('contacts.pii.read'))

const FILE_MAX_BYTES = 10 * 1024 * 1024
const FILE_MIMES = {
  csv: 'text/csv',
  xls: 'application/vnd.ms-excel',
  xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
} as const

const fileStatusText = computed(() => {
  if (!selectedFile.value) return '尚未选择文件'
  if (filePhase.value === 'uploading') return '正在上传私有文件'
  if (filePhase.value === 'scanning') return '正在等待恶意文件扫描'
  if (filePhase.value === 'mapping') return '文件已就绪，请确认列映射'
  if (filePhase.value === 'creating') return '正在创建联系人导入'
  if (fileView.value?.status === 'failed') return '文件扫描失败'
  if (fileView.value?.status === 'rejected') return '文件扫描拒绝'
  return '等待上传与扫描'
})

const mappingColumns = computed(() => {
  if (!mapping.value) return []
  return [
    mapping.value.phone,
    mapping.value.display_name,
    mapping.value.first_name,
    mapping.value.last_name,
    mapping.value.other,
    ...customMappings.value.map(item => item.column),
  ].filter((column): column is string => Boolean(column))
})

const mappingIsValid = computed(() => {
  if (!mapping.value?.phone.trim()) return false
  const available = new Set(
    (fileColumns.value?.columns ?? []).map(column => column.toLowerCase()),
  )
  const columns = mappingColumns.value.map(column => column.toLowerCase())
  if (columns.some(column => !available.has(column))) return false
  if (new Set(columns).size !== columns.length) return false
  const variableCount =
    customMappings.value.length
    + Number(Boolean(mapping.value.first_name))
    + Number(Boolean(mapping.value.last_name))
    + Number(Boolean(mapping.value.other))
  if (variableCount > 20) return false
  if (new Set(customMappings.value.map(item => item.key)).size !== customMappings.value.length) {
    return false
  }
  return customMappings.value.every(item =>
    /^[a-z][a-z0-9_]{0,31}$/.test(item.key)
    && item.column
    && !['phone', 'display_name', 'whatsapp_number'].includes(item.key),
  )
})

const canCreateFileImport = computed(
  () =>
    filePhase.value === 'mapping'
    && mappingIsValid.value
    && !busy.value,
)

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

const nonValidCount = computed(() => {
  if (!importData.value) return 0
  return (
    importData.value.counts.error
    + importData.value.counts.duplicate
    + importData.value.counts.conflict
  )
})

const canDownloadErrors = computed(
  () =>
    canImport.value
    && nonValidCount.value > 0
    && ['ready', 'processing', 'completed'].includes(importData.value?.status ?? '')
    && !busy.value
    && !exportBusy.value,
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

function fileKind(
  file: ContactImportBrowserFile,
): keyof typeof FILE_MIMES | undefined {
  const extension = file.name.split('.').pop()?.toLowerCase()
  return extension === 'csv' || extension === 'xls' || extension === 'xlsx'
    ? extension
    : undefined
}

function validateSelectedFile(file: ContactImportBrowserFile) {
  if (!fileKind(file)) {
    throw new Error('仅支持 CSV、XLS 或 XLSX 文件')
  }
  if (file.size <= 0) throw new Error('文件不能为空')
  if (file.size > FILE_MAX_BYTES) throw new Error('文件不能超过 10 MiB')
}

function onFileChange(event: unknown) {
  const file = (event as FileInputChangeEvent).target.files?.[0]
  selectedFile.value = undefined
  fileView.value = undefined
  fileColumns.value = undefined
  mapping.value = undefined
  customMappings.value = []
  filePhase.value = 'idle'
  error.value = ''
  if (!file) return
  try {
    validateSelectedFile(file)
    selectedFile.value = file
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : '文件格式无效'
  }
}

async function sha256Hex(file: ContactImportBrowserFile): Promise<string> {
  if (!globalThis.crypto?.subtle) {
    throw new Error('当前浏览器不支持 SHA-256 文件校验')
  }
  const digest = await globalThis.crypto.subtle.digest(
    'SHA-256',
    await file.arrayBuffer(),
  )
  return [...new Uint8Array(digest)]
    .map(byte => byte.toString(16).padStart(2, '0'))
    .join('')
}

function wait(milliseconds: number) {
  return new Promise(resolve => globalThis.setTimeout(resolve, milliseconds))
}

async function waitForReadyFile(fileId: string): Promise<FileView> {
  for (let attempt = 0; attempt < 60; attempt += 1) {
    const result = await api.getPrivateFile(fileId)
    fileView.value = result.data
    if (result.data.status === 'ready') return result.data
    if (result.data.status === 'rejected' || result.data.status === 'failed') {
      throw new Error(
        `文件扫描失败${result.data.error_code ? ` · ${result.data.error_code}` : ''}`,
      )
    }
    await wait(1000)
  }
  throw new Error('文件扫描超时，请稍后刷新文件状态')
}

async function inspectReadyFile(fileId: string) {
  const inspected = await api.inspectContactImportFile(fileId)
  fileColumns.value = inspected.data
  mapping.value = {
    phone: '',
    ...inspected.data.suggested_mapping,
    custom: { ...(inspected.data.suggested_mapping?.custom ?? {}) },
  }
  customMappings.value = Object.entries(mapping.value.custom ?? {}).map(
    ([key, column]) => ({ key, column }),
  )
  filePhase.value = 'mapping'
}

async function uploadAndScan() {
  if (!canUseFileMode.value) {
    error.value = '文件导入需要 contacts.import、files.read 和 files.write 权限'
    return
  }
  if (!selectedFile.value) {
    error.value = '请选择要导入的联系人文件'
    return
  }
  const file = selectedFile.value
  const kind = fileKind(file)
  if (!kind) {
    error.value = '仅支持 CSV、XLS 或 XLSX 文件'
    return
  }
  busy.value = true
  filePhase.value = 'uploading'
  error.value = ''
  try {
    const digest = await sha256Hex(file)
    const intent = await api.createFileUploadIntent(
      {
        filename: file.name,
        mime: FILE_MIMES[kind],
        size_bytes: file.size,
        purpose: 'contact_import',
      },
      idempotencyKey(),
    )
    await api.uploadPrivateFile(
      intent.data.upload_url,
      file as unknown as Parameters<typeof api.uploadPrivateFile>[1],
    )
    await api.completePrivateFile(intent.data.file_id, { sha256: digest })
    filePhase.value = 'scanning'
    const ready = await waitForReadyFile(intent.data.file_id)
    await inspectReadyFile(ready.id)
  } catch (caught) {
    filePhase.value = 'idle'
    error.value = describe(caught)
  } finally {
    busy.value = false
  }
}

function buildFileMapping(): ImportMapping {
  if (!mapping.value) throw new Error('缺少文件列映射')
  return {
    phone: mapping.value.phone,
    display_name: mapping.value.display_name || null,
    first_name: mapping.value.first_name || null,
    last_name: mapping.value.last_name || null,
    other: mapping.value.other || null,
    custom: Object.fromEntries(
      customMappings.value.map(item => [item.key, item.column]),
    ),
  }
}

function addCustomMapping() {
  const used = new Set(mappingColumns.value)
  const column = fileColumns.value?.columns.find(item => !used.has(item))
  if (!column) {
    error.value = '没有可继续映射的物理列'
    return
  }
  let index = 1
  while (customMappings.value.some(item => item.key === `field_${index}`)) {
    index += 1
  }
  customMappings.value.push({ key: `field_${index}`, column })
}

function removeCustomMapping(index: number) {
  customMappings.value.splice(index, 1)
}

async function createFileImport() {
  if (!fileView.value || !canCreateFileImport.value) return
  busy.value = true
  filePhase.value = 'creating'
  error.value = ''
  clearPoll()
  try {
    const result = await api.createFileContactImport(
      {
        file_id: fileView.value.id,
        mapping: buildFileMapping(),
        default_region: defaultRegion.value.trim() || null,
      },
      idempotencyKey(),
    )
    job.value = result.data
    syncImportId(result.data.resource.id)
    await pollJob(result.data.id)
  } catch (caught) {
    filePhase.value = 'mapping'
    error.value = describe(caught)
  } finally {
    busy.value = false
  }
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

async function downloadErrors() {
  if (!importData.value || !canDownloadErrors.value) return
  exportBusy.value = true
  error.value = ''
  try {
    const created = await api.createImportErrorExport(
      {
        dataset: 'import_errors',
        filters: { import_id: importData.value.id },
        fields: [
          'row_number',
          'disposition',
          'error_codes',
          'phone_masked',
          'display_name',
          'variables',
        ],
      },
      idempotencyKey(),
    )
    let exportJob = created.data
    for (let attempt = 0; attempt < 60; attempt += 1) {
      if (exportJob.status === 'failed') {
        throw new Error(
          `错误清单生成失败${exportJob.error_code ? ` · ${exportJob.error_code}` : ''}`,
        )
      }
      if (exportJob.status === 'succeeded') break
      await wait(500)
      exportJob = (await api.getJob(exportJob.id)).data
    }
    if (exportJob.status !== 'succeeded') {
      throw new Error('错误清单生成超时，请稍后重试')
    }
    const exported = await api.getExport(exportJob.resource.id)
    if (exported.data.status !== 'succeeded' || !exported.data.file_id) {
      throw new Error('错误清单文件尚未就绪')
    }
    const ticket = await api.createExportDownloadTicket(exported.data.id)
    const link = globalThis.document.createElement('a')
    link.href = ticket.data.ticket_url
    link.rel = 'noopener'
    link.click()
    ElMessage.success('错误清单下载已开始')
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    exportBusy.value = false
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
  selectedFile.value = undefined
  fileView.value = undefined
  fileColumns.value = undefined
  mapping.value = undefined
  customMappings.value = []
  filePhase.value = 'idle'
  fileInputVersion.value += 1
  exportBusy.value = false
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
        <h1>联系人导入</h1>
        <p>
          支持号码、结构化行和扫描通过的 CSV/XLS/XLSX；所有来源复用同一套校验与确认流程。
        </p>
      </div>
      <el-tag type="success" effect="plain">F10.01-B/C · connected</el-tag>
    </div>

    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon />
    <el-alert
      title="文件导入需同时具备联系人导入、文件读取和文件写入权限；错误清单下载票据仍绑定当前 M 会话与联系人导入权限，联系人全量导出与通用文件下载尚未接入。"
      type="info"
      :closable="false"
      show-icon
    />

    <el-card v-if="canImport && !importData" shadow="never" class="import-panel">
      <template #header><strong>输入联系人</strong></template>
      <el-radio-group v-model="mode" aria-label="导入输入方式">
        <el-radio-button value="numbers">号码列表</el-radio-button>
        <el-radio-button value="structured">结构化行</el-radio-button>
        <el-radio-button
          v-if="canUseFileMode"
          value="file"
          data-testid="file-mode"
        >
          文件导入
        </el-radio-button>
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
        <div v-if="mode === 'file'" class="file-input-block">
          <p class="field-help">
            文件先进入租户私有隔离区，服务端完成 SHA-256、MIME 和恶意文件扫描后才可映射。
          </p>
          <input
            :key="fileInputVersion"
            data-testid="contact-file-input"
            class="native-file-input"
            type="file"
            accept=".csv,.xls,.xlsx"
            @change="onFileChange"
          >
          <div v-if="selectedFile" class="selected-file">
            <span>{{ selectedFile.name }}</span>
            <span>{{ Math.ceil(selectedFile.size / 1024) }} KiB</span>
          </div>
          <div class="file-actions">
            <el-button
              type="primary"
              :loading="busy"
              :disabled="!selectedFile"
              @click="uploadAndScan"
            >
              上传并扫描
            </el-button>
            <span class="field-help">{{ fileStatusText }}</span>
          </div>
          <div
            v-if="fileView?.status === 'ready'"
            class="mapping-panel"
          >
            <strong>映射列</strong>
            <p class="field-help">
              号码列必填；每个物理列只能映射一次。扫描文件
              {{ fileView.filename }} 已就绪。
            </p>
            <div v-if="mapping" class="mapping-grid">
              <label>
                <span>号码列</span>
                <el-select v-model="mapping.phone" aria-label="号码列映射">
                  <el-option
                    v-for="column in fileColumns?.columns ?? []"
                    :key="column"
                    :label="column"
                    :value="column"
                  />
                </el-select>
              </label>
              <label>
                <span>显示名称</span>
                <el-select
                  v-model="mapping.display_name"
                  aria-label="显示名称列映射"
                  clearable
                >
                  <el-option
                    v-for="column in fileColumns?.columns ?? []"
                    :key="column"
                    :label="column"
                    :value="column"
                  />
                </el-select>
              </label>
              <label>
                <span>名字</span>
                <el-select
                  v-model="mapping.first_name"
                  aria-label="名字列映射"
                  clearable
                >
                  <el-option
                    v-for="column in fileColumns?.columns ?? []"
                    :key="column"
                    :label="column"
                    :value="column"
                  />
                </el-select>
              </label>
              <label>
                <span>姓氏</span>
                <el-select
                  v-model="mapping.last_name"
                  aria-label="姓氏列映射"
                  clearable
                >
                  <el-option
                    v-for="column in fileColumns?.columns ?? []"
                    :key="column"
                    :label="column"
                    :value="column"
                  />
                </el-select>
              </label>
              <label>
                <span>其他固定变量</span>
                <el-select
                  v-model="mapping.other"
                  aria-label="其他列映射"
                  clearable
                >
                  <el-option
                    v-for="column in fileColumns?.columns ?? []"
                    :key="column"
                    :label="column"
                    :value="column"
                  />
                </el-select>
              </label>
            </div>
            <div class="custom-list">
              <div
                v-for="(item, index) in customMappings"
                :key="`${item.key}-${index}`"
                class="custom-row"
              >
                <el-input
                  v-model="item.key"
                  aria-label="自定义变量键"
                  maxlength="32"
                />
                <el-select
                  v-model="item.column"
                  aria-label="自定义物理列"
                >
                  <el-option
                    v-for="column in fileColumns?.columns ?? []"
                    :key="column"
                    :label="column"
                    :value="column"
                  />
                </el-select>
                <span>{{ item.key }} = {{ item.column }}</span>
                <el-button link type="danger" @click="removeCustomMapping(index)">
                  删除
                </el-button>
              </div>
            </div>
            <div class="file-actions">
              <el-button @click="addCustomMapping">添加自定义列</el-button>
              <el-button
                type="primary"
                :disabled="!canCreateFileImport"
                :loading="busy"
                @click="createFileImport"
              >
                创建文件导入
              </el-button>
            </div>
            <p v-if="!mappingIsValid" class="field-error">
              请确认号码列已选择、变量键有效且物理列没有重复。
            </p>
          </div>
        </div>
        <label class="region-field">
          <span>默认地区</span>
          <el-input v-model="defaultRegion" aria-label="导入默认地区" maxlength="2" />
        </label>
      </div>
      <el-button
        v-if="mode !== 'file'"
        type="primary"
        :loading="busy"
        @click="submit"
      >
        开始校验
      </el-button>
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
          v-if="nonValidCount > 0"
          :disabled="!canDownloadErrors"
          :loading="exportBusy"
          @click="downloadErrors"
        >
          下载错误清单
        </el-button>
        <span v-if="nonValidCount > 0" class="field-help">
          {{ nonValidCount }} 条错误行
        </span>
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

.field-error {
  margin: 8px 0 0;
  color: var(--el-color-danger);
  font-size: 13px;
}

.native-file-input {
  width: 100%;
  margin: 6px 0 14px;
  padding: 10px;
  border: 1px dashed var(--el-border-color);
  border-radius: var(--el-border-radius-base);
  background: var(--el-fill-color-blank);
}

.selected-file,
.file-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}

.selected-file {
  margin-bottom: 12px;
  color: var(--el-text-color-regular);
}

.file-actions {
  margin: 10px 0 16px;
}

.mapping-panel {
  margin-top: 16px;
  padding: 16px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--el-border-radius-base);
  background: var(--el-fill-color-lighter);
}

.mapping-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin: 14px 0;
}

.mapping-grid label {
  display: grid;
  gap: 6px;
  color: var(--el-text-color-regular);
  font-size: 13px;
}

.custom-list {
  display: grid;
  gap: 10px;
}

.custom-row {
  display: grid;
  grid-template-columns: minmax(140px, 0.8fr) minmax(160px, 1fr) minmax(180px, 1fr) auto;
  gap: 10px;
  align-items: center;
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
  .conflict-row,
  .mapping-grid,
  .custom-row {
    grid-template-columns: 1fr;
  }
}
</style>
