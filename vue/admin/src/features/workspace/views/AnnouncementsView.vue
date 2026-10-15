<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { contentAdminDemo, type Announcement } from '../contentAdminDemo'

const store = contentAdminDemo
const referenceNow = '2026-10-15T12:00:00Z'
const query = ref('')
const state = ref<'data' | 'loading' | 'error' | 'empty'>('data')
const editing = ref(false)
const draft = reactive({ id: '', title: '', body: '', organizationIds: [] as string[], expiresAt: '', version: 0 })
const announcements = computed(() => state.value === 'empty' ? [] : store.announcements.filter(item => !query.value.trim() || `${item.title}${item.body}`.toLowerCase().includes(query.value.trim().toLowerCase())))

function openEditor(item?: Announcement) { Object.assign(draft, item ? { id: item.id, title: item.title, body: item.body, organizationIds: [...item.organizationIds], expiresAt: item.expiresAt, version: item.version } : { id: '', title: '', body: '', organizationIds: [], expiresAt: '', version: 0 }); editing.value = true }
function save() { try { if (draft.id) store.updateAnnouncement(draft.id, draft, draft.version); else store.createAnnouncement(draft); editing.value = false; ElMessage.success('已保存本地公告草稿') } catch (error) { ElMessage.warning(message(error)) } }
function publish(item: Announcement) { try { store.publishAnnouncement(item.id, item.version, referenceNow); ElMessage.success('已模拟发布到所选组织范围') } catch (error) { ElMessage.warning(message(error)) } }
function disable(item: Announcement) { try { store.disableAnnouncement(item.id, item.version); ElMessage.success('已停用本地公告') } catch (error) { ElMessage.warning(message(error)) } }
function organizationLabels(item: Announcement) { return item.organizationIds.map(id => store.organizations.find(org => org.id === id)?.label ?? id).join('、') }
function expired(item: Announcement) { return Boolean(item.expiresAt && new Date(item.expiresAt).getTime() <= new Date(referenceNow).getTime()) }
function statusLabel(item: Announcement) { return item.published ? (expired(item) ? '已到期' : '已发布') : '草稿' }
function statusType(item: Announcement) { return item.published && !expired(item) ? 'success' : item.published ? 'info' : 'warning' }
function message(error: unknown) { return error instanceof Error ? error.message : '操作失败' }
</script>

<template>
  <section class="workspace-page announcements-page">
    <div class="page-heading"><div><h1>公告</h1><p>公告只发布到明确选择的授权组织；空范围不会解释为全租户。</p></div><el-tag effect="plain">F20 · 前端演示</el-tag></div>
    <el-alert title="正文使用安全文本展示，不执行 HTML；普通租户页面不提供平台全局公告入口。" type="info" :closable="false" show-icon />
    <el-card shadow="never" class="content-toolbar"><div class="content-filters"><el-input v-model="query" aria-label="搜索公告" placeholder="搜索标题或正文" clearable /><el-button @click="query = ''">重置</el-button></div><div class="content-state-actions"><el-select v-model="state" aria-label="预览公告页面状态"><el-option label="示例数据" value="data" /><el-option label="空状态" value="empty" /><el-option label="加载状态" value="loading" /><el-option label="失败状态" value="error" /></el-select><el-button type="primary" @click="openEditor()">新建公告</el-button></div></el-card>
    <el-skeleton v-if="state === 'loading'" :rows="8" animated />
    <el-result v-else-if="state === 'error'" icon="error" title="公告列表读取失败（演示）" sub-title="真实重试和权限校验等待 API20。"><template #extra><el-button type="primary" @click="state = 'data'">重试</el-button></template></el-result>
    <el-empty v-else-if="!announcements.length" description="当前范围没有公告"><el-button @click="state = 'data'; query = ''">查看示例数据</el-button></el-empty>
    <div v-else class="announcement-grid"><el-card v-for="item in announcements" :key="item.id" shadow="never" class="announcement-card"><template #header><div class="announcement-heading"><div><el-tag :type="statusType(item)" effect="plain">{{ statusLabel(item) }}</el-tag><h2>{{ item.title }}</h2></div><span>v{{ item.version }}</span></div></template><p class="announcement-body">{{ item.body }}</p><dl><dt>组织范围</dt><dd>{{ organizationLabels(item) }}</dd><dt>有效期</dt><dd>{{ item.expiresAt || '长期有效，等待服务端时间判断' }}</dd><dt>更新时间</dt><dd>{{ item.updatedAt }}</dd></dl><div class="announcement-actions"><el-button @click="openEditor(item)">编辑</el-button><el-button v-if="!item.published" type="primary" @click="publish(item)">发布</el-button><el-button v-else type="warning" plain @click="disable(item)">停用</el-button></div></el-card></div>
    <el-dialog v-model="editing" :title="draft.id ? '编辑公告' : '新建公告草稿'" width="min(620px, 94vw)"><el-form label-position="top" @submit.prevent="save"><el-form-item label="标题" required><el-input v-model="draft.title" maxlength="120" show-word-limit /></el-form-item><el-form-item label="安全文本正文" required><el-input v-model="draft.body" type="textarea" :rows="5" maxlength="20000" show-word-limit /></el-form-item><el-form-item label="可见组织" required><el-select v-model="draft.organizationIds" multiple collapse-tags><el-option v-for="organization in store.organizations" :key="organization.id" :label="organization.label" :value="organization.id" /></el-select><small>必须至少选择一个组织；不提供“空值代表全部”行为。</small></el-form-item><el-form-item label="到期时间"><el-date-picker v-model="draft.expiresAt" type="datetime" value-format="YYYY-MM-DDTHH:mm:ss[Z]" placeholder="可留空" /></el-form-item></el-form><template #footer><el-button @click="editing = false">取消</el-button><el-button type="primary" @click="save">保存本地草稿</el-button></template></el-dialog>
  </section>
</template>
