<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { runtimeAdminDemo, type PrivacyRequest } from '../runtimeAdminDemo'

const store = runtimeAdminDemo
const state = ref<'data' | 'loading' | 'error' | 'empty'>('data')
const createOpen = ref(false)
const rejectOpen = ref(false)
const rejecting = ref<PrivacyRequest>()
const rejectReason = ref('申请范围或证明材料不足')
const draft = reactive({ subjectType: 'contact' as PrivacyRequest['subjectType'], subjectId: '', action: 'export' as PrivacyRequest['action'], reason: '' })
const requests = computed(() => state.value === 'empty' ? [] : store.privacyRequests)
function openCreate() { Object.assign(draft, { subjectType: 'contact', subjectId: '', action: 'export', reason: '' }); createOpen.value = true }
function createRequest() { try { store.createPrivacyRequest(draft); createOpen.value = false; ElMessage.success('已创建本地待审批隐私请求') } catch (error) { ElMessage.warning(message(error)) } }
function approve(item: PrivacyRequest) { try { store.approvePrivacyRequest(item.id, item.version); ElMessage.success('已本地批准，真实执行仍等待 API21') } catch (error) { ElMessage.warning(message(error)) } }
function openReject(item: PrivacyRequest) { rejecting.value = item; rejectReason.value = '申请范围或证明材料不足'; rejectOpen.value = true }
function reject() { if (!rejecting.value) return; try { store.rejectPrivacyRequest(rejecting.value.id, rejecting.value.version, rejectReason.value); rejectOpen.value = false; ElMessage.success('已驳回本地隐私请求') } catch (error) { ElMessage.warning(message(error)) } }
function decisionLabel(value: PrivacyRequest['decision']) { return ({ pending: '待审批', approved: '已批准', rejected: '已驳回' } as const)[value] }
function decisionType(value: PrivacyRequest['decision']) { return value === 'approved' ? 'success' : value === 'rejected' ? 'danger' : 'warning' }
function actionLabel(value: PrivacyRequest['action']) { return value === 'export' ? '数据导出' : '主体擦除' }
function subjectLabel(value: PrivacyRequest['subjectType']) { return ({ contact: '联系人', visitor: '访客', member: '成员' } as const)[value] }
function message(error: unknown) { return error instanceof Error ? error.message : '操作失败' }
</script>

<template>
  <section class="workspace-page privacy-page"><div class="page-heading"><div><h1>隐私与恢复</h1><p>隐私导出和擦除先审批；备份恢复仅展示受控运行手册。</p></div><el-tag effect="plain">F21 · 前端演示</el-tag></div><el-alert title="未批准的擦除请求绝不执行。本页不提供数据库上传、任意命令、账号凭据恢复或一键恢复按钮。" type="warning" :closable="false" show-icon />
    <el-card shadow="never" class="runtime-toolbar"><div><strong>隐私请求与恢复检查</strong><span>审批与执行状态分开</span></div><div class="runtime-actions"><el-select v-model="state" aria-label="预览隐私页面状态"><el-option label="示例数据" value="data" /><el-option label="空状态" value="empty" /><el-option label="加载状态" value="loading" /><el-option label="失败状态" value="error" /></el-select><el-button type="primary" @click="openCreate">新建隐私请求</el-button></div></el-card>
    <el-skeleton v-if="state === 'loading'" :rows="9" animated /><el-result v-else-if="state === 'error'" icon="error" title="隐私请求读取失败（演示）" sub-title="读取失败不会创建擦除任务。"><template #extra><el-button type="primary" @click="state = 'data'">重试查询</el-button></template></el-result>
    <template v-else><div class="privacy-grid"><el-card shadow="never" class="runtime-table-card"><template #header><div class="market-section-heading"><h2>隐私请求</h2><span>{{ requests.length }} 条本地记录</span></div></template><el-empty v-if="!requests.length" description="当前范围没有隐私请求"><el-button @click="state = 'data'">查看示例数据</el-button></el-empty><div v-else class="privacy-request-list"><article v-for="item in requests" :key="item.id"><div><strong>{{ actionLabel(item.action) }} · {{ subjectLabel(item.subjectType) }}</strong><span>{{ item.subjectId }} · {{ item.createdAt }}</span><p>{{ item.reason }}</p></div><div><el-tag :type="decisionType(item.decision)" effect="plain">{{ decisionLabel(item.decision) }}</el-tag><small>{{ item.executionStatus === 'waiting_for_api' ? '等待 API21 创建真实任务' : '尚未执行' }}</small></div><div class="privacy-actions"><el-button v-if="item.decision === 'pending'" type="success" plain @click="approve(item)">批准演示</el-button><el-button v-if="item.decision === 'pending'" type="danger" plain @click="openReject(item)">驳回</el-button><span v-else>{{ item.reviewer }}</span></div></article></div></el-card>
      <el-card shadow="never" class="recovery-runbook"><template #header><div class="market-section-heading"><h2>业务数据恢复手册</h2><el-tag type="info" effect="plain">只读</el-tag></div></template><ol><li v-for="(step, index) in store.recoveryRunbook" :key="step.id"><span>{{ index + 1 }}</span><div><strong>{{ step.title }}</strong><p>{{ step.description }}</p></div></li></ol><el-alert title="真实 RPO/RTO 必须通过独立环境演练验证，当前前端示例不能作为恢复验收证据。" type="info" :closable="false" /></el-card></div></template>
    <el-dialog v-model="createOpen" title="创建隐私请求" width="min(560px, 94vw)"><el-form label-position="top" @submit.prevent="createRequest"><el-form-item label="主体类型" required><el-select v-model="draft.subjectType"><el-option label="联系人" value="contact" /><el-option label="访客" value="visitor" /><el-option label="成员" value="member" /></el-select></el-form-item><el-form-item label="主体 ID" required><el-input v-model="draft.subjectId" maxlength="120" /></el-form-item><el-form-item label="申请动作" required><el-radio-group v-model="draft.action"><el-radio-button value="export">数据导出</el-radio-button><el-radio-button value="erase">主体擦除</el-radio-button></el-radio-group></el-form-item><el-form-item label="申请原因" required><el-input v-model="draft.reason" type="textarea" maxlength="500" show-word-limit /></el-form-item></el-form><template #footer><el-button @click="createOpen = false">取消</el-button><el-button type="primary" @click="createRequest">保存待审批请求</el-button></template></el-dialog>
    <el-dialog v-model="rejectOpen" title="驳回隐私请求" width="min(500px, 94vw)"><el-form-item label="驳回原因" required><el-input v-model="rejectReason" type="textarea" maxlength="300" /></el-form-item><template #footer><el-button @click="rejectOpen = false">取消</el-button><el-button type="danger" @click="reject">确认驳回</el-button></template></el-dialog>
  </section>
</template>
