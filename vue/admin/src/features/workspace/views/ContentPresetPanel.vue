<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  ApiError,
  api,
  type ContentPresetView,
  type PatchContentPresetRequest,
} from '@wa/api-client'

const props = defineProps<{
  canEdit: boolean
  /** 连接 send_media 能力；非 supported 时媒体选项可见但禁用。 */
  mediaCapability?: 'supported' | 'unverified' | 'unsupported' | 'unknown'
}>()
const mediaCapability = () => props.mediaCapability ?? 'unknown'
const mediaSupported = () => mediaCapability() === 'supported'
const mediaDisabledReason = () => {
  const state = mediaCapability()
  if (state === 'unsupported') return '当前连接不支持自由格式媒体（send_media=unsupported），请改用已审批模板'
  if (state === 'unverified') return '当前连接的媒体能力尚未验证（send_media=unverified），验证通过后才可附加媒体'
  if (state === 'unknown') return '尚未读取连接媒体能力（send_media 未知），暂不可附加媒体'
  return ''
}

const emit = defineEmits<{
  loaded: [presets: ContentPresetView[]]
  select: [preset: ContentPresetView]
}>()

const presets = ref<ContentPresetView[]>([])
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const nextCursor = ref<string | null>(null)
const currentCursor = ref('')
const editingId = ref<string | null>(null)
const editingVersion = ref<number | null>(null)
const MEDIA_MAX_BYTES = 10 * 1024 * 1024
const MEDIA_MIMES: Record<string, string> = {
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  png: 'image/png',
  webp: 'image/webp',
  pdf: 'application/pdf',
}
const form = reactive({
  name: '',
  body: '',
  locale: 'zh-CN',
  variableKeys: '',
})
const mediaFileId = ref<string | null>(null)
const originalMediaFileId = ref<string | null>(null)
const mediaFilename = ref('')
const mediaMime = ref('')
const mediaCleared = ref(false)
const mediaUploading = ref(false)
const mediaError = ref('')

/** 本仓库 eslint 没开 DOM 全局，文件对象用最小结构声明，避免 File/BodyInit/FileList 全局名。 */
interface BrowserMediaFile {
  name: string
  size: number
  arrayBuffer(): Promise<ArrayBuffer>
}

function mediaMimeFor(file: BrowserMediaFile): string {
  const ext = file.name.split('.').pop()?.toLowerCase() ?? ''
  return MEDIA_MIMES[ext] ?? ''
}

async function sha256Hex(file: BrowserMediaFile): Promise<string> {
  const subtle = globalThis.crypto?.subtle
  if (!subtle) throw new Error('当前浏览器不支持 SHA-256 文件校验')
  const buffer = await file.arrayBuffer()
  const digest = await subtle.digest('SHA-256', buffer)
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('')
}

/** 复用仓库既有文件中转：upload-intent → PUT → complete，拿 file_id 写进 media_file_id。 */
async function attachMedia(file: BrowserMediaFile) {
  if (!mediaSupported()) {
    mediaError.value = mediaDisabledReason()
    return
  }
  if (file.size <= 0) {
    mediaError.value = '文件内容为空，不能作为媒体'
    return
  }
  if (file.size > MEDIA_MAX_BYTES) {
    mediaError.value = '文件不能超过 10 MiB'
    return
  }
  const mime = mediaMimeFor(file)
  if (!mime) {
    mediaError.value = '仅支持 JPEG、PNG、WebP、PDF 文件'
    return
  }
  mediaError.value = ''
  mediaUploading.value = true
  try {
    const digest = await sha256Hex(file)
    const intent = await api.createFileUploadIntent(
      { filename: file.name, mime, size_bytes: file.size, purpose: 'message_attachment' },
      `content-preset-media-${intentKey()}`,
    )
    await api.uploadPrivateFile(
      intent.data.upload_url,
      file as unknown as Parameters<typeof api.uploadPrivateFile>[1],
    )
    await api.completePrivateFile(intent.data.file_id, { sha256: digest })
    mediaFileId.value = intent.data.file_id
    mediaFilename.value = file.name
    mediaMime.value = mime
    mediaCleared.value = false
  } catch (caught) {
    mediaError.value = describe(caught)
  } finally {
    mediaUploading.value = false
  }
}

function intentKey() {
  return globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(16).slice(2)}`
}

async function handleMediaFileChange(event: unknown) {
  const input = (event as { target?: { files?: ArrayLike<BrowserMediaFile> | null; value?: string } }).target
  const file = input?.files?.[0]
  if (input && input.value !== undefined) input.value = ''
  if (file) await attachMedia(file)
}

function clearMedia() {
  mediaFileId.value = null
  mediaFilename.value = ''
  mediaMime.value = ''
  mediaCleared.value = true
}

async function loadMediaMeta(id: string) {
  try {
    const file = await api.getPrivateFile(id)
    mediaFilename.value = file.data.filename
    mediaMime.value = file.data.detected_mime ?? file.data.declared_mime ?? ''
  } catch {
    mediaFilename.value = ''
    mediaMime.value = ''
  }
}
const filters = reactive({
  q: '',
  enabled: '' as '' | 'true' | 'false',
})

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '内容预设操作失败'
}

function keys() {
  return form.variableKeys
    .split(',')
    .map(value => value.trim())
    .filter(Boolean)
}

async function load(cursor = '') {
  if (!props.canEdit) return
  loading.value = true
  error.value = ''
  try {
    const page = await api.listContentPresets({
      ...(filters.q.trim() ? { q: filters.q.trim() } : {}),
      ...(filters.enabled
        ? { enabled: filters.enabled === 'true' }
        : {}),
      limit: 20,
      ...(cursor ? { cursor } : {}),
    })
    presets.value = cursor ? [...presets.value, ...page.data] : page.data
    currentCursor.value = cursor
    nextCursor.value = page.page.next_cursor ?? null
    emit('loaded', presets.value)
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    loading.value = false
  }
}

async function search() {
  await load()
}

async function loadMore() {
  if (!nextCursor.value) return
  await load(nextCursor.value)
}

function resetForm() {
  editingId.value = null
  editingVersion.value = null
  mediaFileId.value = null
  originalMediaFileId.value = null
  mediaFilename.value = ''
  mediaMime.value = ''
  mediaCleared.value = false
  mediaError.value = ''
  form.name = ''
  form.body = ''
  form.locale = 'zh-CN'
  form.variableKeys = ''
}

function edit(preset: ContentPresetView) {
  editingId.value = preset.id
  editingVersion.value = preset.version
  form.name = preset.name
  form.body = preset.body
  form.locale = preset.locale
  form.variableKeys = preset.variable_keys.join(',')
  mediaFileId.value = preset.media_file_id
  originalMediaFileId.value = preset.media_file_id
  mediaFilename.value = ''
  mediaMime.value = ''
  mediaCleared.value = false
  mediaError.value = ''
  if (preset.media_file_id) void loadMediaMeta(preset.media_file_id)
}

async function save() {
  if (!props.canEdit || !form.name.trim() || !form.body.trim()) {
    error.value = '名称和正文不能为空'
    return
  }
  saving.value = true
  error.value = ''
  try {
    const payload = {
      name: form.name.trim(),
      body: form.body.trim(),
      locale: form.locale.trim(),
      variable_keys: keys(),
    }
    if (editingId.value && editingVersion.value) {
      // PATCH 三态：省略=不变、null=清除、UUID=设置。
      const patch: PatchContentPresetRequest = { ...payload }
      if (mediaCleared.value) patch.media_file_id = null
      else if (mediaFileId.value && mediaFileId.value !== originalMediaFileId.value) {
        patch.media_file_id = mediaFileId.value
      }
      await api.updateContentPreset(
        editingId.value,
        patch,
        editingVersion.value,
      )
      ElMessage.success('内容预设已生成新版本')
    } else {
      await api.createContentPreset(
        mediaFileId.value ? { ...payload, media_file_id: mediaFileId.value } : payload,
      )
      ElMessage.success('内容预设已保存')
    }
    resetForm()
    await load()
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    saving.value = false
  }
}

async function archive(preset: ContentPresetView) {
  if (!props.canEdit) return
  error.value = ''
  try {
    await api.archiveContentPreset(preset.id)
    ElMessage.success('内容预设已归档')
    await load()
  } catch (caught) {
    error.value = describe(caught)
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <el-card shadow="never" class="content-preset-panel">
    <template #header>
      <div class="preset-heading">
        <div>
          <strong>本地内容预设</strong>
          <span>本地文本复用，不提交上游审批，也不会直接发送。</span>
        </div>
        <el-tag type="info" effect="plain">provider_approved=false</el-tag>
      </div>
    </template>

    <el-alert
      v-if="error"
      type="error"
      :title="error"
      :closable="false"
      show-icon
    />

    <el-skeleton v-if="loading" :rows="3" animated />
    <template v-else>
      <el-empty
        v-if="!presets.length"
        description="当前租户还没有本地内容预设"
      />
      <el-table v-else :data="presets" stripe>
        <el-table-column prop="name" label="名称" min-width="160" />
        <el-table-column prop="body" label="正文" min-width="260" />
        <el-table-column prop="locale" label="语言" width="100" />
        <el-table-column label="版本" width="80">
          <template #default="{ row }">v{{ row.version }}</template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.enabled ? 'success' : 'info'" effect="plain">
              {{ row.enabled ? '可用' : '已归档' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="200">
          <template #default="{ row }">
            <el-button
              v-if="row.enabled"
              link
              type="primary"
              :data-test="`select-${row.id}`"
              @click="emit('select', row)"
            >
              选择
            </el-button>
            <el-button
              v-if="canEdit && row.enabled"
              link
              :data-test="`edit-${row.id}`"
              @click="edit(row)"
            >
              编辑
            </el-button>
            <el-button
              v-if="canEdit && row.enabled"
              link
              type="danger"
              :data-test="`archive-${row.id}`"
              @click="archive(row)"
            >
              归档
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </template>

    <div class="preset-query-row">
      <el-input
        v-model="filters.q"
        aria-label="预设搜索"
        placeholder="搜索名称"
        clearable
      />
      <el-select
        v-model="filters.enabled"
        aria-label="预设状态"
        clearable
        placeholder="全部状态"
      >
        <el-option label="可用" value="true" />
        <el-option label="已归档" value="false" />
      </el-select>
      <el-button @click="search">查询预设</el-button>
    </div>
    <div v-if="nextCursor" class="preset-load-more">
      <el-button
        data-test="preset-load-more"
        :loading="loading"
        @click="loadMore"
      >
        加载更多
      </el-button>
    </div>

    <el-form v-if="canEdit" label-position="top" class="preset-form">
      <div class="preset-form-grid">
        <el-form-item label="名称">
          <el-input v-model="form.name" aria-label="预设名称" maxlength="80" />
        </el-form-item>
        <el-form-item label="语言">
          <el-input v-model="form.locale" aria-label="预设语言" maxlength="16" />
        </el-form-item>
      </div>
      <el-form-item label="正文">
        <el-input
          v-model="form.body"
          aria-label="预设正文"
          type="textarea"
          :rows="4"
          maxlength="4096"
          placeholder="例如：你好 {{first_name}}"
        />
      </el-form-item>
      <el-form-item label="变量键">
        <el-input
          v-model="form.variableKeys"
          aria-label="预设变量"
          placeholder="first_name,last_name"
        />
      </el-form-item>
      <el-form-item label="附加媒体">
        <div class="preset-media" data-test="preset-media">
          <input
            type="file"
            accept=".jpg,.jpeg,.png,.webp,.pdf"
            aria-label="附加媒体文件"
            :disabled="mediaUploading || !mediaSupported()"
            data-test="preset-media-input"
            @change="handleMediaFileChange"
          >
          <span v-if="mediaCapability() !== 'supported'" class="preset-media-reason" data-test="preset-media-reason">
            {{ mediaDisabledReason() }}
          </span>
          <template v-else-if="mediaFileId">
            <el-tag type="success" effect="plain" data-test="preset-media-current">
              {{ mediaFilename || mediaFileId }}<template v-if="mediaMime"> · {{ mediaMime }}</template>
            </el-tag>
            <el-button link type="danger" data-test="preset-media-clear" @click="clearMedia">清除媒体</el-button>
          </template>
          <span v-else class="preset-media-reason">未附加媒体（纯文本预设）</span>
          <span v-if="mediaUploading" class="preset-media-reason">上传中…</span>
        </div>
        <p v-if="mediaError" class="preset-media-error" data-test="preset-media-error">{{ mediaError }}</p>
      </el-form-item>
      <div class="preset-actions">
        <el-button v-if="editingId" @click="resetForm">取消编辑</el-button>
        <el-button type="primary" :loading="saving" @click="save">
          保存预设
        </el-button>
      </div>
    </el-form>
  </el-card>
</template>

<style scoped>
.content-preset-panel {
  margin-top: 16px;
}

.preset-heading,
.preset-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.preset-query-row {
  display: grid;
  grid-template-columns: minmax(180px, 1fr) 150px auto;
  gap: 10px;
  margin-top: 14px;
}

.preset-load-more {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}

.preset-heading > div {
  display: grid;
  gap: 4px;
}

.preset-heading span {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.preset-form {
  margin-top: 18px;
  padding-top: 18px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.preset-media {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.preset-media-reason {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.preset-media-error {
  color: var(--el-color-danger);
  font-size: 13px;
  margin: 6px 0 0;
}

.preset-form-grid {
  display: grid;
  grid-template-columns: minmax(180px, 1fr) 160px;
  gap: 12px;
}

@media (max-width: 720px) {
  .preset-form-grid,
  .preset-query-row {
    grid-template-columns: 1fr;
  }
}
</style>
