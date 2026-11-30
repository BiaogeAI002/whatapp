<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { ApiError, api, type MessageView } from '@wa/api-client'
import {
  TRANSLATION_PROVIDER_UNAVAILABLE,
  translationsAdapter,
  type TranslationView,
} from '@wa/api-client'
import type { TranslationsAdapter } from '@wa/api-client'

const props = defineProps<{ adapter?: TranslationsAdapter }>()
const adapter = computed<TranslationsAdapter>(() => props.adapter ?? translationsAdapter)

const TARGET_LOCALES = [
  { value: 'en', label: '英语' },
  { value: 'ja', label: '日语' },
  { value: 'es', label: '西班牙语' },
  { value: 'pt-BR', label: '葡萄牙语（巴西）' },
] as const

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

const messageId = ref('')
const targetLocale = ref<(typeof TARGET_LOCALES)[number]['value']>('en')
/** 发起翻译时选中的消息；await 之后要拿它比对，切换了就不落库。 */
const activeMessageId = ref('')
const sourceMessage = ref<MessageView>()
const translation = ref<TranslationView>()
const loading = ref(false)
const confirming = ref(false)
const error = ref('')

const pending = computed(
  () => translation.value?.status === 'pending' || translation.value?.status === 'running',
)
const failed = computed(() => translation.value?.status === 'failed')
const confirmed = computed(() => Boolean(translation.value?.confirmed_at))
const canConfirm = computed(
  () =>
    translation.value?.status === 'succeeded' &&
    Boolean(translation.value.translated_text) &&
    !confirmed.value,
)
/** 契约：translated_text 只在 succeeded 出现；其他状态即使响应带了也不展示。 */
const translatedText = computed(() =>
  translation.value?.status === 'succeeded' ? translation.value.translated_text ?? null : null,
)
const sourceText = computed(
  () =>
    sourceMessage.value?.body ??
    sourceMessage.value?.caption ??
    (sourceMessage.value ? '该消息没有可展示的正文（媒体或模板）' : ''),
)

function isCurrent(messageIdValue: string) {
  // 输入框被改成另一条消息时，旧请求的结果同样作废。
  return activeMessageId.value === messageIdValue && messageId.value.trim() === messageIdValue
}

function describe(caught: unknown) {
  if (caught instanceof ApiError) {
    if (caught.code === 'TRANSLATION_POLL_TIMEOUT') {
      return '本地轮询超时：超过 15 秒未到终态，请稍后重试；原文仍可读。'
    }
    if (caught.code === TRANSLATION_PROVIDER_UNAVAILABLE) {
      return '翻译未启用：当前未配置翻译供应商（DEC07），配置后重试；原文仍可读。'
    }
    return `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
      caught.traceId ? ` · trace_id=${caught.traceId}` : ''
    }`
  }
  return caught instanceof Error ? caught.message : '翻译请求失败，请重试。'
}

// 操作员改消息 ID 就清掉上一轮的展示与禁用态，避免旧状态卡住界面。
watch(messageId, next => {
  // 只处理「操作员把消息改成另一条」；发起翻译时的初始输入不能打断 loading。
  if (!activeMessageId.value || next.trim() === activeMessageId.value) return
  loading.value = false
  translation.value = undefined
  sourceMessage.value = undefined
  error.value = ''
})

function reset() {
  sourceMessage.value = undefined
  translation.value = undefined
  error.value = ''
}

async function translate() {
  const id = messageId.value.trim()
  // 36 位 UUID 在调 API 之前拦下，不发无意义请求。
  if (!UUID_PATTERN.test(id)) {
    error.value = '消息 ID 需为 36 位 UUID'
    return
  }
  if (!TARGET_LOCALES.some(item => item.value === targetLocale.value)) {
    error.value = '请选择受支持的目标语言'
    return
  }
  activeMessageId.value = id
  reset()
  loading.value = true
  try {
    // 原文来自消息本身；TranslationView 没有 source_text，不能从译文接口拿原文。
    const message = await api.getMessage(id)
    if (!isCurrent(id)) return
    sourceMessage.value = message.data
    const created = await adapter.value.create(id, {
      source_channel: 'whatsapp',
      target_locale: targetLocale.value,
    })
    if (!isCurrent(id)) return
    const settled = await adapter.value.poll(created.job_id, { isCurrent: () => isCurrent(id) })
    if (!isCurrent(id)) return
    translation.value = settled
  } catch (caught) {
    if (!isCurrent(id)) return
    error.value = describe(caught)
  } finally {
    // 陈旧只丢弃结果，不复位 loading 会把按钮永久禁用。
    loading.value = false
  }
}

async function confirmTranslation() {
  const current = translation.value
  if (!current || !canConfirm.value) return
  const id = activeMessageId.value
  confirming.value = true
  error.value = ''
  try {
    // 人工确认只标记译文可用；确认后仍是 succeeded，靠 confirmed_at 判断。
    const confirmedRecord = await adapter.value.confirm(current.job_id)
    if (!isCurrent(id)) return
    translation.value = confirmedRecord
    ElMessage.success('译文已确认可用；本页不会发送任何消息')
  } catch (caught) {
    if (!isCurrent(id)) return
    error.value = describe(caught)
  } finally {
    confirming.value = false
  }
}
</script>

<template>
  <section class="workspace-page translations-page">
    <div class="page-heading">
      <div>
        <h1>翻译任务</h1>
        <p>从会话消息发起翻译，译文与原文对照；人工确认只标记译文可用，不会自动发送。</p>
      </div>
      <el-tag effect="plain">F07.03 · API07 已接入</el-tag>
    </div>

    <el-form class="translation-form" label-width="96px" @submit.prevent>
      <el-form-item label="消息 ID">
        <el-input
          v-model="messageId"
          aria-label="消息 ID"
          maxlength="36"
          show-word-limit
          placeholder="36 位 UUID"
          style="width: 360px"
        />
      </el-form-item>
      <el-form-item label="目标语言">
        <el-select v-model="targetLocale" aria-label="目标语言" style="width: 200px">
          <el-option v-for="item in TARGET_LOCALES" :key="item.value" :label="item.label" :value="item.value" />
        </el-select>
      </el-form-item>
      <el-form-item>
        <el-button type="primary" :loading="loading" :disabled="loading" @click="translate">翻译</el-button>
      </el-form-item>
    </el-form>

    <el-skeleton v-if="loading" class="translation-loading" :rows="3" animated aria-label="翻译中" />

    <el-alert v-if="error" class="translation-error" type="error" :title="error" :closable="false" show-icon />

    <div v-if="sourceMessage || translation" class="translation-result">
      <div class="translation-status">
        <el-tag v-if="translation" :type="failed ? 'danger' : confirmed ? 'success' : 'warning'" effect="plain">
          {{ confirmed ? '已确认' : failed ? '翻译失败' : translation.status === 'succeeded' ? '待人工确认' : '翻译中' }}
        </el-tag>
        <span v-if="translation">目标语言 {{ translation.target_locale }} · 供应商 {{ translation.provider || '未配置' }}</span>
      </div>

      <el-alert
        v-if="translation?.status === 'failed'"
        class="translation-failed"
        type="warning"
        :closable="false"
        show-icon
        :title="`翻译失败（${translation.error_code || 'UNKNOWN'}）：原文仍可读，可稍后重试`"
      />

      <div class="translation-compare">
        <article>
          <h2>原文</h2>
          <p class="translation-source">{{ sourceText }}</p>
        </article>
        <article>
          <h2>译文</h2>
          <p v-if="pending" class="translation-pending">翻译中，请稍候…</p>
          <p v-else-if="translatedText" class="translation-target">{{ translatedText }}</p>
          <p v-else class="translation-target">暂无译文</p>
        </article>
      </div>

      <div v-if="canConfirm" class="translation-actions">
        <el-button type="primary" size="small" :loading="confirming" @click="confirmTranslation">确认译文可用</el-button>
        <span>确认只标记译文可用，不会发送；发送请在会话页人工操作。</span>
      </div>
      <p v-else-if="confirmed" class="translation-confirmed">
        已于 {{ translation?.confirmed_at }} 确认可用；本页不发送任何消息。
      </p>
    </div>

    <el-empty
      v-else-if="!loading && !error"
      class="translation-empty"
      description="输入消息 ID 发起翻译"
    />
  </section>
</template>

<style scoped>
.translation-form { margin: 16px 0; }
.translation-status { display: flex; gap: 12px; align-items: center; color: var(--el-text-color-secondary); margin-bottom: 12px; }
.translation-compare { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.translation-compare article { border: 1px solid var(--el-border-color); border-radius: 8px; padding: 12px; }
.translation-compare h2 { font-size: 13px; color: var(--el-text-color-secondary); margin: 0 0 8px; }
.translation-compare p { margin: 0; white-space: pre-wrap; }
.translation-actions { display: flex; gap: 12px; align-items: center; margin-top: 12px; color: var(--el-text-color-secondary); }
.translation-confirmed { color: var(--el-text-color-secondary); margin-top: 12px; }
</style>
