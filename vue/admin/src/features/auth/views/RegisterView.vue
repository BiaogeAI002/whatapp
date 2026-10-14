<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NAlert, NButton, NCard } from 'naive-ui'
import { ApiError, api } from '@wa/api-client'

const route = useRoute()
const router = useRouter()
const invitationToken = ref(typeof route.query.token === 'string' ? route.query.token : '')
const loginName = ref('')
const password = ref('')
const busy = ref(false)
const error = ref('')

async function submit() {
  error.value = ''
  busy.value = true
  try {
    await api.acceptInvitation({
      invitation_token: invitationToken.value.trim(),
      login_name: loginName.value.trim() || null,
      new_password: password.value,
    })
    await router.push({ path: '/login', query: { registered: '1' } })
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : '注册失败，请稍后重试。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <main class="flex min-h-screen items-center justify-center bg-slate-50 px-4 py-8">
    <NCard class="w-full max-w-md" title="接受邀请并注册">
      <form class="flex flex-col gap-4" @submit.prevent="submit">
        <div>
          <label class="mb-1 block text-sm font-medium" for="invitation-token">邀请令牌</label>
          <input id="invitation-token" v-model="invitationToken" name="invitation_token" type="text" autocomplete="one-time-code" required spellcheck="false" class="w-full rounded border border-slate-300 px-3 py-2" />
        </div>
        <div>
          <label class="mb-1 block text-sm font-medium" for="login-name">登录名（可选）</label>
          <input id="login-name" v-model="loginName" name="login_name" type="text" autocomplete="username" spellcheck="false" class="w-full rounded border border-slate-300 px-3 py-2" />
        </div>
        <div>
          <label class="mb-1 block text-sm font-medium" for="new-password">设置密码</label>
          <input id="new-password" v-model="password" name="new_password" type="password" autocomplete="new-password" required enterkeyhint="done" class="w-full rounded border border-slate-300 px-3 py-2" />
        </div>
        <NAlert v-if="error" type="error" role="alert">{{ error }}</NAlert>
        <NButton attr-type="submit" type="primary" :loading="busy">创建账号</NButton>
        <RouterLink class="text-center text-sm text-blue-600" to="/login">返回登录</RouterLink>
      </form>
    </NCard>
  </main>
</template>
