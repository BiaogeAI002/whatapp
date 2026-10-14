<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { NAlert, NButton, NCard } from 'naive-ui'
import { ApiError, api } from '@wa/api-client'

const router = useRouter()
const tenantCode = ref('')
const username = ref('')
const password = ref('')
const remember = ref(false)
const busy = ref(false)
const error = ref('')
const challenge = ref('')
const challengeId = ref('')
const mfaCode = ref('')

async function submit() {
  error.value = ''
  challenge.value = ''
  busy.value = true
  try {
    const result = await api.loginTenant({
      tenant_code: tenantCode.value.trim(),
      username: username.value.trim(),
      password: password.value,
      remember: remember.value,
    })
    if ('tenant_code' in result.data) {
      await router.push('/')
    } else if (result.data.challenge_kind === 'mfa' && result.data.challenge_id) {
      challengeId.value = result.data.challenge_id
      challenge.value = '需要 MFA 验证，请输入认证器中的 6 位验证码。'
    } else {
      challenge.value = '需要先完成 MFA 绑定，请继续完成账号初始化。'
    }
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : '登录失败，请稍后重试。'
  } finally {
    busy.value = false
  }
}

async function verifyMfa() {
  error.value = ''
  busy.value = true
  try {
    await api.verifyTenantMfa({ challenge_id: challengeId.value, code: mfaCode.value.trim() })
    await router.push('/')
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : 'MFA 验证失败，请稍后重试。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <main class="flex min-h-screen items-center justify-center bg-slate-50 px-4 py-8">
    <NCard class="w-full max-w-md" title="登录">
      <form class="flex flex-col gap-4" @submit.prevent="submit">
        <div>
          <label class="mb-1 block text-sm font-medium" for="tenant-code">租户代码</label>
          <input id="tenant-code" v-model="tenantCode" name="tenant_code" type="text" autocomplete="organization" required spellcheck="false" enterkeyhint="next" class="w-full rounded border border-slate-300 px-3 py-2" />
        </div>
        <div>
          <label class="mb-1 block text-sm font-medium" for="username">用户名或邮箱</label>
          <input id="username" v-model="username" name="username" type="text" autocomplete="username" required spellcheck="false" enterkeyhint="next" class="w-full rounded border border-slate-300 px-3 py-2" />
        </div>
        <div>
          <label class="mb-1 block text-sm font-medium" for="current-password">密码</label>
          <input id="current-password" v-model="password" name="password" type="password" autocomplete="current-password" required enterkeyhint="done" class="w-full rounded border border-slate-300 px-3 py-2" />
        </div>
        <label class="flex items-center gap-2 text-sm">
          <input v-model="remember" type="checkbox" name="remember" />
          记住登录
        </label>
        <NAlert v-if="error" type="error" role="alert">{{ error }}</NAlert>
        <NAlert v-if="challenge" type="info" role="status">{{ challenge }}</NAlert>
        <template v-if="challengeId">
          <label class="mb-1 block text-sm font-medium" for="mfa-code">MFA 验证码</label>
          <input id="mfa-code" v-model="mfaCode" name="code" type="text" inputmode="numeric" autocomplete="one-time-code" required pattern="[0-9]{6,8}" maxlength="8" class="w-full rounded border border-slate-300 px-3 py-2" />
          <NButton type="primary" :loading="busy" @click="verifyMfa">验证并登录</NButton>
        </template>
        <NButton attr-type="submit" type="primary" :loading="busy">登录</NButton>
        <RouterLink class="text-center text-sm text-blue-600" to="/register">使用邀请注册</RouterLink>
      </form>
    </NCard>
  </main>
</template>
