<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  ApiError,
  api,
  type CampaignValidationView,
  type CampaignView,
  type MessageTemplateView,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const templates = ref<MessageTemplateView[]>([])
const campaigns = ref<CampaignView[]>([])
const validation = ref<CampaignValidationView | null>(null)
const loading = ref(false)
const error = ref('')
const syncing = ref(false)
const submitting = ref(false)
const draftOpen = ref(false)
const selectedTemplateId = ref('')
const form = reactive({ name: '', tags: '' })

const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canEdit = computed(() => permissions.value.has('campaigns.edit'))
const canSync = computed(() => permissions.value.has('message_templates.sync'))
const approvedTemplates = computed(() =>
  templates.value.filter(template => template.approval === 'approved'),
)
const selectedTemplate = computed(() =>
  approvedTemplates.value.find(template => template.id === selectedTemplateId.value),
)

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '活动操作失败'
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

function variableBindings(template: MessageTemplateView) {
  const schema = template.body_schema ?? {}
  const variables =
    schema && typeof schema === 'object' && 'variables' in schema
      ? (schema.variables as Record<string, unknown>)
      : {}
  return Object.fromEntries(
    Object.keys(variables).map(key => [
      key,
      {
        source: `recipient.variables.${key}` as
          | 'recipient.display_name'
          | 'recipient.phone_masked'
          | `recipient.variables.${string}`,
      },
    ]),
  )
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    if (!permissions.value.has('message_templates.read')) {
      throw new ApiError('FORBIDDEN', '缺少模板读取权限', 403)
    }
    if (!permissions.value.has('campaigns.read')) {
      throw new ApiError('FORBIDDEN', '缺少活动读取权限', 403)
    }
    const [templatePage, campaignPage] = await Promise.all([
      api.listMessageTemplates({ limit: 100 }),
      api.listCampaigns({ limit: 100 }),
    ])
    templates.value = templatePage.data
    campaigns.value = campaignPage.data
    if (!selectedTemplateId.value && approvedTemplates.value.length) {
      selectedTemplateId.value = approvedTemplates.value[0]?.id ?? ''
    }
  } catch (caught) {
    templates.value = []
    campaigns.value = []
    error.value = describe(caught)
  } finally {
    loading.value = false
  }
}

async function syncTemplates() {
  const connectionId = selectedTemplate.value?.connection_id
  if (!connectionId) {
    error.value = '请先选择一个模板连接'
    return
  }
  syncing.value = true
  error.value = ''
  try {
    const job = await api.syncMessageTemplates(
      connectionId,
      newIdempotencyKey(),
    )
    if (job.data.status === 'failed') {
      error.value = `${job.data.kind} · ${job.data.error_code ?? 'SYNC_FAILED'}`
    } else {
      ElMessage.info('模板同步已提交')
    }
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    syncing.value = false
  }
}

function openCreate() {
  if (!selectedTemplate.value) {
    error.value = '没有可用 approved 模板，不能创建活动'
    return
  }
  form.name = ''
  form.tags = ''
  validation.value = null
  draftOpen.value = true
}

async function saveDraft() {
  if (!selectedTemplate.value) return
  if (!form.name.trim()) {
    error.value = '请填写活动名称'
    return
  }
  submitting.value = true
  error.value = ''
  const tags = form.tags
    .split(',')
    .map(value => value.trim())
    .filter(Boolean)
  try {
    await api.createCampaign(
      {
        name: form.name.trim(),
        connection_id: selectedTemplate.value.connection_id,
        message_template_id: selectedTemplate.value.id,
        locale: selectedTemplate.value.locale,
        variable_bindings: variableBindings(selectedTemplate.value),
        recipient_filter: { tags },
      },
      newIdempotencyKey(),
    )
    ElMessage.success('活动草稿已保存')
    draftOpen.value = false
    await load()
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    submitting.value = false
  }
}

async function validateDraft(campaign: CampaignView) {
  submitting.value = true
  error.value = ''
  try {
    const job = await api.validateCampaign(
      campaign.id,
      campaign.version,
      newIdempotencyKey(),
    )
    const result = job.data.result_resource
    if (!result?.url || job.data.status !== 'succeeded') {
      ElMessage.info(`验证任务 ${job.data.status}`)
      return
    }
    const match = /\/campaigns\/([^/]+)\/validations\/([^/]+)$/.exec(
      result.url,
    )
    if (!match) return
    validation.value = (
      await api.getCampaignValidation(match[1] ?? '', match[2] ?? '')
    ).data
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <section class="workspace-page">
    <div class="page-heading">
      <div>
        <h1>营销活动</h1>
        <p>选择已审批模板、配置受众与逐人变量并执行预检；不排期、不发送。</p>
      </div>
      <el-tag type="warning" effect="plain">F11.01-A · draft/validate</el-tag>
    </div>

    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon />

    <el-card shadow="never">
      <div class="resource-toolbar">
        <el-select
          v-model="selectedTemplateId"
          aria-label="消息模板"
          placeholder="选择 approved 模板"
          data-test="template-select"
        >
          <el-option
            v-for="template in approvedTemplates"
            :key="template.id"
            :label="`${template.name} · ${template.locale}`"
            :value="template.id"
          />
        </el-select>
        <el-button
          v-if="canSync"
          data-test="sync-templates"
          :loading="syncing"
          @click="syncTemplates"
        >
          同步模板
        </el-button>
        <el-button
          v-if="canEdit"
          type="primary"
          data-test="new-campaign"
          :disabled="!selectedTemplate"
          @click="openCreate"
        >
          新建活动
        </el-button>
      </div>
      <el-empty
        v-if="!loading && !templates.length"
        description="没有可用模板；当前 provider templates 能力不支持。"
      />
    </el-card>

    <el-card shadow="never">
      <el-skeleton v-if="loading" :rows="4" animated />
      <el-empty v-else-if="!campaigns.length" description="没有活动草稿" />
      <el-table v-else :data="campaigns" stripe>
        <el-table-column prop="name" label="活动" min-width="160" />
        <el-table-column prop="status" label="状态" width="110" />
        <el-table-column prop="version" label="版本" width="80" />
        <el-table-column label="操作" width="140">
          <template #default="{ row }">
            <el-button
              link
              type="primary"
              data-test="validate-campaign"
              :disabled="row.status !== 'draft' || submitting"
              @click="validateDraft(row)"
            >
              预检
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-card v-if="validation" shadow="never">
      <template #header>最近预检结果</template>
      <el-descriptions :column="1" border>
        <el-descriptions-item label="eligible_count">
          {{ validation.eligible_count }}
        </el-descriptions-item>
        <el-descriptions-item label="suppressed_count">
          {{ validation.suppressed_count }}
        </el-descriptions-item>
        <el-descriptions-item label="errors">
          {{ validation.errors.length }}
        </el-descriptions-item>
      </el-descriptions>
    </el-card>

    <el-dialog v-model="draftOpen" title="新建活动草稿" width="min(520px, 94vw)">
      <el-form label-position="top">
        <el-form-item label="活动名称" required>
          <el-input v-model="form.name" aria-label="活动名称" maxlength="80" />
        </el-form-item>
        <el-form-item label="收件人标签">
          <el-input
            v-model="form.tags"
            aria-label="收件人标签"
            placeholder="多个标签用逗号分隔"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="draftOpen = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="saveDraft">
          保存活动
        </el-button>
      </template>
    </el-dialog>
  </section>
</template>
