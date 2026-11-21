<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  api,
  type MessageAttachmentView as AttachmentView,
} from '@wa/api-client'

const props = defineProps<{
  messageId: string
  attachment: AttachmentView
}>()

const objectUrl = ref('')
const loading = ref(false)
const failed = ref(false)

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

async function loadBlob() {
  if (!props.attachment.downloadable || loading.value) return
  loading.value = true
  failed.value = false
  try {
    const ticket = await api.createMessageAttachmentTicket(props.messageId)
    const blob = await api.downloadPrivateBlob(ticket.data.ticket_url)
    resetObjectUrl()
    objectUrl.value = globalThis.URL.createObjectURL(blob)
    if (props.attachment.media_type === 'document') {
      const link = globalThis.document.createElement('a')
      link.href = objectUrl.value
      link.download = props.attachment.filename ?? 'attachment'
      link.click()
    }
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  if (
    props.attachment.status === 'ready' &&
    props.attachment.media_type === 'image'
  ) {
    void loadBlob()
  }
})
onBeforeUnmount(resetObjectUrl)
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
    <img
      v-if="attachment.media_type === 'image' && objectUrl"
      :src="objectUrl"
      :alt="attachment.filename ?? '图片消息'"
    />
    <el-button
      v-if="attachment.media_type === 'document' && attachment.downloadable"
      :loading="loading"
      @click="loadBlob"
    >
      下载 {{ attachment.filename ?? '文档' }}
    </el-button>
    <small v-if="sizeText">{{ sizeText }}</small>
    <small v-if="attachment.error_code && attachment.status === 'failed'">
      {{ attachment.error_code }}
    </small>
  </div>
</template>
