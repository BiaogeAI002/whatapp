<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ApiError,
  api,
  type QuickReplyView,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'

type ReplyScope = 'public' | 'organization'

const rows = ref<QuickReplyView[]>([])
const loading = ref(false)
const loadingMore = ref(false)
const submitting = ref(false)
const error = ref('')
const query = ref('')
const enabledFilter = ref('')
const nextCursor = ref<string | null>(null)
const dialogOpen = ref(false)
const editing = ref<QuickReplyView>()
const form = reactive({
  title: '',
  category: '',
  body: '',
  enabled: true,
  scope: 'public' as ReplyScope,
})

const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canWrite = computed(() => permissions.value.has('quick_replies.write'))
const organizationId = computed(() => {
  const member = authStore.session?.member as { organization_id?: string | null } | undefined
  return member?.organization_id ?? undefined
})

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '话术操作失败'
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

function scopeLabel(value: string | null) {
  return value ? '本组织' : '租户公共'
}

async function load(reset = true) {
  loading.value = reset
  loadingMore.value = !reset
  error.value = ''
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    if (!permissions.value.has('quick_replies.read')) {
      throw new ApiError('FORBIDDEN', '缺少话术读取权限', 403)
    }
    const request = {
      q: query.value.trim() || undefined,
      enabled:
        enabledFilter.value === ''
          ? undefined
          : enabledFilter.value === 'true',
      limit: 100,
      ...(!reset && nextCursor.value ? { cursor: nextCursor.value } : {}),
    }
    const result = await api.listQuickReplies(request)
    rows.value = reset ? result.data : [...rows.value, ...result.data]
    nextCursor.value = result.page.next_cursor ?? null
  } catch (caught) {
    if (reset) rows.value = []
    error.value = describe(caught)
  } finally {
    loading.value = false
    loadingMore.value = false
  }
}

function resetForm() {
  form.title = ''
  form.category = ''
  form.body = ''
  form.enabled = true
  form.scope = 'public'
}

function openCreate() {
  editing.value = undefined
  resetForm()
  dialogOpen.value = true
}

function openEdit(row: QuickReplyView) {
  editing.value = row
  form.title = row.title
  form.category = row.category ?? ''
  form.body = row.body
  form.enabled = row.enabled
  form.scope = row.organization_id ? 'organization' : 'public'
  dialogOpen.value = true
}

async function save() {
  if (!form.title.trim() || !form.body.trim()) {
    error.value = '请填写话术标题和正文'
    return
  }
  if (form.scope === 'organization' && !organizationId.value) {
    error.value = '当前成员没有组织，不能创建组织专属话术'
    return
  }
  submitting.value = true
  error.value = ''
  try {
    const body = {
      title: form.title.trim(),
      category: form.category.trim() || null,
      body: form.body.trim(),
      enabled: form.enabled,
    }
    if (editing.value) {
      await api.updateQuickReply(
        editing.value.id,
        body,
        editing.value.version,
      )
      ElMessage.success('话术已更新')
    } else {
      await api.createQuickReply(
        {
          ...body,
          organization_id:
            form.scope === 'organization' ? organizationId.value : null,
        },
        newIdempotencyKey(),
      )
      ElMessage.success('话术已创建')
    }
    dialogOpen.value = false
    await load()
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    submitting.value = false
  }
}

async function disable(row: QuickReplyView) {
  try {
    await ElMessageBox.confirm(
      `停用后“${row.title}”不再出现在会话话术选择中。`,
      '停用话术',
      { type: 'warning' },
    )
  } catch {
    return
  }
  error.value = ''
  try {
    await api.disableQuickReply(row.id, row.version)
    ElMessage.success('话术已停用')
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
  <section class="workspace-page">
    <div class="page-heading">
      <div>
        <h1>话术库</h1>
        <p>管理租户公共或本组织话术；选择话术只会插入草稿，不会自动发送。</p>
      </div>
      <el-tag type="success" effect="plain">F07.02 · connected</el-tag>
    </div>

    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon />

    <el-card shadow="never" class="query-card">
      <div class="resource-toolbar">
        <el-input
          v-model="query"
          aria-label="搜索话术"
          placeholder="搜索标题或分类"
          clearable
          maxlength="100"
          @clear="load"
          @keyup.enter="load"
        />
        <el-select v-model="enabledFilter" aria-label="话术状态" @change="load">
          <el-option label="全部状态" value="" />
          <el-option label="启用" value="true" />
          <el-option label="已停用" value="false" />
        </el-select>
        <el-button @click="query = ''; enabledFilter = ''; load()">重置</el-button>
        <el-button v-if="canWrite" type="primary" @click="openCreate">新建话术</el-button>
      </div>
    </el-card>

    <el-card shadow="never">
      <el-skeleton v-if="loading" :rows="5" animated />
      <el-empty v-else-if="!rows.length" description="当前范围没有话术" />
      <el-table v-else :data="rows" stripe>
        <el-table-column prop="title" label="标题" min-width="140" />
        <el-table-column prop="category" label="分类" min-width="100" />
        <el-table-column label="范围" min-width="110">
          <template #default="{ row }">{{ scopeLabel(row.organization_id) }}</template>
        </el-table-column>
        <el-table-column prop="body" label="正文" min-width="260" show-overflow-tooltip />
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.enabled ? 'success' : 'info'" effect="plain">
              {{ row.enabled ? '启用' : '已停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="version" label="版本" width="80" />
        <el-table-column v-if="canWrite" label="操作" width="150" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button
              v-if="row.enabled"
              link
              type="danger"
              @click="disable(row)"
            >
              停用
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="nextCursor" class="quick-reply-load-more">
        <el-button :loading="loadingMore" @click="load(false)">
          加载更多话术
        </el-button>
      </div>
    </el-card>

    <el-dialog
      v-model="dialogOpen"
      :title="editing ? '编辑话术' : '新建话术'"
      width="min(620px, 94vw)"
      destroy-on-close
    >
      <el-form label-position="top" @submit.prevent="save">
        <el-form-item label="标题" required>
          <el-input v-model="form.title" aria-label="话术标题" maxlength="80" />
        </el-form-item>
        <el-form-item label="分类">
          <el-input v-model="form.category" aria-label="话术分类" maxlength="40" />
        </el-form-item>
        <el-form-item label="正文" required>
          <el-input
            v-model="form.body"
            aria-label="话术正文"
            type="textarea"
            :rows="5"
            maxlength="4096"
            show-word-limit
          />
        </el-form-item>
        <el-form-item label="可见范围">
          <select
            v-model="form.scope"
            class="native-select"
            aria-label="话术范围"
            :disabled="Boolean(editing)"
          >
            <option value="public">租户公共</option>
            <option v-if="organizationId" value="organization">本组织</option>
          </select>
          <small v-if="editing">已创建话术的组织归属不可修改。</small>
        </el-form-item>
        <el-form-item label="状态">
          <el-switch v-model="form.enabled" active-text="启用" inactive-text="停用" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="save">保存话术</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.native-select {
  width: 100%;
  min-height: 32px;
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
  padding: 0 11px;
  background: var(--el-fill-color-blank);
}

.quick-reply-load-more {
  display: flex;
  justify-content: center;
  padding-top: 1rem;
}
</style>
