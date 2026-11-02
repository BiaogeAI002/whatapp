<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink } from 'vue-router'
import { ElAlert, ElButton, ElCard } from 'element-plus'
import { ApiError, api } from '@wa/api-client'

const tenantCode = ref('')
const email = ref('')
const busy = ref(false)
const submitted = ref(false)
const error = ref('')

async function submit() {
  busy.value = true
  error.value = ''
  try {
    await api.requestPasswordReset({
      tenant_code: tenantCode.value.trim(),
      email: email.value.trim(),
    })
    submitted.value = true
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : '请求失败，请稍后重试。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <main class="auth-page">
    <section class="auth-brand-panel"><div><div class="brand"><span class="brand-mark">wa</span> WA Platform</div><h1>找回工作区访问。</h1><p>系统不会透露账号是否存在；只有有效账号会收到短时重置邮件。</p></div></section>
    <section class="auth-form-panel"><ElCard class="auth-card" shadow="never"><h2>请求密码重置</h2><p class="auth-subtitle">输入租户代码和账号邮箱。</p><ElAlert v-if="error" type="error" :closable="false">{{ error }}</ElAlert><ElAlert v-if="submitted" type="success" :closable="false">如果账号有效，重置邮件已进入投递队列。请检查邮箱。</ElAlert><form v-else class="auth-form" @submit.prevent="submit"><label for="reset-tenant">租户代码</label><input id="reset-tenant" v-model="tenantCode" autocomplete="organization" required /><label for="reset-email">邮箱</label><input id="reset-email" v-model="email" type="email" autocomplete="email" required /><ElButton native-type="submit" type="primary" :loading="busy">发送重置邮件</ElButton></form><RouterLink class="text-center text-sm text-blue-600" to="/login">返回登录</RouterLink></ElCard></section>
  </main>
</template>
