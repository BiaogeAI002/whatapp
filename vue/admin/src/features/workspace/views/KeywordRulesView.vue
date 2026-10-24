<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ApiError, api, type KeywordRuleView } from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const rows = ref<KeywordRuleView[]>([])
const loading = ref(false)
const loadingMore = ref(false)
const submitting = ref(false)
const error = ref('')
const query = ref('')
const enabledFilter = ref('')
const nextCursor = ref<string | null>(null)
const dialogOpen = ref(false)
const editing = ref<KeywordRuleView>()
const form = reactive({
  phrase: '',
  mode: 'contains' as 'exact' | 'contains',
  enabled: true,
})

const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canWrite = computed(() => permissions.value.has('keyword_rules.write'))

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '关键词规则操作失败'
}

function newIdempotencyKey() {
  if (
    typeof globalThis.crypto !== 'undefined' &&
    typeof globalThis.crypto.randomUUID === 'function'
  ) {
    return globalThis.crypto.randomUUID()
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, character => {
    const value = Math.floor(Math.random() * 16)
    return (character === 'x' ? value : (value & 0x3) | 0x8).toString(16)
  })
}

function modeLabel(mode: 'exact' | 'contains') {
  return mode === 'exact' ? '精确' : '包含'
}

async function load(reset = true) {
  loading.value = reset
  loadingMore.value = !reset
  error.value = ''
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    if (!permissions.value.has('keyword_rules.read')) {
      throw new ApiError('FORBIDDEN', '缺少关键词规则读取权限', 403)
    }
    const result = await api.listKeywordRules({
      q: query.value.trim() || undefined,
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

function openCreate() {
  editing.value = undefined
  form.phrase = ''
  form.mode = 'contains'
  form.enabled = true
  dialogOpen.value = true
}

function openEdit(row: KeywordRuleView) {
  editing.value = row
  form.phrase = row.phrase
  form.mode = row.mode
  form.enabled = row.enabled
  dialogOpen.value = true
}

async function save() {
  if (!form.phrase.trim()) {
    error.value = '请填写关键词短语'
    return
  }
  submitting.value = true
  error.value = ''
  try {
    const body = {
      phrase: form.phrase.trim(),
      mode: form.mode,
      enabled: form.enabled,
    }
    if (editing.value) {
      await api.updateKeywordRule(editing.value.id, body, editing.value.version)
      ElMessage.success('关键词规则已更新')
    } else {
      await api.createKeywordRule(body, newIdempotencyKey())
      ElMessage.success('关键词规则已创建')
    }
    dialogOpen.value = false
    await load()
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    submitting.value = false
  }
}

async function disable(row: KeywordRuleView) {
  try {
    await ElMessageBox.confirm(
      `停用“${row.phrase}”后，新消息和历史补扫都不会再产生该规则命中。`,
      '停用关键词规则',
      { type: 'warning' },
    )
  } catch {
    return
  }
  error.value = ''
  try {
    await api.disableKeywordRule(row.id, row.version)
    ElMessage.success('关键词规则已停用')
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
        <h1>关键词规则</h1>
        <p>按当前启用规则匹配双方文本消息；短语或匹配方式变更会生成不可变规则版本。</p>
      </div>
      <el-tag type="success" effect="plain">F09 · connected</el-tag>
    </div>

    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon />

    <el-card shadow="never" class="query-card">
      <div class="resource-toolbar">
        <el-input
          v-model="query"
          aria-label="搜索关键词规则"
          placeholder="搜索关键词短语"
          clearable
          maxlength="200"
          @clear="load"
          @keyup.enter="load"
        />
        <el-select v-model="enabledFilter" aria-label="关键词规则状态" @change="load">
          <el-option label="全部状态" value="" />
          <el-option label="启用" value="true" />
          <el-option label="已停用" value="false" />
        </el-select>
        <el-button @click="query = ''; enabledFilter = ''; load()">重置</el-button>
        <el-button v-if="canWrite" type="primary" @click="openCreate">新建规则</el-button>
      </div>
    </el-card>

    <el-card shadow="never">
      <el-skeleton v-if="loading" :rows="5" animated />
      <el-empty v-else-if="!rows.length" description="当前没有关键词规则" />
      <el-table v-else :data="rows" stripe>
        <el-table-column prop="phrase" label="短语" min-width="180" />
        <el-table-column label="匹配方式" width="110">
          <template #default="{ row }">{{ modeLabel(row.mode) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.enabled ? 'success' : 'info'" effect="plain">
              {{ row.enabled ? '启用' : '已停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="rule_version" label="规则版本" width="100" />
        <el-table-column prop="version" label="资源版本" width="100" />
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
        <el-button :loading="loadingMore" @click="load(false)">加载更多规则</el-button>
      </div>
    </el-card>

    <el-dialog v-model="dialogOpen" :title="editing ? '编辑关键词规则' : '新建关键词规则'" width="520px">
      <el-form label-position="top" @submit.prevent="save">
        <el-form-item label="关键词短语" required>
          <el-input
            v-model="form.phrase"
            aria-label="关键词短语"
            maxlength="200"
            show-word-limit
          />
        </el-form-item>
        <el-form-item label="匹配模式" required>
          <el-select v-model="form.mode" aria-label="匹配模式">
            <el-option label="包含正文中的短语" value="contains" />
            <el-option label="与完整正文完全相同" value="exact" />
          </el-select>
        </el-form-item>
        <el-form-item label="启用状态">
          <el-switch v-model="form.enabled" aria-label="启用关键词规则" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="save">保存规则</el-button>
      </template>
    </el-dialog>
  </section>
</template>
