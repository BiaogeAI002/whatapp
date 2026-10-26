<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { ApiError, api, type ContactView } from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const rows = ref<ContactView[]>([])
const loading = ref(false)
const loadingMore = ref(false)
const submitting = ref(false)
const error = ref('')
const query = ref('')
const tagFilter = ref('')
const nextCursor = ref<string | null>(null)
const dialogOpen = ref(false)
const editing = ref<ContactView>()
const form = reactive({
  phone: '',
  defaultRegion: 'CN',
  displayName: '',
  source: 'manual',
  tags: '',
})

const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canRead = computed(() => permissions.value.has('contacts.read'))
const canWrite = computed(() => permissions.value.has('contacts.write'))
const canReadPii = computed(() => permissions.value.has('contacts.pii.read'))

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '联系人操作失败'
}

function tagsFrom(value: string) {
  return value
    .split(/[,，\n]/)
    .map(item => item.trim())
    .filter((item, index, all) => item && all.indexOf(item) === index)
}

function displayPhone(row: ContactView) {
  return row.phone || row.phone_masked || '未保存号码'
}

async function load(reset = true) {
  loading.value = reset
  loadingMore.value = !reset
  error.value = ''
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    if (!canRead.value) {
      throw new ApiError('FORBIDDEN', '缺少联系人读取权限', 403)
    }
    const result = await api.listContacts({
      q: query.value.trim() || undefined,
      tag: tagFilter.value.trim() || undefined,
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

function resetForm() {
  form.phone = ''
  form.defaultRegion = 'CN'
  form.displayName = ''
  form.source = 'manual'
  form.tags = ''
}

function openCreate() {
  editing.value = undefined
  resetForm()
  dialogOpen.value = true
}

function openEdit(row: ContactView) {
  editing.value = row
  form.phone = row.phone || row.phone_masked || ''
  form.defaultRegion = 'CN'
  form.displayName = row.display_name || ''
  form.source = row.source
  form.tags = row.tags.join(', ')
  dialogOpen.value = true
}

async function save() {
  error.value = ''
  if (editing.value) {
    submitting.value = true
    try {
      await api.updateContact(
        editing.value.id,
        {
          display_name: form.displayName.trim() || null,
          tags: tagsFrom(form.tags),
        },
        editing.value.version,
      )
      ElMessage.success('联系人已更新')
      dialogOpen.value = false
      await load()
    } catch (caught) {
      error.value = describe(caught)
    } finally {
      submitting.value = false
    }
    return
  }

  if (!form.phone.trim() || !form.source.trim()) {
    error.value = '请填写联系人号码和来源'
    return
  }
  submitting.value = true
  try {
    await api.createContact({
      phone: form.phone.trim(),
      default_region: form.defaultRegion.trim() || null,
      display_name: form.displayName.trim() || null,
      source: form.source.trim(),
      tags: tagsFrom(form.tags),
    })
    ElMessage.success('联系人已保存；重复号码返回既有联系人')
    dialogOpen.value = false
    await load()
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
  <section class="workspace-page contacts-page">
    <div class="page-heading">
      <div>
        <h1>联系人</h1>
        <p>号码按权限脱敏展示；号码格式有效仅表示可用于联系，不代表 WhatsApp 账号已注册。</p>
      </div>
      <el-tag type="success" effect="plain">F10-A · connected</el-tag>
    </div>

    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon />

    <el-card shadow="never" class="query-card">
      <div class="resource-toolbar">
        <el-input
          v-model="query"
          aria-label="搜索联系人"
          placeholder="搜索名称或来源"
          clearable
          maxlength="120"
          @clear="load"
          @keyup.enter="load"
        />
        <el-input
          v-model="tagFilter"
          aria-label="标签筛选"
          placeholder="按标签精确筛选"
          clearable
          maxlength="40"
          @clear="load"
          @keyup.enter="load"
        />
        <el-button @click="query = ''; tagFilter = ''; load()">重置</el-button>
        <el-button v-if="canWrite" type="primary" @click="openCreate">新建联系人</el-button>
      </div>
      <p class="permission-note">
        {{ canReadPii ? '当前成员可读取完整号码。' : '当前成员只能读取脱敏号码。' }}
      </p>
    </el-card>

    <el-card shadow="never">
      <el-skeleton v-if="loading" :rows="5" animated />
      <el-empty v-else-if="!rows.length" description="当前筛选下没有联系人" />
      <el-table v-else :data="rows" stripe>
        <el-table-column prop="display_name" label="名称" min-width="140">
          <template #default="{ row }">{{ row.display_name || '未命名' }}</template>
        </el-table-column>
        <el-table-column label="号码" min-width="170">
          <template #default="{ row }">{{ displayPhone(row) }}</template>
        </el-table-column>
        <el-table-column label="标签" min-width="190">
          <template #default="{ row }">
            <el-tag
              v-for="tag in row.tags"
              :key="tag"
              size="small"
              effect="plain"
              class="contact-tag"
            >
              {{ tag }}
            </el-tag>
            <span v-if="!row.tags.length">—</span>
          </template>
        </el-table-column>
        <el-table-column prop="source" label="来源" min-width="120" />
        <el-table-column label="发送资格" width="110">
          <template #default="{ row }">
            <el-tag :type="row.suppressed ? 'danger' : 'success'" effect="plain">
              {{ row.suppressed ? '已屏蔽' : '未屏蔽' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="version" label="版本" width="80" />
        <el-table-column v-if="canWrite" label="操作" width="90" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="nextCursor" class="load-more">
        <el-button :loading="loadingMore" @click="load(false)">加载更多联系人</el-button>
      </div>
    </el-card>

    <el-dialog
      v-model="dialogOpen"
      :title="editing ? '编辑联系人' : '新建联系人'"
      width="min(620px, 94vw)"
      destroy-on-close
    >
      <el-form label-position="top" @submit.prevent="save">
        <el-form-item label="联系号码" :required="!editing">
          <el-input
            v-model="form.phone"
            aria-label="联系人号码"
            maxlength="32"
            :disabled="Boolean(editing)"
          />
          <small v-if="editing">号码和来源不可直接修改，避免绕过同意与身份关联。</small>
        </el-form-item>
        <el-form-item v-if="!editing" label="默认地区">
          <el-input
            v-model="form.defaultRegion"
            aria-label="默认地区"
            maxlength="2"
            placeholder="例如 CN；国际格式可留空"
          />
        </el-form-item>
        <el-form-item label="显示名称">
          <el-input v-model="form.displayName" aria-label="联系人名称" maxlength="80" />
        </el-form-item>
        <el-form-item v-if="!editing" label="来源" required>
          <el-input v-model="form.source" aria-label="联系人来源" maxlength="80" />
        </el-form-item>
        <el-form-item label="标签">
          <el-input
            v-model="form.tags"
            aria-label="联系人标签"
            maxlength="400"
            placeholder="用逗号分隔，最多 20 个"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="save">保存联系人</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.contacts-page :deep(.el-table__cell) {
  vertical-align: top;
}

.contact-tag {
  margin: 0 6px 6px 0;
}

.permission-note {
  margin: 10px 0 0;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.load-more {
  display: flex;
  justify-content: center;
  margin-top: 16px;
}

small {
  color: var(--el-text-color-secondary);
}
</style>
