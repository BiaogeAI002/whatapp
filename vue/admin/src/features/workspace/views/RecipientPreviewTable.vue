<script setup lang="ts">
import type { CampaignRecipientPreviewView } from '@wa/api-client'

defineProps<{
  campaignId: string
  source: CampaignRecipientPreviewView[]
  nextCursor: string | null
  loading: boolean
}>()

const emit = defineEmits<{
  'load-next': []
}>()

function variableEntries(row: CampaignRecipientPreviewView) {
  return Object.entries(row.variables)
}
</script>

<template>
  <el-card shadow="never" class="preview-card">
    <template #header>
      <div class="preview-heading">
        <strong>收件人预览</strong>
        <span>固定自最近一次预检，不触达联系人。</span>
      </div>
    </template>

    <el-skeleton v-if="loading" :rows="4" animated />
    <el-empty
      v-else-if="!source.length"
      description="当前预检没有可预览收件人"
    />
    <el-table v-else :data="source" stripe>
      <el-table-column label="联系人" min-width="190">
        <template #default="{ row }">
          <strong>{{ row.display_name }}</strong>
          <small>{{ row.phone_masked }}</small>
        </template>
      </el-table-column>
      <el-table-column label="资格" width="110">
        <template #default="{ row }">
          <span
            class="eligibility-pill"
            :class="`is-${row.eligibility}`"
          >
            {{ row.eligibility }}
          </span>
        </template>
      </el-table-column>
      <el-table-column prop="reason_code" label="原因" min-width="150" />
      <el-table-column label="固定变量" min-width="220">
        <template #default="{ row }">
          <div v-if="variableEntries(row).length" class="preview-vars">
            <span
              v-for="[key, value] in variableEntries(row)"
              :key="key"
              class="preview-var"
            >
              {{ key }}={{ value }}
            </span>
          </div>
          <span v-else>—</span>
        </template>
      </el-table-column>
      <el-table-column label="缺失变量" min-width="150">
        <template #default="{ row }">
          {{ row.missing_variables.join(', ') || '—' }}
        </template>
      </el-table-column>
      <el-table-column label="快照哈希" min-width="280">
        <template #default="{ row }">
          <code class="preview-hash">{{ row.snapshot_hash }}</code>
        </template>
      </el-table-column>
    </el-table>

    <div v-if="nextCursor" class="preview-pagination">
      <el-button
        data-test="preview-next"
        :loading="loading"
        @click="emit('load-next')"
      >
        下一页
      </el-button>
    </div>
  </el-card>
</template>

<style scoped>
.preview-card {
  margin-top: 16px;
}

.preview-heading {
  display: flex;
  align-items: baseline;
  gap: 10px;
}

.preview-heading span,
small {
  color: var(--el-text-color-secondary);
}

small {
  display: block;
  margin-top: 2px;
}

.preview-vars {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.preview-var {
  padding: 2px 7px;
  border: 1px solid #93c5fd;
  border-radius: 999px;
  background: #eff6ff;
  color: #1d4ed8;
  font-size: 12px;
  font-weight: 600;
}

.eligibility-pill {
  display: inline-flex;
  padding: 2px 8px;
  border-radius: 999px;
  color: #fff;
  font-size: 12px;
  font-weight: 700;
}

.eligibility-pill.is-eligible {
  background: #15803d;
}

.eligibility-pill.is-suppressed {
  background: #b91c1c;
}

.eligibility-pill.is-pending {
  background: #b45309;
}

.preview-hash {
  overflow-wrap: anywhere;
  font-size: 12px;
}

.preview-pagination {
  display: flex;
  justify-content: flex-end;
  padding-top: 16px;
}
</style>
