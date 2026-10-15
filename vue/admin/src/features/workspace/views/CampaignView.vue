<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
const form = reactive({ name: '', template: 'welcome', audience: 'new', locale: 'zh-CN', firstName: '', body: '您好 {{first_name}}，欢迎了解我们的服务。', scheduled: '' })
const step = ref(0)
const preview = computed(() => form.body.replaceAll('{{first_name}}', form.firstName || '示例客户'))
const valid = computed(() => !!form.name.trim() && !!form.firstName.trim() && !!form.scheduled)
function next() { if (!valid.value) { ElMessage.warning('请填写活动名称、变量和计划时间'); return }; step.value = 1 }
</script>
<template>
  <section><div class="page-heading"><div><h1>营销活动</h1><p>编辑、受众、逐人变量、预检和计划入口；不创建真实发送任务。</p></div><el-tag>F11 · 前端演示</el-tag></div>
    <el-steps :active="step" simple class="campaign-steps"><el-step title="配置活动" /><el-step title="预览与验证" /><el-step title="等待后端调度" /></el-steps>
    <div class="two-columns"><el-card shadow="never"><template #header>活动草稿</template><el-form label-position="top"><el-form-item label="活动名称" required><el-input v-model="form.name" /></el-form-item><el-form-item label="连接"><el-select model-value="demo"><el-option value="demo" label="演示连接（未授权真实发送）" /></el-select></el-form-item><el-form-item label="消息模板"><el-select v-model="form.template"><el-option value="welcome" label="欢迎模板（演示，未取得上游审批）" /></el-select></el-form-item><el-form-item label="受众"><el-select v-model="form.audience"><el-option value="new" label="新客户示例" /><el-option value="import" label="导入名单示例" /></el-select></el-form-item><el-form-item label="first_name 示例变量" required><el-input v-model="form.firstName" /></el-form-item><el-form-item label="内容预设"><el-input v-model="form.body" type="textarea" :rows="4" /></el-form-item><el-form-item label="计划时间" required><el-date-picker v-model="form.scheduled" type="datetime" value-format="YYYY-MM-DD HH:mm:ss" /></el-form-item><el-button type="primary" @click="next">检查本地预览</el-button><el-button @click="ElMessage.info('草稿仅保留在当前页面，后端保存待接入')">保存入口</el-button></el-form></el-card>
    <el-card shadow="never"><template #header>收件人内容预览</template><div class="preview-message">{{ preview }}</div><el-descriptions :column="1" border><el-descriptions-item label="状态">{{ step ? '本地字段检查完成' : '等待填写' }}</el-descriptions-item><el-descriptions-item label="语言">{{ form.locale }}</el-descriptions-item><el-descriptions-item label="计划时间">{{ form.scheduled || '未设置' }}</el-descriptions-item><el-descriptions-item label="资格数量">待后端预检</el-descriptions-item></el-descriptions><el-alert class="page-notice" title="同意、模板审批、额度、幂等和发送资格必须由后端验证。" type="warning" :closable="false" /><div class="table-actions"><el-button disabled>计划发送</el-button><el-button disabled>暂停 / 继续</el-button><el-button disabled>报告</el-button></div></el-card></div>
  </section>
</template>
