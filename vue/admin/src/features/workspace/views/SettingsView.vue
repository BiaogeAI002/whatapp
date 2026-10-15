<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { operationsDemo, safeHttpLink, type ConfigurationRevision, type SettingsNamespace } from '../operationsDemo'

interface FieldDefinition { key: string; label: string; type: 'text' | 'textarea' | 'number' | 'boolean'; hint?: string }
const store = operationsDemo
const state = ref<'data' | 'loading' | 'error'>('data')
const activeNamespace = ref<SettingsNamespace>('branding')
const selectedRevisionId = ref('')
const draft = reactive<Record<string, string | number | boolean>>({})
const secretDraft = reactive<Record<string, string>>({})
const fields: Record<SettingsNamespace, FieldDefinition[]> = {
  branding: [{ key: 'system_name', label: '系统名称', type: 'text' }, { key: 'description', label: '系统描述', type: 'textarea' }, { key: 'logo_file_id', label: 'Logo 文件 ID', type: 'text', hint: '真实上传、扫描和派生转换等待 API20。' }, { key: 'favicon_file_id', label: 'Favicon 文件 ID', type: 'text' }, { key: 'footer_text', label: '页脚文字', type: 'text' }, { key: 'footer_link', label: '页脚链接', type: 'text', hint: '只允许 http 或 https。' }, { key: 'copyright', label: '版权信息', type: 'text' }, { key: 'filing_number', label: '备案号', type: 'text' }],
  security: [{ key: 'mfa_required', label: '要求 MFA', type: 'boolean' }, { key: 'session_timeout_minutes', label: '会话超时（分钟）', type: 'number' }],
  messaging: [{ key: 'provider_label', label: '提供商标签', type: 'text' }, { key: 'enabled', label: '启用消息渠道', type: 'boolean' }],
  translation: [{ key: 'provider_label', label: '提供商标签', type: 'text' }, { key: 'enabled', label: '启用翻译', type: 'boolean' }],
  email: [{ key: 'provider_label', label: '提供商标签', type: 'text' }, { key: 'sender_label', label: '发件人标签', type: 'text' }, { key: 'enabled', label: '启用邮件', type: 'boolean' }],
  sms: [{ key: 'provider_label', label: '提供商标签', type: 'text' }, { key: 'enabled', label: '启用短信', type: 'boolean' }],
  storage: [{ key: 'provider_label', label: '提供商标签', type: 'text' }, { key: 'region_label', label: '区域标签', type: 'text' }, { key: 'enabled', label: '启用存储', type: 'boolean' }],
}
const secretFields: Partial<Record<SettingsNamespace, { key: string; label: string }[]>> = {
  messaging: [{ key: 'webhook_secret', label: 'Webhook Secret' }], translation: [{ key: 'api_key', label: 'API Key' }], email: [{ key: 'api_key', label: 'API Key' }], sms: [{ key: 'api_key', label: 'API Key' }], storage: [{ key: 'access_key', label: 'Access Key' }],
}
const head = computed(() => store.namespace(activeNamespace.value))
const namespaceRevisions = computed(() => [...store.revisions].filter(item => item.namespace === activeNamespace.value).sort((a, b) => b.revision - a.revision))
const selectedRevision = computed(() => store.revisions.find(item => item.id === selectedRevisionId.value))
const comparisonValues = computed(() => selectedRevision.value?.values ?? head.value.entries)
const dirty = computed(() => JSON.stringify(draft) !== JSON.stringify(comparisonValues.value) || Object.values(secretDraft).some(Boolean))
const previewFooterLink = computed(() => safeHttpLink(draft.footer_link))

watch([activeNamespace, () => store.namespaces], syncDraft, { immediate: true })
function syncDraft() { Object.keys(draft).forEach(key => delete draft[key]); Object.assign(draft, head.value.entries); Object.keys(secretDraft).forEach(key => delete secretDraft[key]); selectedRevisionId.value = '' }
function selectRevision(revision: ConfigurationRevision) { Object.keys(draft).forEach(key => delete draft[key]); Object.assign(draft, revision.values); Object.keys(secretDraft).forEach(key => delete secretDraft[key]); selectedRevisionId.value = revision.id }
function saveCandidate() { try { const candidate = store.createCandidate(activeNamespace.value, { ...draft }, head.value.version, { ...secretDraft }); Object.keys(secretDraft).forEach(key => { secretDraft[key] = '' }); selectedRevisionId.value = candidate.id; ElMessage.success('已保存本地候选，当前生效配置未改变') } catch (error) { ElMessage.warning(message(error)) } }
function validate(candidate: ConfigurationRevision, result: 'passed' | 'failed') { try { store.validateRevision(candidate.id, result); ElMessage.success(result === 'passed' ? '候选验证通过' : '候选验证失败') } catch (error) { ElMessage.warning(message(error)) } }
function activate(candidate: ConfigurationRevision) { try { store.activateRevision(candidate.id, head.value.version); syncDraft(); ElMessage.success('已激活本地候选版本') } catch (error) { ElMessage.warning(message(error)) } }
function rollback(revision: number) { try { const candidate = store.rollbackRevision(activeNamespace.value, revision, head.value.version); selectRevision(candidate); ElMessage.success('已从历史版本创建回滚候选') } catch (error) { ElMessage.warning(message(error)) } }
function restoreDefaults() { try { const candidate = store.restoreBrandingDefaults(head.value.version); selectRevision(candidate); ElMessage.success('已创建恢复默认值候选') } catch (error) { ElMessage.warning(message(error)) } }
function validationLabel(value: ConfigurationRevision['validation']) { return value === 'pending' ? '待验证' : value === 'passed' ? '验证通过' : '验证失败' }
function validationType(value: ConfigurationRevision['validation']) { return value === 'passed' ? 'success' : value === 'failed' ? 'danger' : 'warning' }
function originLabel(value: ConfigurationRevision['origin']) { return value === 'candidate' ? '编辑候选' : value === 'rollback' ? '回滚候选' : '默认值候选' }
function message(error: unknown) { return error instanceof Error ? error.message : '操作失败' }
</script>

<template>
  <section class="workspace-page settings-page">
    <div class="page-heading"><div><h1>品牌与系统设置</h1><p>按命名空间编辑候选，验证通过后再激活；历史回滚也会创建新候选。</p></div><el-tag effect="plain">F19 · 前端演示</el-tag></div>
    <el-alert title="所有操作只更新本地内存。秘密仅记录是否已配置，输入原文不会保存或回显。" type="info" :closable="false" show-icon />
    <el-card shadow="never" class="operations-toolbar"><div><strong>页面状态</strong><span>预览加载、失败和正常状态</span></div><el-select v-model="state" aria-label="预览系统设置页面状态"><el-option label="示例数据" value="data" /><el-option label="加载状态" value="loading" /><el-option label="失败状态" value="error" /></el-select></el-card>
    <el-skeleton v-if="state === 'loading'" :rows="10" animated />
    <el-result v-else-if="state === 'error'" icon="error" title="系统配置读取失败（演示）" sub-title="真实配置合同和重试将在 API19 接入后实现。"><template #extra><el-button type="primary" @click="state = 'data'">返回示例数据</el-button></template></el-result>
    <template v-else>
      <el-card shadow="never" class="settings-specialized-card">
        <el-tabs v-model="activeNamespace" aria-label="设置命名空间"><el-tab-pane v-for="item in store.namespaces" :key="item.namespace" :name="item.namespace" :label="item.label" /></el-tabs>
        <div class="settings-version-bar"><div><span>当前生效</span><strong>修订 v{{ head.activeRevision }}</strong></div><div><span>并发版本</span><strong>{{ head.version }}</strong></div><el-tag :type="dirty ? 'warning' : 'success'" effect="plain">{{ dirty ? '有未保存编辑' : selectedRevision ? '已同步当前候选' : '已同步生效配置' }}</el-tag><el-button @click="syncDraft">返回生效配置</el-button></div>
        <div class="settings-specialized-grid">
          <el-form label-position="top" class="settings-editor" @submit.prevent="saveCandidate">
            <h2>{{ head.label }}编辑稿</h2>
            <template v-for="field in fields[activeNamespace]" :key="field.key">
              <el-form-item v-if="field.type === 'boolean'" :label="field.label"><el-switch v-model="draft[field.key]" :aria-label="field.label" /></el-form-item>
              <el-form-item v-else-if="field.type === 'number'" :label="field.label"><el-input-number v-model="draft[field.key]" :min="1" :max="1440" /><small v-if="field.hint">{{ field.hint }}</small></el-form-item>
              <el-form-item v-else :label="field.label"><el-input v-model="draft[field.key]" :type="field.type === 'textarea' ? 'textarea' : 'text'" maxlength="240" /><small v-if="field.hint">{{ field.hint }}</small></el-form-item>
            </template>
            <div v-for="field in secretFields[activeNamespace] ?? []" :key="field.key" class="secret-setting-row"><div><strong>{{ field.label }}</strong><span>{{ head.secretConfigured[field.key] ? '已配置；留空保持不变' : '未配置' }}</span></div><el-input v-model="secretDraft[field.key]" type="password" autocomplete="new-password" show-password :aria-label="`${field.label}秘密写入`" placeholder="仅写入，不回显" /></div>
            <div class="settings-actions"><el-button native-type="submit" type="primary">保存候选</el-button><el-button v-if="activeNamespace === 'branding'" @click="restoreDefaults">恢复默认值候选</el-button></div>
          </el-form>
          <aside class="settings-preview" aria-label="当前设置预览">
            <template v-if="activeNamespace === 'branding'"><span class="brand-mark">wa</span><h2>{{ draft.system_name || '未命名系统' }}</h2><p>{{ draft.description || '暂无系统描述' }}</p><div class="settings-preview-footer"><a v-if="previewFooterLink" :href="previewFooterLink" target="_blank" rel="noreferrer">{{ draft.footer_text || '页脚链接' }}</a><span v-else>{{ draft.footer_text || '暂无页脚文字' }}</span><small>{{ draft.copyright }} {{ draft.filing_number }}</small></div></template>
            <template v-else><span class="preview-eyebrow">候选预览</span><h2>{{ head.label }}</h2><dl><template v-for="field in fields[activeNamespace]" :key="field.key"><dt>{{ field.label }}</dt><dd>{{ typeof draft[field.key] === 'boolean' ? (draft[field.key] ? '启用' : '停用') : draft[field.key] || '未配置' }}</dd></template></dl></template>
            <el-tag :type="dirty ? 'warning' : 'info'" effect="plain">{{ dirty ? '编辑稿预览' : selectedRevision ? '候选预览' : '当前生效值' }}</el-tag>
          </aside>
        </div>
      </el-card>
      <el-card v-if="selectedRevision" shadow="never" class="settings-candidate-card"><template #header><div class="market-section-heading"><h2>当前候选 v{{ selectedRevision.revision }}</h2><el-tag :type="validationType(selectedRevision.validation)" effect="plain">{{ validationLabel(selectedRevision.validation) }}</el-tag></div></template><p>{{ originLabel(selectedRevision.origin) }} · 基于并发版本 {{ selectedRevision.baseVersion }} · {{ selectedRevision.createdAt }}</p><div class="settings-actions"><template v-if="selectedRevision.validation === 'pending'"><el-button type="success" @click="validate(selectedRevision, 'passed')">模拟验证通过</el-button><el-button type="danger" plain @click="validate(selectedRevision, 'failed')">模拟验证失败</el-button></template><el-button v-if="selectedRevision.validation === 'passed'" type="primary" @click="activate(selectedRevision)">激活候选</el-button><span v-if="selectedRevision.validation === 'failed'">验证失败的候选不能激活，请保存新候选。</span></div></el-card>
      <el-card shadow="never" class="settings-revisions-card"><template #header><div class="market-section-heading"><h2>候选与修订历史</h2><el-button link type="primary" :disabled="head.activeRevision === 1" @click="rollback(1)">从初始版本创建候选</el-button></div></template><el-empty v-if="!namespaceRevisions.length" description="当前命名空间尚无候选历史" /><div v-else class="settings-revision-list"><article v-for="revision in namespaceRevisions" :key="revision.id" :class="{ selected: selectedRevisionId === revision.id }"><div><strong>v{{ revision.revision }} · {{ originLabel(revision.origin) }}</strong><span>基于版本 {{ revision.baseVersion }} · {{ revision.createdAt }}</span></div><el-tag v-if="revision.active" type="success">当前生效</el-tag><el-tag v-else :type="validationType(revision.validation)" effect="plain">{{ validationLabel(revision.validation) }}</el-tag><div class="revision-actions"><el-button link type="primary" @click="selectRevision(revision)">查看</el-button><el-button link :disabled="revision.active || revision.validation !== 'passed'" @click="rollback(revision.revision)">创建回滚候选</el-button></div></article></div></el-card>
    </template>
  </section>
</template>
