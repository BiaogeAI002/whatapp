<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { commerceDemo, type PlanVersion } from '../commerceDemo'
import { perspective } from '../demo'

const store = commerceDemo
const query = ref('')
const selected = ref<PlanVersion>()
const publishing = ref(false)
const baseId = ref('')
const draft = reactive({ name: '', description: '', entitlements: [] as Array<{ feature: string; label: string; limit: number }> })
const latestPlans = computed(() => [...new Set(store.plans.map(plan => plan.code))].map(code => store.plans.filter(plan => plan.code === code).sort((a, b) => b.version - a.version)[0]!).filter(plan => !query.value.trim() || `${plan.name}${plan.code}${plan.description}`.toLocaleLowerCase().includes(query.value.trim().toLocaleLowerCase())))
const versions = computed(() => selected.value ? store.plans.filter(plan => plan.code === selected.value?.code).sort((a, b) => b.version - a.version) : [])

function openPublish(plan: PlanVersion) {
  baseId.value = plan.id
  draft.name = plan.name
  draft.description = plan.description
  draft.entitlements = plan.entitlements.map(item => ({ ...item, limit: item.limit ?? -1 }))
  publishing.value = true
}
function publish() {
  try {
    const plan = store.publishPlanVersion(baseId.value, { name: draft.name, description: draft.description, entitlements: draft.entitlements.map(item => ({ ...item, limit: item.limit < 0 ? null : item.limit })) })
    publishing.value = false
    selected.value = plan
    ElMessage.success(`已发布本地套餐版本 v${plan.version}`)
  } catch (error) { ElMessage.warning(error instanceof Error ? error.message : '发布失败') }
}
</script>

<template>
  <section class="workspace-page commerce-page">
    <div class="page-heading"><div><h1>套餐与权益</h1><p>套餐发布生成不可变版本；新版本不会回写既有租户订阅。</p></div><el-tag effect="plain">F17 · 平台前端演示</el-tag></div>
    <el-result v-if="perspective.role !== '管理员'" icon="warning" title="当前视角不可访问" sub-title="套餐版本属于平台管理能力；真实权限由服务端判定。" />
    <template v-else>
      <el-alert title="菜单权益只限制功能上限，不替代角色动作权限；本页不创建真实套餐或收费规则。" type="info" :closable="false" show-icon />
      <el-card shadow="never" class="query-card commerce-toolbar"><el-input v-model="query" aria-label="搜索套餐" placeholder="搜索套餐名称或代码" clearable /><span>{{ store.plans.length }} 个不可变版本</span></el-card>
      <div class="plan-grid"><el-card v-for="plan in latestPlans" :key="plan.id" shadow="never" class="plan-card"><template #header><div class="plan-title"><div><el-tag effect="plain">{{ plan.code }}</el-tag><h2>{{ plan.name }}</h2></div><el-tag type="success">v{{ plan.version }}</el-tag></div></template><p>{{ plan.description }}</p><div class="entitlement-list"><div v-for="item in plan.entitlements" :key="item.feature"><span>{{ item.label }}</span><strong>{{ item.limit === null ? '不限量展示' : item.limit.toLocaleString() }}</strong></div></div><div class="plan-actions"><el-button @click="selected = plan">版本历史</el-button><el-button type="primary" @click="openPublish(plan)">创建新版本</el-button></div></el-card></div>
    </template>

    <el-drawer :model-value="!!selected" title="套餐版本历史" size="min(620px, 95vw)" @close="selected = undefined"><el-timeline><el-timeline-item v-for="plan in versions" :key="plan.id" :timestamp="plan.publishedAt" placement="top"><el-card shadow="never"><div class="plan-title"><strong>{{ plan.name }} v{{ plan.version }}</strong><el-tag type="success" effect="plain">已发布 · 不可修改</el-tag></div><p>{{ plan.description }}</p><small>{{ plan.entitlements.length }} 项权益</small></el-card></el-timeline-item></el-timeline></el-drawer>
    <el-dialog v-model="publishing" title="创建套餐新版本" width="min(620px, 94vw)"><el-form label-position="top"><el-form-item label="套餐名称"><el-input v-model="draft.name" maxlength="80" /></el-form-item><el-form-item label="版本说明"><el-input v-model="draft.description" type="textarea" maxlength="500" /></el-form-item><div class="entitlement-editor"><div v-for="item in draft.entitlements" :key="item.feature"><span>{{ item.label }}</span><el-input-number v-model="item.limit" :min="-1" :max="999999" /><small>-1 表示无数量上限，不代表授予全部权限</small></div></div></el-form><template #footer><el-button @click="publishing = false">取消</el-button><el-button type="primary" @click="publish">发布不可变版本</el-button></template></el-dialog>
  </section>
</template>
