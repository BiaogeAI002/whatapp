<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  ApiError,
  api,
  type DictionaryCategory,
  type DictionaryValueView,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const categories: { value: DictionaryCategory; label: string }[] = [
  { value: 'contact_source', label: '联系人来源' },
  { value: 'service_region', label: '服务地区' },
  { value: 'customer_tier', label: '客户等级' },
]

const rows = ref<DictionaryValueView[]>([])
const loading = ref(false)
const loadingMore = ref(false)
const submitting = ref(false)
const error = ref('')
const query = ref('')
const categoryFilter = ref<DictionaryCategory | ''>('')
const enabledFilter = ref('')
const nextCursor = ref<string | null>(null)
const dialogOpen = ref(false)
const editing = ref<DictionaryValueView>()
const form = reactive({
  category: 'contact_source' as DictionaryCategory,
  code: '',
  label: '',
  enabled: true,
})

const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canWrite = computed(() => permissions.value.has('dictionaries.write'))

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '字典操作失败'
}

function categoryLabel(value: DictionaryCategory) {
  return categories.find(item => item.value === value)?.label ?? value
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

function resetForm() {
  form.category = 'contact_source'
  form.code = ''
  form.label = ''
  form.enabled = true
}

function openCreate() {
  editing.value = undefined
  resetForm()
  dialogOpen.value = true
}

function openEdit(row: DictionaryValueView) {
  editing.value = row
  form.category = row.category
  form.code = row.code
  form.label = row.label
  form.enabled = row.enabled
  dialogOpen.value = true
}

function replaceRow(row: DictionaryValueView) {
  rows.value = rows.value.map(item => (item.id === row.id ? row : item))
}

async function load(reset = true) {
  loading.value = reset
  loadingMore.value = !reset
  error.value = ''
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    if (!permissions.value.has('dictionaries.read')) {
      throw new ApiError('FORBIDDEN', '缺少字典读取权限', 403)
    }
    const result = await api.listDictionaries({
      q: query.value.trim() || undefined,
      category: categoryFilter.value || undefined,
      enabled:
        enabledFilter.value === ''
          ? undefined
          : enabledFilter.value === 'true',
      limit: 100,
      ...(!reset && nextCursor.value ? { cursor: nextCursor.value } : {}),
    })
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

async function save() {
  if (!form.code.trim() || !form.label.trim()) {
    error.value = '请填写字典代码和标签'
    return
  }
  submitting.value = true
  error.value = ''
  try {
    if (editing.value) {
      const updated = await api.updateDictionaryValue(
        editing.value.id,
        { label: form.label.trim(), enabled: form.enabled },
        editing.value.version,
      )
      replaceRow(updated.data)
      ElMessage.success('字典值已更新')
    } else {
      const created = await api.createDictionaryValue(
        {
          category: form.category,
          code: form.code.trim(),
          label: form.label.trim(),
          enabled: form.enabled,
        },
        newIdempotencyKey(),
      )
      rows.value = [created.data, ...rows.value]
      ElMessage.success('字典值已创建')
    }
    dialogOpen.value = false
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    submitting.value = false
  }
}

async function toggle(row: DictionaryValueView, value: unknown) {
  error.value = ''
  try {
    const updated = await api.updateDictionaryValue(
      row.id,
      { label: row.label, enabled: Boolean(value) },
      row.version,
    )
    replaceRow(updated.data)
    ElMessage.success(updated.data.enabled ? '字典值已启用' : '字典值已停用')
  } catch (caught) {
    error.value = describe(caught)
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <section class="workspace-page dictionaries-page">
    <div class="page-heading">
      <div>
        <h1>字典</h1>
        <p>固定类别与不可变代码；停用只影响后续选择，不改写已有业务快照。</p>
      </div>
      <el-tag type="success" effect="plain">F20.03-B · connected</el-tag>
    </div>

    <el-alert
      title="字典不是权限表，也不提供引用计数。业务记录需要自行保存所选标签的历史快照。"
      type="info"
      :closable="false"
      show-icon
    />
    <el-alert
      v-if="error"
      class="dictionary-error"
      type="error"
      :title="error"
      :closable="false"
      show-icon
    />

    <el-card shadow="never" class="content-toolbar">
      <div class="dictionary-toolbar">
        <el-input
          v-model="query"
          aria-label="搜索字典"
          placeholder="搜索代码或标签"
          clearable
          maxlength="100"
          @clear="load()"
          @keyup.enter="load()"
        />
        <el-select
          v-model="categoryFilter"
          aria-label="字典类别筛选"
          placeholder="全部类别"
          clearable
          @change="load()"
        >
          <el-option
            v-for="item in categories"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
        <el-select
          v-model="enabledFilter"
          aria-label="字典启用状态筛选"
          placeholder="全部状态"
          clearable
          @change="load()"
        >
          <el-option label="启用" value="true" />
          <el-option label="停用" value="false" />
        </el-select>
        <el-button
          @click="query = ''; categoryFilter = ''; enabledFilter = ''; load()"
        >
          重置
        </el-button>
        <el-button v-if="canWrite" type="primary" @click="openCreate">
          新增字典值
        </el-button>
      </div>
    </el-card>

    <el-card shadow="never">
      <el-skeleton v-if="loading" :rows="6" animated />
      <el-empty v-else-if="!rows.length" description="当前范围没有字典值" />
      <el-table v-else :data="rows" stripe>
        <el-table-column label="类别" min-width="130">
          <template #default="{ row }">{{ categoryLabel(row.category) }}</template>
        </el-table-column>
        <el-table-column prop="code" label="不可变代码" min-width="160" />
        <el-table-column prop="label" label="显示标签" min-width="180" />
        <el-table-column label="启用" width="100">
          <template #default="{ row }">
            <el-switch
              :model-value="row.enabled"
              :aria-label="`${row.label}启用状态`"
              :disabled="!canWrite"
              @change="toggle(row, $event)"
            />
          </template>
        </el-table-column>
        <el-table-column prop="version" label="版本" width="80">
          <template #default="{ row }">v{{ row.version }}</template>
        </el-table-column>
        <el-table-column v-if="canWrite" label="操作" width="100">
          <template #default="{ row }">
            <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="nextCursor" class="dictionary-load-more">
        <el-button :loading="loadingMore" @click="load(false)">
          加载更多字典值
        </el-button>
      </div>
    </el-card>

    <el-dialog
      v-model="dialogOpen"
      :title="editing ? '编辑字典值' : '新增字典值'"
      width="min(540px, 94vw)"
      destroy-on-close
    >
      <el-form label-position="top" @submit.prevent="save">
        <el-form-item label="固定类别" required>
          <select
            v-model="form.category"
            class="native-select"
            aria-label="字典类别"
            :disabled="Boolean(editing)"
          >
            <option
              v-for="item in categories"
              :key="item.value"
              :value="item.value"
            >
              {{ item.label }}
            </option>
          </select>
        </el-form-item>
        <el-form-item label="不可变代码" required>
          <el-input
            v-model="form.code"
            aria-label="字典代码"
            :disabled="Boolean(editing)"
            maxlength="80"
          />
          <small>创建后不可修改；服务端统一转为小写，同一类别内唯一。</small>
        </el-form-item>
        <el-form-item label="显示标签" required>
          <el-input
            v-model="form.label"
            aria-label="字典标签"
            maxlength="120"
            show-word-limit
          />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="form.enabled" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="save">
          保存字典值
        </el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.dictionary-error {
  margin: 1rem 0;
}

.dictionary-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
}

.dictionary-toolbar > :first-child {
  min-width: min(100%, 260px);
  flex: 1;
}

.native-select {
  width: 100%;
  min-height: 32px;
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
  padding: 0 11px;
  background: var(--el-fill-color-blank);
}

.dictionary-load-more {
  display: flex;
  justify-content: center;
  padding-top: 1rem;
}
</style>
