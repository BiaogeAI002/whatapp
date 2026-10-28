<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ApiError,
  api,
  type AnnouncementOrganizationView,
  type AnnouncementView,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const rows = ref<AnnouncementView[]>([])
const organizations = ref<AnnouncementOrganizationView[]>([])
const loading = ref(false)
const submitting = ref(false)
const error = ref('')
const query = ref('')
const publishedFilter = ref('')
const dialogOpen = ref(false)
const editing = ref<AnnouncementView>()
const form = reactive({
  title: '',
  body: '',
  organizationIds: [] as string[],
  expiresAt: '',
})

const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canWrite = computed(() => permissions.value.has('announcements.write'))

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '公告操作失败'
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

function expired(row: AnnouncementView) {
  return Boolean(
    row.published &&
      row.expires_at &&
      new Date(row.expires_at).getTime() <= Date.now(),
  )
}

function statusLabel(row: AnnouncementView) {
  if (!row.published) return '草稿/已停用'
  return expired(row) ? '已到期' : '已发布'
}

function statusType(row: AnnouncementView) {
  if (!row.published) return 'info'
  return expired(row) ? 'warning' : 'success'
}

function organizationLabels(row: AnnouncementView) {
  return row.organizations.map(item => item.name).join('、')
}

function resetForm() {
  form.title = ''
  form.body = ''
  form.organizationIds = []
  form.expiresAt = ''
}

function openCreate() {
  editing.value = undefined
  resetForm()
  dialogOpen.value = true
}

function openEdit(row: AnnouncementView) {
  editing.value = row
  form.title = row.title
  form.body = row.body
  form.organizationIds = row.organizations.map(item => item.id)
  form.expiresAt = row.expires_at?.replace(/\.\d+Z$/, 'Z') ?? ''
  dialogOpen.value = true
}

function replaceRow(row: AnnouncementView) {
  rows.value = rows.value.map(item => (item.id === row.id ? row : item))
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    if (!permissions.value.has('announcements.read')) {
      throw new ApiError('FORBIDDEN', '缺少公告读取权限', 403)
    }
    const [listed, availableOrganizations] = await Promise.all([
      api.listAnnouncements({
        q: query.value.trim() || undefined,
        published:
          publishedFilter.value === ''
            ? undefined
            : publishedFilter.value === 'true',
        limit: 100,
      }),
      api.listAnnouncementOrganizations(),
    ])
    rows.value = listed.data
    organizations.value = availableOrganizations.data
  } catch (caught) {
    rows.value = []
    organizations.value = []
    error.value = describe(caught)
  } finally {
    loading.value = false
  }
}

async function save() {
  if (!form.title.trim() || !form.body.trim()) {
    error.value = '请填写公告标题和正文'
    return
  }
  if (!form.organizationIds.length) {
    error.value = '公告必须选择至少一个组织'
    return
  }
  submitting.value = true
  error.value = ''
  try {
    const body = {
      title: form.title.trim(),
      body: form.body.trim(),
      organization_ids: form.organizationIds,
      expires_at: form.expiresAt || null,
    } as const
    if (editing.value) {
      const updated = await api.updateAnnouncement(
        editing.value.id,
        body,
        editing.value.version,
      )
      replaceRow(updated.data)
      ElMessage.success('公告已更新')
    } else {
      const created = await api.createAnnouncement(
        body,
        newIdempotencyKey(),
      )
      rows.value = [created.data, ...rows.value]
      ElMessage.success('公告草稿已创建')
    }
    dialogOpen.value = false
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    submitting.value = false
  }
}

async function publish(row: AnnouncementView) {
  error.value = ''
  try {
    const updated = await api.updateAnnouncement(
      row.id,
      { published: true },
      row.version,
    )
    replaceRow(updated.data)
    ElMessage.success('公告已发布')
  } catch (caught) {
    error.value = describe(caught)
  }
}

async function stop(row: AnnouncementView) {
  try {
    await ElMessageBox.confirm(
      `停用后“${row.title}”保留历史记录，但不再处于发布状态。`,
      '停用公告',
      { type: 'warning' },
    )
  } catch {
    return
  }
  error.value = ''
  try {
    await api.stopAnnouncement(row.id, row.version)
    replaceRow({
      ...row,
      published: false,
      version: row.version + 1,
    })
    ElMessage.success('公告已停用')
  } catch (caught) {
    error.value = describe(caught)
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <section class="workspace-page announcements-page">
    <div class="page-heading">
      <div>
        <h1>公告</h1>
        <p>公告只发布到明确选择的同租户组织；空范围不会解释为全租户。</p>
      </div>
      <el-tag type="success" effect="plain">F20.03-A · connected</el-tag>
    </div>

    <el-alert
      title="正文按安全纯文本展示，不执行 HTML；本页不提供平台全局公告。"
      type="info"
      :closable="false"
      show-icon
    />
    <el-alert
      v-if="error"
      class="announcement-error"
      type="error"
      :title="error"
      :closable="false"
      show-icon
    />

    <el-card shadow="never" class="content-toolbar">
      <div class="content-filters">
        <el-input
          v-model="query"
          aria-label="搜索公告"
          placeholder="搜索标题或正文"
          clearable
          maxlength="100"
          @clear="load"
          @keyup.enter="load"
        />
        <el-select v-model="publishedFilter" aria-label="公告发布状态" @change="load">
          <el-option label="全部状态" value="" />
          <el-option label="已发布" value="true" />
          <el-option label="草稿/已停用" value="false" />
        </el-select>
        <el-button @click="query = ''; publishedFilter = ''; load()">重置</el-button>
        <el-button @click="load">刷新</el-button>
        <el-button v-if="canWrite" type="primary" @click="openCreate">新建公告</el-button>
      </div>
    </el-card>

    <el-skeleton v-if="loading" :rows="8" animated />
    <el-empty v-else-if="!rows.length" description="当前范围没有公告" />
    <div v-else class="announcement-grid">
      <el-card
        v-for="item in rows"
        :key="item.id"
        shadow="never"
        class="announcement-card"
      >
        <template #header>
          <div class="announcement-heading">
            <div>
              <el-tag :type="statusType(item)" effect="plain">
                {{ statusLabel(item) }}
              </el-tag>
              <h2>{{ item.title }}</h2>
            </div>
            <span>v{{ item.version }}</span>
          </div>
        </template>
        <p class="announcement-body">{{ item.body }}</p>
        <dl>
          <dt>组织范围</dt>
          <dd>{{ organizationLabels(item) }}</dd>
          <dt>到期时间</dt>
          <dd>{{ item.expires_at || '长期有效' }}</dd>
        </dl>
        <div v-if="canWrite" class="announcement-actions">
          <el-button @click="openEdit(item)">编辑</el-button>
          <el-button
            v-if="!item.published"
            type="primary"
            @click="publish(item)"
          >
            发布
          </el-button>
          <el-button
            v-else
            type="warning"
            plain
            @click="stop(item)"
          >
            停用
          </el-button>
        </div>
      </el-card>
    </div>

    <el-dialog
      v-model="dialogOpen"
      :title="editing ? '编辑公告' : '新建公告草稿'"
      width="min(680px, 94vw)"
      destroy-on-close
    >
      <el-form label-position="top" @submit.prevent="save">
        <el-form-item label="标题" required>
          <el-input
            v-model="form.title"
            aria-label="公告标题"
            maxlength="120"
            show-word-limit
          />
        </el-form-item>
        <el-form-item label="安全纯文本正文" required>
          <el-input
            v-model="form.body"
            aria-label="公告正文"
            type="textarea"
            :rows="6"
            maxlength="20000"
            show-word-limit
          />
        </el-form-item>
        <el-form-item label="公告组织范围" required>
          <el-select
            v-model="form.organizationIds"
            aria-label="公告组织范围"
            data-testid="announcement-organization-ids"
            multiple
            collapse-tags
            style="width: 100%"
          >
            <el-option
              v-for="organization in organizations"
              :key="organization.id"
              :label="`${organization.name}${organization.enabled ? '' : '（已停用）'}`"
              :value="organization.id"
              :disabled="!organization.enabled"
            />
          </el-select>
          <small>必须至少选择一个启用组织；不提供“空值代表全部”行为。</small>
        </el-form-item>
        <el-form-item label="到期时间">
          <el-date-picker
            v-model="form.expiresAt"
            type="datetime"
            value-format="YYYY-MM-DDTHH:mm:ss[Z]"
            placeholder="可留空"
            style="width: 100%"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="save">
          保存草稿
        </el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.announcement-error {
  margin: 1rem 0;
}

.announcement-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 420px), 1fr));
  gap: 1rem;
}

.announcement-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 1rem;
}

.announcement-heading h2 {
  margin: 0.65rem 0 0;
}

.announcement-body {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  line-height: 1.75;
}

.announcement-card dl {
  display: grid;
  grid-template-columns: 5.5rem 1fr;
  gap: 0.45rem 1rem;
}

.announcement-card dt {
  color: var(--el-text-color-secondary);
}

.announcement-card dd {
  margin: 0;
}

.announcement-actions {
  display: flex;
  gap: 0.5rem;
  margin-top: 1rem;
}
</style>
