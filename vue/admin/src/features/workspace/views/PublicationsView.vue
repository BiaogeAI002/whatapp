<script setup lang="ts">
import { computed, ref, triggerRef } from 'vue'
import { ElMessage } from 'element-plus'
import { capturePublicationExpectation, pagePublishingDemo, type Publication, type PublicationStatus } from '../pagePublishingDemo'

type Action = 'publish' | 'disable' | 'enable' | 'rollback' | 'share' | ''
const store = ref(pagePublishingDemo)
const action = ref<Action>('')
const target = ref<Publication>()
const selectedConfigId = ref(store.value.configs[0]?.id ?? '')
const shareResult = ref<{ url: string; qrStatus: string }>()
const expectation = ref({ slotVersion: store.value.slot.version, configVersion: undefined as number | undefined })
const current = computed(() => store.value.publications.find(item => item.id === store.value.slot.currentPublicationId))
const selectedConfig = computed(() => store.value.configs.find(item => item.id === selectedConfigId.value))
const sortedPublications = computed(() => [...store.value.publications].reverse())

function open(next: Action, publication?: Publication) {
  action.value = next
  target.value = publication
  expectation.value = capturePublicationExpectation(store.value, next === 'publish' ? selectedConfigId.value : undefined)
  if (next !== 'share') shareResult.value = undefined
}
function close() { action.value = ''; target.value = undefined }
function captureConfigExpectation() { expectation.value = capturePublicationExpectation(store.value, selectedConfigId.value) }
function confirm() {
  try {
    if (action.value === 'publish' && selectedConfig.value) store.value.publish({ configId: selectedConfig.value.id, expectedConfigVersion: expectation.value.configVersion ?? -1, expectedSlotVersion: expectation.value.slotVersion })
    if (action.value === 'disable' && target.value) store.value.disable(target.value.id, expectation.value.slotVersion)
    if (action.value === 'enable' && target.value) store.value.enable(target.value.id, expectation.value.slotVersion)
    if (action.value === 'rollback' && target.value) store.value.rollback(target.value.id, expectation.value.slotVersion)
    if (action.value === 'share' && target.value) shareResult.value = store.value.share(target.value.id)
    triggerRef(store)
    if (action.value !== 'share') ElMessage.success(actionLabel(action.value))
    if (action.value !== 'share') close()
  } catch (error) { ElMessage.warning(error instanceof Error ? error.message : '操作失败') }
}
function actionLabel(value: Action) { return ({ publish: '已创建本地发布记录', disable: '已停用本地发布', enable: '已重新启用本地发布', rollback: '已创建本地回滚发布', share: '分享' } as Record<Action, string>)[value] }
function statusLabel(status: PublicationStatus) { return ({ published: '已发布', disabled: '已停用', archived: '已归档' } as const)[status] }
function statusType(status: PublicationStatus) { return status === 'published' ? 'success' : status === 'disabled' ? 'warning' : 'info' }
</script>

<template>
  <section class="workspace-page publications-page">
    <div class="page-heading">
      <div><h1>发布与版本</h1><p>管理公开地址的当前指针、不可变快照、停用和回滚。</p></div>
      <el-tag effect="plain">F13 · 前端演示</el-tag>
    </div>
    <el-alert title="本页不修改 DNS、不公开网站，也不生成真实分享地址；所有状态仅保留在当前内存。" type="warning" :closable="false" show-icon />

    <section class="publication-slot" aria-labelledby="current-publication-title">
      <div class="slot-address"><span>当前发布位置</span><h2 id="current-publication-title">{{ store.slot.domain }}/{{ store.slot.slug }}</h2><p>域名验证与 Host 映射等待 API13 接入</p></div>
      <dl class="slot-facts"><div><dt>位置版本</dt><dd>v{{ store.slot.version }}</dd></div><div><dt>配置快照</dt><dd>{{ current ? `v${current.snapshotVersion}` : '—' }}</dd></div><div><dt>当前状态</dt><dd><el-tag v-if="current" :type="statusType(current.status)" effect="dark">{{ statusLabel(current.status) }}</el-tag><span v-else>未发布</span></dd></div></dl>
      <div class="slot-actions"><el-button type="primary" @click="open('publish')">发布新版本</el-button><el-button v-if="current?.status === 'published'" @click="open('share', current)">分享</el-button><el-button v-if="current?.status === 'published'" type="warning" plain @click="open('disable', current)">停用</el-button><el-button v-if="current?.status === 'disabled'" type="success" plain @click="open('enable', current)">重新启用</el-button></div>
    </section>

    <div class="publication-grid">
      <el-card shadow="never" class="publication-configs">
        <template #header><div class="market-section-heading"><h2>可发布配置</h2><span>保存版本才可发布</span></div></template>
        <div class="config-list">
          <article v-for="config in store.configs" :key="config.id" :class="{ selected: selectedConfigId === config.id }"><button type="button" @click="selectedConfigId = config.id"><span><strong>{{ config.name }}</strong><small>{{ config.locale }} · {{ config.serviceRegion }}</small></span><el-tag effect="plain">配置 v{{ config.version }}</el-tag></button><p>更新时间 {{ config.updatedAt }}</p></article>
        </div>
        <el-alert title="编辑中的未保存内容不会进入发布快照。" type="info" :closable="false" />
      </el-card>

      <el-card shadow="never" class="publication-history">
        <template #header><div class="market-section-heading"><h2>发布历史</h2><span>{{ store.publications.length }} 条不可变记录</span></div></template>
        <el-table :data="sortedPublications" stripe>
          <el-table-column prop="id" label="记录" min-width="125" />
          <el-table-column prop="configName" label="页面配置" min-width="150" />
          <el-table-column label="快照" width="90"><template #default="{ row }">v{{ row.snapshotVersion }}</template></el-table-column>
          <el-table-column label="状态" width="105"><template #default="{ row }"><el-tag :type="statusType(row.status)" effect="plain">{{ statusLabel(row.status) }}</el-tag></template></el-table-column>
          <el-table-column prop="publishedAt" label="发布时间" min-width="150" />
          <el-table-column label="操作" width="155" fixed="right"><template #default="{ row }"><el-button v-if="row.id !== store.slot.currentPublicationId" link type="primary" @click="open('rollback', row)">回滚到此版本</el-button><span v-else class="current-record-label">当前指针</span></template></el-table-column>
        </el-table>
      </el-card>
    </div>

    <el-dialog :model-value="!!action" :title="action === 'publish' ? '发布新版本' : action === 'disable' ? '停用当前发布' : action === 'enable' ? '重新启用当前发布' : action === 'rollback' ? '创建回滚发布' : '分享公开页面'" width="min(560px, 94vw)" @close="close">
      <template v-if="action === 'publish'">
        <el-form label-position="top"><el-form-item label="页面配置"><el-select v-model="selectedConfigId" @change="captureConfigExpectation"><el-option v-for="config in store.configs" :key="config.id" :label="`${config.name}（v${config.version}）`" :value="config.id" /></el-select></el-form-item></el-form>
        <el-descriptions v-if="selectedConfig" :column="1" border><el-descriptions-item label="固定配置版本">v{{ expectation.configVersion }}</el-descriptions-item><el-descriptions-item label="期望位置版本">v{{ expectation.slotVersion }}</el-descriptions-item><el-descriptions-item label="发布路径">/{{ store.slot.slug }}</el-descriptions-item></el-descriptions>
      </template>
      <template v-else-if="action === 'rollback'"><p>将根据 <strong>{{ target?.id }}</strong> 的快照创建一条全新发布记录，历史记录不会被改写。</p><el-alert title="真实执行时会重新检查模板审核、域名、权限和配置版本。" type="info" :closable="false" /></template>
      <template v-else-if="action === 'share'">
        <div v-if="!shareResult" class="share-preview"><div class="qr-placeholder">二维码<br />等待 API13</div><p>只允许分享当前已发布记录。停用后相同地址应返回不可用状态。</p></div>
        <el-result v-else icon="info" title="分享信息等待后端生成" :sub-title="shareResult.url"><template #extra><el-tag effect="plain">{{ shareResult.qrStatus }}</el-tag></template></el-result>
      </template>
      <template v-else><p>对象：{{ target?.id }}</p><p>{{ action === 'disable' ? '停用后公开地址应不可访问，发布历史仍保留。' : '重新启用前必须复核模板、租户、域名和权限状态。' }}</p></template>
      <template #footer><el-button @click="close">关闭</el-button><el-button v-if="action" type="primary" @click="confirm">{{ action === 'share' ? '检查分享入口' : action === 'publish' ? '确认发布本地版本' : action === 'rollback' ? '确认创建回滚版本' : action === 'disable' ? '确认停用' : '确认重新启用' }}</el-button></template>
    </el-dialog>
  </section>
</template>
