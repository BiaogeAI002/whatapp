<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter, RouterLink } from 'vue-router'
import { ElAlert, ElButton, ElCard } from 'element-plus'
import { ApiError, api } from '@wa/api-client'

const route = useRoute()
const router = useRouter()
const token = ref(typeof route.query.token === 'string' ? route.query.token : '')
const password = ref('')
const busy = ref(false)
const error = ref('')

async function submit() {
  busy.value = true
  error.value = ''
  try {
    await api.confirmPasswordReset({
      token: token.value.trim(),
      new_password: password.value,
    })
    await router.push({ path: '/login', query: { reset: '1' } })
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : '密码重置失败，请重新申请。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <main class="auth-page">
    <section class="auth-brand-panel"><div><div class="brand"><span class="brand-mark">wa</span> WA Platform</div><h1>设置新的登录密码。</h1><p>成功后所有现有登录会话都会失效，需要重新登录。</p></div></section>
    <section class="auth-form-panel"><ElCard class="auth-card" shadow="never"><h2>重置密码</h2><ElAlert v-if="error" type="error" :closable="false">{{ error }}</ElAlert><form class="auth-form" @submit.prevent="submit"><label for="reset-token">重置令牌</label><input id="reset-token" v-model="token" autocomplete="one-time-code" required spellcheck="false" /><label for="reset-new-password">新密码</label><input id="reset-new-password" v-model="password" type="password" autocomplete="new-password" required /><ElButton native-type="submit" type="primary" :loading="busy">更新密码</ElButton></form><RouterLink class="text-center text-sm text-blue-600" to="/forgot-password">重新申请</RouterLink></ElCard></section>
  </main>
</template>
