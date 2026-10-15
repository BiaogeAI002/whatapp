<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { pages } from '../catalog'
import { demo, filterRows, perspective, type DemoRow } from '../demo'

const route = useRoute()
const page = computed(() => pages.find(item => item.path === route.path)!)
const query = ref('')
const status = ref('')
const state = ref('data')
const current = ref(1)
const editing = ref(false)
const detail = ref<DemoRow>()
const draft = reactive<DemoRow>({})
const action = ref('')
const notice = ref('')
const filtered = computed(() => filterRows(demo.rows(page.value.id), query.value, status.value))
const rows = computed(() => filtered.value.slice((current.value - 1) * 10, current.value * 10))
const restricted = computed(() => page.value.platform && perspective.role !== '管理员')
watch(() => route.path, () => { query.value = ''; status.value = ''; state.value = 'data'; current.value = 1; detail.value = undefined; editing.value = false; notice.value = '' })
watch([query, status], () => { current.value = 1 })
function edit(row?: DemoRow) {
  Object.keys(draft).forEach(key => delete draft[key])
  Object.assign(draft, row ?? { name: '', status: '草稿', ...Object.fromEntries(page.value.fields.map(field => [field, ''])) })
  editing.value = true
}
function save() {
  if (!draft.name?.trim()) { ElMessage.warning('请填写名称'); return }
  demo.save(page.value.id, { ...draft, name: draft.name.trim() })
  editing.value = false
  notice.value = '已保存本地演示草稿；尚未提交后端。'
}
function perform(label: string, row?: DemoRow) {
  if (/新增|创建|邀请成员|登记证据|申请$/.test(label)) { edit(); return }
  if (label === '编辑') { edit(row); return }
  if (label === '详情') { detail.value = row ?? demo.rows(page.value.id)[0]; return }
  action.value = label
  detail.value = row ?? demo.rows(page.value.id)[0]
}
function confirmAction() {
  notice.value = `「${action.value}」操作入口已确认；需要后端服务后才执行。`
  action.value = ''
}
function key(column: string) { return column === '名称' ? 'name' : column === '状态' ? 'status' : column === '更新时间' ? 'updated' : column }
</script>

<template>
  <section class="workspace-page">
    <div class="page-heading"><div><h1>{{ page.title }}</h1><p>{{ page.description }}</p></div><el-tag effect="plain">{{ page.feature }} · 前端演示</el-tag></div>
    <el-alert v-if="page.conditional" type="warning" :title="page.reason" :closable="false" show-icon />
    <el-result v-if="restricted || state === 'permission'" icon="warning" title="当前视角不可访问" sub-title="切换管理员演示视角可查看平台页面；真实权限由服务端判定。" />
    <template v-else>
      <el-card shadow="never" class="query-card">
        <div class="resource-toolbar">
          <el-input v-model="query" :aria-label="`搜索${page.title}`" placeholder="搜索名称或字段" clearable @keyup.enter="current = 1" />
          <el-select v-model="status" aria-label="状态筛选" placeholder="全部状态" clearable><el-option v-for="item in ['草稿','待处理','已完成']" :key="item" :label="item" :value="item" /></el-select>
          <el-button @click="query = ''; status = ''">重置</el-button>
          <el-select v-model="state" aria-label="预览页面状态"><el-option v-for="item in [{value:'data',label:'示例数据'},{value:'empty',label:'空状态'},{value:'error',label:'失败状态'},{value:'loading',label:'加载状态'},{value:'permission',label:'权限不足'}]" :key="item.value" :label="item.label" :value="item.value" /></el-select>
        </div>
      </el-card>
      <el-alert v-if="notice" class="page-notice" type="info" :title="notice" show-icon @close="notice = ''" />
      <el-card shadow="never">
        <div class="table-actions"><span>{{ filtered.length }} 条本地示例</span><div><el-button v-for="item in page.actions" :key="item" :disabled="page.conditional" :type="page.actions.indexOf(item) === 0 ? 'primary' : 'default'" @click="perform(item)">{{ item }}</el-button></div></div>
        <el-skeleton v-if="state === 'loading'" :rows="6" animated />
        <el-result v-else-if="state === 'error'" icon="error" title="数据读取失败（演示）" sub-title="已保留查询条件，可重试查看示例数据。"><template #extra><el-button @click="state = 'data'">重试</el-button></template></el-result>
        <el-empty v-else-if="state === 'empty' || !filtered.length" description="没有匹配记录"><el-button @click="state = 'data'; query = ''; status = ''">清除筛选</el-button></el-empty>
        <el-table v-else :data="rows" stripe style="width:100%">
          <el-table-column v-for="column in page.columns" :key="column" :prop="key(column)" :label="column" :min-width="column === '名称' ? 170 : 140" show-overflow-tooltip />
          <el-table-column label="操作" width="150" fixed="right"><template #default="{ row }"><el-button link type="primary" @click="detail = row">详情</el-button><el-button v-if="page.actions.some(item => /新增|编辑|创建/.test(item))" link type="primary" @click="edit(row)">编辑</el-button></template></el-table-column>
        </el-table>
        <el-pagination v-if="state === 'data'" v-model:current-page="current" :page-size="10" :total="filtered.length" layout="total, prev, pager, next" class="resource-pagination" />
      </el-card>
    </template>
    <el-dialog v-model="editing" :title="draft.id ? `编辑${page.title}` : `新增${page.title}草稿`" width="min(560px, 94vw)" destroy-on-close>
      <el-form label-position="top" @submit.prevent="save"><el-form-item label="名称" required><el-input v-model="draft.name" maxlength="80" /></el-form-item><el-form-item v-for="field in page.fields" :key="field" :label="field"><el-input v-model="draft[field]" :type="/正文|说明|范围|权益|权限/.test(field) ? 'textarea' : 'text'" /></el-form-item><el-form-item label="状态"><el-select v-model="draft.status"><el-option v-for="item in ['草稿','待处理','已完成']" :key="item" :value="item" :label="item" /></el-select></el-form-item></el-form>
      <template #footer><el-button @click="editing = false">取消</el-button><el-button type="primary" @click="save">保存本地草稿</el-button></template>
    </el-dialog>
    <el-drawer :model-value="!!detail && !action" :title="`${page.title}详情`" size="min(560px, 95vw)" @close="detail = undefined"><el-descriptions v-if="detail" :column="1" border><el-descriptions-item v-for="(value, field) in detail" :key="field" :label="String(field)">{{ value }}</el-descriptions-item></el-descriptions><el-alert title="仅本地示例，后端数据与真实动作待接入。" type="info" :closable="false" class="page-notice" /></el-drawer>
    <el-dialog :model-value="!!action" :title="action" width="min(520px, 94vw)" @close="action = ''; detail = undefined"><p>对象：{{ detail?.name ?? '当前查询范围' }}</p><p>该操作需要后端权限、版本和业务状态校验。本次仅检查操作入口。</p><el-input v-if="/文件|上传/.test(action)" type="file" aria-label="选择演示文件" /><template #footer><el-button @click="action = ''; detail = undefined">取消</el-button><el-button type="primary" @click="confirmAction">确认入口</el-button></template></el-dialog>
  </section>
</template>
