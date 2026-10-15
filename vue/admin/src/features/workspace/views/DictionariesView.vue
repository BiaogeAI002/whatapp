<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { contentAdminDemo, dictionaryCategories, type DictionaryCategory, type DictionaryValue } from '../contentAdminDemo'

const store = contentAdminDemo
const query = ref('')
const category = ref<DictionaryCategory | ''>('')
const enabled = ref<boolean | ''>('')
const state = ref<'data' | 'loading' | 'error' | 'empty'>('data')
const editing = ref(false)
const historyOpen = ref(false)
const draft = reactive({ id: '', category: 'contact_source' as DictionaryCategory, code: '', label: '', enabled: true, version: 0 })
const values = computed(() => state.value === 'empty' ? [] : store.dictionaryValues.filter(item => (!query.value.trim() || `${item.code}${item.label}`.toLowerCase().includes(query.value.trim().toLowerCase())) && (!category.value || item.category === category.value) && (enabled.value === '' || item.enabled === enabled.value)))

function openEditor(item?: DictionaryValue) { Object.assign(draft, item ? { ...item } : { id: '', category: 'contact_source', code: '', label: '', enabled: true, version: 0 }); editing.value = true }
function save() { try { if (draft.id) store.updateDictionaryValue(draft.id, { label: draft.label, enabled: draft.enabled }, draft.version); else store.createDictionaryValue(draft); editing.value = false; ElMessage.success(draft.id ? '已更新标签和启用状态，代码保持不变' : '已创建本地字典值') } catch (error) { ElMessage.warning(message(error)) } }
function toggle(item: DictionaryValue, value: unknown) { try { store.updateDictionaryValue(item.id, { label: item.label, enabled: Boolean(value) }, item.version); ElMessage.success(item.enabled ? '已启用字典值' : '已停用；历史引用保持原标签') } catch (error) { ElMessage.warning(message(error)) } }
function categoryLabel(value: DictionaryCategory) { return dictionaryCategories.find(item => item.value === value)?.label ?? value }
function message(error: unknown) { return error instanceof Error ? error.message : '操作失败' }
</script>

<template>
  <section class="workspace-page dictionaries-page">
    <div class="page-heading"><div><h1>字典</h1><p>类别固定、代码不可变；停用只影响后续选择，不改写历史业务快照。</p></div><el-tag effect="plain">F20 · 前端演示</el-tag></div>
    <el-alert title="字典不是权限表，也不会因停用而批量修改联系人、活动或发布历史。" type="info" :closable="false" show-icon />
    <div class="dictionary-category-grid"><el-card v-for="item in dictionaryCategories" :key="item.value" shadow="never"><span>{{ item.label }}</span><strong>{{ store.dictionaryValues.filter(value => value.category === item.value).length }}</strong><small>{{ store.enabledDictionary(item.value).length }} 个启用值</small></el-card></div>
    <el-card shadow="never" class="content-toolbar"><div class="content-filters"><el-input v-model="query" aria-label="搜索字典" placeholder="搜索代码或标签" clearable /><el-select v-model="category" aria-label="字典类别筛选" placeholder="全部类别" clearable><el-option v-for="item in dictionaryCategories" :key="item.value" :label="item.label" :value="item.value" /></el-select><el-select v-model="enabled" aria-label="字典启用状态筛选" placeholder="全部状态" clearable><el-option label="启用" :value="true" /><el-option label="停用" :value="false" /></el-select><el-button @click="query = ''; category = ''; enabled = ''">重置</el-button></div><div class="content-state-actions"><el-select v-model="state" aria-label="预览字典页面状态"><el-option label="示例数据" value="data" /><el-option label="空状态" value="empty" /><el-option label="加载状态" value="loading" /><el-option label="失败状态" value="error" /></el-select><el-button @click="historyOpen = true">历史引用</el-button><el-button type="primary" @click="openEditor()">新增字典值</el-button></div></el-card>
    <el-skeleton v-if="state === 'loading'" :rows="8" animated />
    <el-result v-else-if="state === 'error'" icon="error" title="字典读取失败（演示）" sub-title="真实重试和版本控制等待 API20。"><template #extra><el-button type="primary" @click="state = 'data'">重试</el-button></template></el-result>
    <el-card v-else shadow="never" class="content-table-card"><el-empty v-if="!values.length" description="当前范围没有字典值"><el-button @click="state = 'data'; query = ''; category = ''; enabled = ''">查看示例数据</el-button></el-empty><el-table v-else :data="values" stripe><el-table-column label="类别" min-width="130"><template #default="{ row }">{{ categoryLabel(row.category) }}</template></el-table-column><el-table-column prop="code" label="不可变代码" min-width="150" /><el-table-column prop="label" label="显示标签" min-width="160" /><el-table-column label="历史引用" width="105"><template #default="{ row }">{{ row.referenceCount }}</template></el-table-column><el-table-column label="启用" width="90"><template #default="{ row }"><el-switch :model-value="row.enabled" :aria-label="`${row.label}启用状态`" @change="toggle(row, $event)" /></template></el-table-column><el-table-column label="版本" width="80"><template #default="{ row }">v{{ row.version }}</template></el-table-column><el-table-column label="操作" width="100"><template #default="{ row }"><el-button link type="primary" @click="openEditor(row)">编辑</el-button></template></el-table-column></el-table></el-card>
    <el-dialog v-model="editing" :title="draft.id ? '编辑字典值' : '新增字典值'" width="min(520px, 94vw)"><el-form label-position="top" @submit.prevent="save"><el-form-item label="固定类别" required><el-select v-model="draft.category" :disabled="!!draft.id"><el-option v-for="item in dictionaryCategories" :key="item.value" :label="item.label" :value="item.value" /></el-select></el-form-item><el-form-item label="代码" required><el-input v-model="draft.code" :disabled="!!draft.id" maxlength="40" /><small>创建后不可修改；同一类别内唯一。</small></el-form-item><el-form-item label="显示标签" required><el-input v-model="draft.label" maxlength="80" /></el-form-item><el-form-item label="启用"><el-switch v-model="draft.enabled" /></el-form-item></el-form><template #footer><el-button @click="editing = false">取消</el-button><el-button type="primary" @click="save">保存本地字典值</el-button></template></el-dialog>
    <el-drawer v-model="historyOpen" title="历史字典快照" size="min(520px, 95vw)"><el-alert title="这些标签代表历史业务保存时的快照；当前字典停用或改名不会回写它们。" type="info" :closable="false" /><div class="dictionary-history-list"><article v-for="item in store.dictionaryHistory" :key="item.valueId"><strong>{{ item.label }}</strong><span>{{ item.code }}</span><el-tag effect="plain">历史快照</el-tag></article></div></el-drawer>
  </section>
</template>
