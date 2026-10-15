<script setup lang="ts">
import { computed, reactive, ref, triggerRef } from 'vue'
import { ElMessage } from 'element-plus'
import { filterTemplates, pagePublishingDemo, templatePreviewCopy, type PageTemplate, type PreviewDevice } from '../pagePublishingDemo'

const store = ref(pagePublishingDemo)
const filters = reactive({ query: '', category: '', device: '', locale: '' })
const templates = computed(() => filterTemplates(store.value.templates, filters))
const categories = computed(() => [...new Set(store.value.templates.map(item => item.category))])
const selected = computed(() => store.value.templates.find(item => item.id === store.value.preview.templateId) ?? store.value.templates[0]!)
const previewCopy = computed(() => templatePreviewCopy(store.value.preview.locale, selected.value.layout))
const installed = (templateId: string) => store.value.installs.some(item => item.templateVersionId === templateId)

function preview(template: PageTemplate) {
  const device = template.devices.includes(store.value.preview.device) ? store.value.preview.device : template.devices[0]!
  const locale = template.locales.includes(store.value.preview.locale) ? store.value.preview.locale : template.locales[0]!
  store.value.selectPreview(template.id, device, locale)
  triggerRef(store)
}
function setDevice(device: PreviewDevice) {
  try { store.value.selectPreview(selected.value.id, device, store.value.preview.locale); triggerRef(store) } catch (error) { ElMessage.warning(message(error)) }
}
function setLocale(locale: string) {
  try { store.value.selectPreview(selected.value.id, store.value.preview.device, locale); triggerRef(store) } catch (error) { ElMessage.warning(message(error)) }
}
function install(template: PageTemplate) {
  try {
    store.value.installTemplate(template.id)
    triggerRef(store)
    ElMessage.success(`已安装 ${template.name} 的本地演示版本`)
  } catch (error) { ElMessage.warning(message(error)) }
}
function clearFilters() { Object.assign(filters, { query: '', category: '', device: '', locale: '' }) }
function message(error: unknown) { return error instanceof Error ? error.message : '操作失败' }
</script>

<template>
  <section class="workspace-page template-market-page">
    <div class="page-heading">
      <div><h1>模板市场</h1><p>筛选已审核页面模板，检查桌面与手机效果，再安装固定版本。</p></div>
      <el-tag effect="plain">F12 · 前端演示</el-tag>
    </div>
    <el-alert title="模板内容、许可和安全审核状态均为虚构示例；预览与安装不会发布页面。" type="info" :closable="false" show-icon />

    <el-card shadow="never" class="query-card market-filter-card">
      <search class="market-filters">
        <el-input v-model="filters.query" aria-label="搜索模板" placeholder="搜索模板名称或用途" clearable />
        <el-select v-model="filters.category" aria-label="模板分类" placeholder="全部分类" clearable><el-option v-for="item in categories" :key="item" :label="item" :value="item" /></el-select>
        <el-select v-model="filters.device" aria-label="支持设备" placeholder="全部设备" clearable><el-option label="桌面" value="desktop" /><el-option label="手机" value="mobile" /></el-select>
        <el-select v-model="filters.locale" aria-label="模板语言" placeholder="全部语言" clearable><el-option label="简体中文" value="zh-CN" /><el-option label="English" value="en-US" /></el-select>
        <el-button @click="clearFilters">重置</el-button>
      </search>
    </el-card>

    <div class="market-layout">
      <section class="template-catalog" aria-labelledby="template-results-title">
        <div class="market-section-heading"><h2 id="template-results-title">模板目录</h2><span>{{ templates.length }} 个结果</span></div>
        <el-empty v-if="!templates.length" description="没有符合条件的模板"><el-button @click="clearFilters">清除筛选</el-button></el-empty>
        <div v-else class="template-grid">
          <article v-for="template in templates" :key="template.id" class="template-card" :class="{ selected: selected.id === template.id }">
            <button type="button" class="template-cover" :style="{ '--template-accent': template.accent }" :aria-label="`预览${template.name}`" @click="preview(template)">
              <span class="cover-nav" /><span class="cover-title" /><span class="cover-copy" /><span class="cover-copy short" />
              <span class="cover-panels"><i /><i /><i /></span>
            </button>
            <div class="template-card-body">
              <div class="template-card-title"><div><h3>{{ template.name }}</h3><p>{{ template.category }} · v{{ template.version }}</p></div><el-tag v-if="installed(template.id)" type="success" effect="plain">已安装</el-tag><el-tag v-else-if="template.status === 'withdrawn'" type="info" effect="plain">已撤回</el-tag></div>
              <p class="template-description">{{ template.description }}</p>
              <div class="template-meta"><span>{{ template.devices.includes('mobile') ? '桌面 / 手机' : '仅桌面' }}</span><span>{{ template.locales.join(' / ') }}</span><span>{{ template.license }}</span></div>
              <div class="template-actions"><el-button @click="preview(template)">预览</el-button><el-button type="primary" :disabled="installed(template.id) || template.status !== 'approved'" @click="install(template)">{{ installed(template.id) ? '已安装' : '安装固定版本' }}</el-button></div>
            </div>
          </article>
        </div>
      </section>

      <aside class="template-preview-panel" aria-labelledby="template-preview-title">
        <div class="preview-toolbar"><div><h2 id="template-preview-title">{{ selected.name }}</h2><p>无副作用预览</p></div><el-tag :type="selected.status === 'approved' ? 'success' : 'info'" effect="plain">{{ selected.status === 'approved' ? '审核通过' : '已撤回' }}</el-tag></div>
        <div class="preview-controls">
          <el-radio-group :model-value="store.preview.device" size="small" @change="setDevice(String($event) as PreviewDevice)"><el-radio-button value="desktop" :disabled="!selected.devices.includes('desktop')">桌面</el-radio-button><el-radio-button value="mobile" :disabled="!selected.devices.includes('mobile')">手机</el-radio-button></el-radio-group>
          <el-select :model-value="store.preview.locale" aria-label="预览语言" size="small" @change="setLocale"><el-option v-for="locale in selected.locales" :key="locale" :label="locale" :value="locale" /></el-select>
        </div>
        <div class="device-stage">
          <figure class="device-frame" :class="store.preview.device">
            <div class="device-browser"><span /><span /><span /><small>{{ store.preview.locale }}</small></div>
            <div class="device-page" :style="{ '--template-accent': selected.accent }">
              <header><strong>{{ selected.name }}</strong><nav>{{ previewCopy.navigation }}</nav></header>
              <main><span class="preview-kicker">{{ previewCopy.kicker }}</span><h3>{{ previewCopy.title }}</h3><p>{{ previewCopy.body }}</p><button type="button">{{ previewCopy.action }}</button><div class="preview-content-row"><i /><i /><i /></div></main>
            </div>
            <figcaption>固定模板与虚构内容预览，不创建访客、消息或发布记录。</figcaption>
          </figure>
        </div>
      </aside>
    </div>
  </section>
</template>
