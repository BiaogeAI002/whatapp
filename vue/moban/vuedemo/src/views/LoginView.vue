<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { NButton, NCard } from 'naive-ui'
import { VersionBadge } from '@wa/ui'
import { api } from '@wa/api-client'

const version = ref('')
const error = ref('')

onMounted(async () => {
  try {
    version.value = (await api.getVersion()).service_version
  } catch {
    error.value = '后端未连接'
  }
})
</script>

<template>
  <div class="flex min-h-screen items-center justify-center">
    <NCard title="登录（骨架占位）">
      <div class="flex flex-col gap-4">
        <NButton type="primary">登录</NButton>
        <p>
          服务版本：<VersionBadge :version="version || '…'" />
          <span v-if="error" class="text-red-500">{{ error }}</span>
        </p>
      </div>
    </NCard>
  </div>
</template>
