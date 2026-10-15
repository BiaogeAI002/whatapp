<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElAlert, ElButton, ElCard } from 'element-plus'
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
  <main class="auth-page">
    <section class="auth-brand-panel"><div><div class="brand"><span class="brand-mark">wa</span> WA Platform</div><h1>接受邀请，开始管理你的工作区。</h1><p>注册只通过管理员发出的邀请完成，租户归属、角色和安全策略由服务端统一校验。</p></div><small style="color:#bfdbfe">安全注册 · 邀请制</small></section>
    <section class="auth-form-panel"><ElCard class="auth-card" shadow="never"><h2>创建工作区账号</h2><p class="auth-subtitle">填写邀请信息并设置你的登录密码。</p><div class="auth-status"><ElAlert v-if="error" type="error" :closable="false" role="alert">{{ error }}</ElAlert></div><form class="auth-form" @submit.prevent="submit">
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
        <ElButton native-type="submit" type="primary" :loading="busy">创建账号</ElButton>
        <RouterLink class="text-center text-sm text-blue-600" to="/login">返回登录</RouterLink>
        <RouterLink class="auth-demo-link" to="/">浏览前端演示</RouterLink>
      </form></ElCard></section>
  </main>
</template>
