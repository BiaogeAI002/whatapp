<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElAlert, ElButton, ElCard } from 'element-plus'
import { ApiError } from '@wa/api-client'
import { authStore } from '../authStore'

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
    const result = await authStore.login({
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
    await authStore.verifyMfa({ challenge_id: challengeId.value, code: mfaCode.value.trim() })
    await router.push('/')
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : 'MFA 验证失败，请稍后重试。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <main class="auth-page">
    <section class="auth-brand-panel"><div><div class="brand"><span class="brand-mark">wa</span> WA Platform</div><h1>把每一次客户互动，放回同一个工作台。</h1><p>企业连接、对话、客服与运营数据，在清晰的租户边界内协同工作。</p><div class="auth-points"><div class="auth-point"><span class="auth-dot"></span><span>官方企业连接状态清晰可见</span></div><div class="auth-point"><span class="auth-dot"></span><span>成员和权限按工作区严格隔离</span></div></div></div><small style="color:#bfdbfe">WA Platform · 管理端</small></section>
    <section class="auth-form-panel"><ElCard class="auth-card" shadow="never"><h2>登录工作区</h2><p class="auth-subtitle">使用管理员邀请的工作区凭据继续。</p><div class="auth-status"><ElAlert v-if="error" type="error" :closable="false" role="alert">{{ error }}</ElAlert><ElAlert v-if="challenge" type="info" :closable="false" role="status">{{ challenge }}</ElAlert></div><form class="auth-form" @submit.prevent="submit">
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
        <template v-if="challengeId">
          <label class="mb-1 block text-sm font-medium" for="mfa-code">MFA 验证码</label>
          <input id="mfa-code" v-model="mfaCode" name="code" type="text" inputmode="numeric" autocomplete="one-time-code" required pattern="[0-9]{6,8}" maxlength="8" class="w-full rounded border border-slate-300 px-3 py-2" />
          <ElButton type="primary" :loading="busy" @click="verifyMfa">验证并登录</ElButton>
        </template>
        <ElButton native-type="submit" type="primary" :loading="busy">登录</ElButton>
        <div class="flex justify-center gap-4 text-sm"><RouterLink class="text-blue-600" to="/forgot-password">忘记密码</RouterLink><RouterLink class="text-blue-600" to="/register">使用邀请注册</RouterLink></div>
        <RouterLink class="auth-demo-link" to="/">进入前端演示（无需后端）</RouterLink>
      </form></ElCard></section>
  </main>
</template>
