<script setup lang="ts">
import { computed, ref, triggerRef } from 'vue'
import { ElMessage } from 'element-plus'
import type { UploadFile } from 'element-plus'
import { createContactImportDemo, type MappingKey } from '../contactImportDemo'

const workflow = ref(createContactImportDemo())
const previewFilter = ref<'全部' | '需处理' | '错误'>('全部')
const mappingFields: Array<{ key: MappingKey; label: string; required?: boolean }> = [
  { key: 'phone', label: '号码', required: true },
  { key: 'displayName', label: '显示名称' },
  { key: 'firstName', label: 'first_name' },
  { key: 'lastName', label: 'last_name' },
  { key: 'other', label: 'other' },
]
const filteredRows = computed(() => workflow.value.rows.filter(row => {
  if (previewFilter.value === '需处理') return row.status === '变量冲突'
  if (previewFilter.value === '错误') return row.status === '格式错误'
  return true
}))
const conflicts = computed(() => {
  const keys = [...new Set(workflow.value.rows.flatMap(row => row.conflictKey ? [row.conflictKey] : []))]
  return keys.map(key => ({ key, rows: workflow.value.rows.filter(row => row.conflictKey === key) }))
})

function update() { triggerRef(workflow) }
function chooseFile(uploadFile: UploadFile) {
  if (!uploadFile.raw) return
  try {
    workflow.value.selectFile({ name: uploadFile.name, size: uploadFile.size ?? uploadFile.raw.size })
    update()
    ElMessage.success('已载入本地演示文件信息')
  } catch (error) {
    ElMessage.warning(error instanceof Error ? error.message : '文件不可用')
  }
}
function buildPreview() {
  try { workflow.value.buildPreview(); update() } catch (error) { ElMessage.warning(error instanceof Error ? error.message : '无法生成预览') }
}
function resolve(key: string, rowId: string) { workflow.value.resolveConflict(key, rowId); update() }
function confirmImport() {
  try { workflow.value.confirm(); update() } catch (error) { ElMessage.warning(error instanceof Error ? error.message : '无法确认') }
}
function reset() { workflow.value.reset(); previewFilter.value = '全部'; update() }
function downloadTemplate() {
  const content = '\uFEFFphone,display_name,first_name,last_name,other\n13800138000,虚构示例,示例,客户,仅作格式演示\n'
  const url = globalThis.URL.createObjectURL(new globalThis.Blob([content], { type: 'text/csv;charset=utf-8' }))
  const link = globalThis.document.createElement('a')
  link.href = url
  link.download = 'contact-import-demo-template.csv'
  link.click()
  globalThis.URL.revokeObjectURL(url)
}
function tagType(status: string) {
  if (status === '可导入') return 'success'
  if (status === '格式错误') return 'danger'
  return 'warning'
}
</script>

<template>
  <section class="workspace-page contact-import-page">
    <div class="page-heading">
      <div><h1>导入与导出</h1><p>本地演示联系人文件映射、逐行校验、重复冲突解决和确认流程。</p></div>
      <el-tag effect="plain">F10 · 前端演示</el-tag>
    </div>
    <el-alert title="本页不会上传文件、创建联系人或产生营销同意；格式可解析也不代表账号已注册或活跃。" type="warning" :closable="false" show-icon />

    <el-card shadow="never" class="import-step-card">
      <el-steps :active="workflow.step" finish-status="success" align-center>
        <el-step title="选择文件" description="CSV / XLSX" />
        <el-step title="列映射" description="绑定业务字段" />
        <el-step title="校验预览" description="错误与冲突" />
        <el-step title="确认结果" description="等待 API10" />
      </el-steps>
    </el-card>

    <el-card v-if="workflow.step === 0" shadow="never" class="import-panel">
      <template #header><div><strong>选择联系人文件</strong><p>最大 10 MB。浏览器仅读取文件名和大小，预览使用固定虚构数据。</p></div></template>
      <el-upload drag :auto-upload="false" :show-file-list="false" accept=".csv,.xlsx" :on-change="chooseFile">
        <div class="upload-copy"><strong>拖放文件到这里，或点击选择</strong><span>支持 CSV、XLSX</span></div>
      </el-upload>
      <div class="import-footer"><el-button @click="downloadTemplate">下载虚构示例模板</el-button></div>
    </el-card>

    <el-card v-else-if="workflow.step === 1" shadow="never" class="import-panel">
      <template #header><div class="import-card-title"><div><strong>设置列映射</strong><p>{{ workflow.file?.name }} · {{ Math.ceil((workflow.file?.size ?? 0) / 1024) }} KB</p></div><el-button link type="primary" @click="reset">重新选择</el-button></div></template>
      <el-form label-position="top" class="mapping-grid">
        <el-form-item v-for="field in mappingFields" :key="field.key" :label="field.label" :required="field.required">
          <el-select v-model="workflow.mapping[field.key]" clearable placeholder="不导入此字段">
            <el-option v-for="column in workflow.columns" :key="column" :label="column" :value="column" />
          </el-select>
        </el-form-item>
        <el-form-item label="无国家码号码的默认地区"><el-select v-model="workflow.defaultRegion"><el-option label="中国大陆（CN）" value="CN" /><el-option label="美国（US）" value="US" /><el-option label="不推断" value="NONE" /></el-select></el-form-item>
      </el-form>
      <el-alert title="真实号码规范化将由后端成熟号码库执行；前端不自行判断注册状态。" type="info" :closable="false" />
      <div class="import-footer"><el-button @click="reset">上一步</el-button><el-button type="primary" @click="buildPreview">生成校验预览</el-button></div>
    </el-card>

    <template v-else-if="workflow.step === 2">
      <div class="import-summary">
        <el-card v-for="item in [{label:'文件行数',value:workflow.summary.total},{label:'可导入联系人',value:workflow.summary.valid},{label:'重复行',value:workflow.summary.duplicates},{label:'格式错误',value:workflow.summary.errors},{label:'待解决冲突',value:workflow.summary.conflicts}]" :key="item.label" shadow="never"><span>{{ item.label }}</span><strong>{{ item.value }}</strong></el-card>
      </div>
      <el-card v-if="conflicts.length" shadow="never" class="import-panel conflict-panel">
        <template #header><strong>变量冲突处理</strong></template>
        <div v-for="conflict in conflicts" :key="conflict.key" class="conflict-row">
          <div><strong>{{ conflict.rows[0]?.normalizedPhone }}</strong><p>同一号码的变量不同，请明确选择保留行。</p></div>
          <el-radio-group :model-value="workflow.resolutions[conflict.key]" @change="resolve(conflict.key, String($event))">
            <el-radio-button v-for="row in conflict.rows" :key="row.id" :value="row.id">第 {{ row.sourceRow }} 行 · {{ row.firstName }}</el-radio-button>
          </el-radio-group>
        </div>
      </el-card>
      <el-card shadow="never" class="import-panel">
        <template #header><div class="import-card-title"><strong>逐行结果</strong><el-radio-group v-model="previewFilter" size="small"><el-radio-button value="全部">全部</el-radio-button><el-radio-button value="需处理">需处理</el-radio-button><el-radio-button value="错误">错误</el-radio-button></el-radio-group></div></template>
        <el-table :data="filteredRows" stripe>
          <el-table-column prop="sourceRow" label="文件行" width="80" />
          <el-table-column prop="originalPhone" label="原始号码" min-width="150" />
          <el-table-column prop="normalizedPhone" label="规范化预览" min-width="160" />
          <el-table-column prop="displayName" label="显示名称" min-width="140" />
          <el-table-column prop="firstName" label="first_name" width="110" />
          <el-table-column label="结果" width="120"><template #default="{ row }"><el-tag :type="tagType(row.status)" effect="plain">{{ row.status }}</el-tag></template></el-table-column>
          <el-table-column prop="reason" label="说明" min-width="280" show-overflow-tooltip />
        </el-table>
        <div class="import-footer"><el-button @click="workflow.step = 1">返回映射</el-button><el-button type="primary" @click="confirmImport">确认本地演示导入</el-button></div>
      </el-card>
    </template>

    <el-card v-else shadow="never" class="import-result">
      <el-result icon="success" title="本地流程确认完成" sub-title="真实导入作业、版本校验和错误文件下载等待 API10 接入。">
        <template #extra><el-button type="primary" @click="reset">开始新的演示</el-button></template>
      </el-result>
      <el-descriptions :column="3" border>
        <el-descriptions-item label="拟接收联系人">{{ workflow.result?.acceptedRows }}</el-descriptions-item>
        <el-descriptions-item label="跳过行">{{ workflow.result?.skippedRows }}</el-descriptions-item>
        <el-descriptions-item label="新增营销同意">{{ workflow.result?.createdConsents }}</el-descriptions-item>
      </el-descriptions>
      <el-alert title="联系人导入与营销资格相互独立。后端接入后仍需单独核验同意证据、退订和屏蔽状态。" type="info" :closable="false" />
    </el-card>
  </section>
</template>
