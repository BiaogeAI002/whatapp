<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { platformAuthStore } from '../platformAuthStore'

const emit = defineEmits<{ authenticated: [] }>()
const open = ref(false)
const email = ref('')
const password = ref('')
const code = ref('')
const challengeId = ref('')
const error = ref('')

onMounted(async () => {
  try {
    if (platformAuthStore.status === 'unknown') await platformAuthStore.initialize()
    if (platformAuthStore.status === 'authenticated') emit('authenticated')
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : '平台会话检查失败'
  }
})

async function login() {
  error.value = ''
  challengeId.value = ''
  code.value = ''
  try {
    const result = await platformAuthStore.login({ email: email.value, password: password.value })
    challengeId.value = result.data.challenge_id ?? ''
    if (!challengeId.value) throw new Error('平台登录未返回 MFA challenge')
  } catch (caught) { error.value = caught instanceof Error ? caught.message : '平台登录失败' }
}

async function verify() {
  error.value = ''
  try {
    await platformAuthStore.verifyMfa({ challenge_id: challengeId.value, code: code.value })
    open.value = false
    emit('authenticated')
    ElMessage.success('平台会话已建立')
  } catch (caught) { error.value = caught instanceof Error ? caught.message : '平台 MFA 验证失败' }
}

async function logout() {
  await platformAuthStore.logout()
  ElMessage.success('平台会话已退出')
}
</script>

<template>
  <div class="table-actions">
    <el-tag v-if="platformAuthStore.status === 'authenticated'" type="success" data-test="platform-status-tag">平台 P 会话已建立</el-tag>
    <el-button v-if="platformAuthStore.status !== 'authenticated'" type="primary" @click="open = true">平台登录</el-button>
    <el-button v-else link @click="logout" data-test="logout-btn">退出平台会话</el-button>
    <el-dialog v-model="open" title="平台管理员登录" width="min(460px, 94vw)">
      <el-alert v-if="error" :title="error" type="error" :closable="false" class="page-notice" />
      <el-form v-if="!challengeId" label-position="top" @submit.prevent="login">
        <el-form-item label="平台邮箱" required><el-input v-model="email" type="email" autocomplete="username" /></el-form-item>
        <el-form-item label="密码" required><el-input v-model="password" type="password" autocomplete="current-password" show-password /></el-form-item>
        <el-button native-type="submit" type="primary">登录并进入 MFA</el-button>
      </el-form>
      <el-form v-else label-position="top" @submit.prevent="verify">
        <el-alert title="平台登录需要 MFA 验证。" type="info" :closable="false" />
        <el-form-item label="MFA 验证码" required><el-input v-model="code" inputmode="numeric" autocomplete="one-time-code" /></el-form-item>
        <el-button native-type="submit" type="primary">验证平台会话</el-button>
      </el-form>
    </el-dialog>
  </div>
</template>
