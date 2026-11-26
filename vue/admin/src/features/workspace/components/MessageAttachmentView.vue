<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  api,
  type MessageAttachmentView as AttachmentView,
} from '@wa/api-client'
import {
  observeNearViewport,
  releasePreview,
  retainPreview,
  withPreviewSlot,
} from '../mediaPreviewBudget'

const props = defineProps<{
  messageId: string
  attachment: AttachmentView
}>()

const objectUrl = ref('')
const loading = ref(false)
const failed = ref(false)
const showPdf = ref(false)
const imageHost = ref()

let nextPreviewId = 0
const previewId = `media-preview-${++nextPreviewId}-${Math.random()
  .toString(36)
  .slice(2)}`

const isPdf = computed(
  () =>
    props.attachment.media_type === 'document'
    && props.attachment.mime === 'application/pdf',
)

const isImage = computed(() => props.attachment.media_type === 'image')

const statusText = computed(() => {
  const labels: Record<AttachmentView['status'], string> = {
    pending_fetch: '等待接收媒体',
    fetching: '正在接收媒体',
    retrying: '媒体接收重试中',
    scanning: '安全扫描中',
    ready: '',
    rejected: '安全扫描未通过',
    failed: '媒体接收失败',
  }
  return labels[props.attachment.status]
})

const sizeText = computed(() => {
  if (!props.attachment.size_bytes) return ''
  return `${Math.ceil(props.attachment.size_bytes / 1024)} KiB`
})

function resetObjectUrl() {
  if (objectUrl.value) globalThis.URL.revokeObjectURL(objectUrl.value)
  objectUrl.value = ''
}

// Bumped whenever a pending load must be discarded (unmount or the attachment
// stops being downloadable), so a late Blob never creates a URL or clicks a link.
let generation = 0

function invalidatePending(clearPreview: boolean) {
  generation += 1
  loading.value = false
  if (clearPreview) {
    releasePreview(previewId)
    resetObjectUrl()
    showPdf.value = false
  }
}

async function loadBlob(download: boolean) {
  if (!props.attachment.downloadable || loading.value) return
  const current = ++generation
  loading.value = true
  failed.value = false
  try {
    const blob = await withPreviewSlot(async () => {
      if (current !== generation) throw new Error('preview cancelled')
      const ticket = await api.createMessageAttachmentTicket(props.messageId)
      return api.downloadPrivateBlob(ticket.data.ticket_url)
    })
    if (current !== generation) return
    resetObjectUrl()
    objectUrl.value = globalThis.URL.createObjectURL(blob)
    // Keeps at most eight previews alive; the oldest one is revoked and falls
    // back to the explicit "加载图片" control.
    retainPreview(previewId, () => {
      resetObjectUrl()
      showPdf.value = false
    })
    if (download && props.attachment.media_type === 'document') {
      const link = globalThis.document.createElement('a')
      link.href = objectUrl.value
      link.download = props.attachment.filename ?? 'attachment'
      link.click()
    }
  } catch {
    if (current === generation) failed.value = true
  } finally {
    if (current === generation) loading.value = false
  }
}

async function previewPdf() {
  if (!props.attachment.downloadable) return
  showPdf.value = true
  if (!objectUrl.value && !loading.value) await loadBlob(false)
}

function loadImagePreview() {
  void loadBlob(false)
}

let stopObserving: (() => void) | undefined

function observeImage() {
  const host = imageHost.value
  if (!host) return
  stopObserving?.()
  stopObserving = observeNearViewport(host, () => {
    if (
      objectUrl.value
      || loading.value
      || failed.value
      || !props.attachment.downloadable
    ) {
      return
    }
    void loadBlob(false)
  })
}

watch(
  () => props.attachment.downloadable,
  downloadable => {
    if (!downloadable) invalidatePending(true)
  },
)

onMounted(() => {
  if (
    props.attachment.status === 'ready'
    && props.attachment.media_type === 'image'
  ) {
    observeImage()
  }
})

onBeforeUnmount(() => {
  stopObserving?.()
  invalidatePending(true)
})
</script>

<template>
  <div class="message-attachment">
    <el-alert
      v-if="statusText"
      type="info"
      :title="statusText"
      :closable="false"
      show-icon
    />
    <el-alert
      v-if="failed"
      type="error"
      title="附件读取失败"
      :closable="false"
      show-icon
    />
    <div v-if="isImage" ref="imageHost" class="message-attachment-image">
      <img
        v-if="objectUrl"
        :src="objectUrl"
        :alt="attachment.filename ?? '图片消息'"
        loading="lazy"
        decoding="async"
      />
      <small v-else-if="loading" class="message-attachment-hint">图片加载中…</small>
      <el-button
        v-else-if="attachment.status === 'ready' && attachment.downloadable"
        @click="loadImagePreview"
      >
        {{ failed ? '重试加载图片' : '加载图片' }}
      </el-button>
    </div>
    <template v-if="isPdf && attachment.downloadable">
      <div class="message-attachment-actions">
        <el-button :loading="loading" @click="previewPdf">预览 PDF</el-button>
        <el-button :loading="loading" @click="loadBlob(true)">
          下载 {{ attachment.filename ?? '文档' }}
        </el-button>
      </div>
      <iframe
        v-if="showPdf && objectUrl"
        :src="objectUrl"
        sandbox=""
        title="PDF 预览"
        class="message-attachment-pdf"
      />
      <small v-if="showPdf && objectUrl" class="message-attachment-hint">
        若浏览器未显示预览，请使用下载按钮。
      </small>
    </template>
    <el-button
      v-else-if="attachment.media_type === 'document' && attachment.downloadable"
      :loading="loading"
      @click="loadBlob(true)"
    >
      下载 {{ attachment.filename ?? '文档' }}
    </el-button>
    <small v-if="sizeText">{{ sizeText }}</small>
    <small v-if="attachment.error_code && attachment.status === 'failed'">
      {{ attachment.error_code }}
    </small>
  </div>
</template>

<style scoped>
.message-attachment-image {
  max-width: 100%;
}

.message-attachment img {
  display: block;
  width: auto;
  height: auto;
  max-width: 100%;
  max-height: 360px;
  object-fit: contain;
  border-radius: 8px;
  background: #f2f4f7;
}

.message-attachment-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 4px;
}

.message-attachment-hint {
  display: block;
  margin-top: 4px;
  color: #667085;
}

.message-attachment-pdf {
  width: 100%;
  height: 480px;
  margin-top: 8px;
  border: 1px solid #e4e7ec;
  border-radius: 8px;
  background: #ffffff;
}
</style>
