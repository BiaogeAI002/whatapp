<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
const step = ref('profile')
const value = ref('')
function check() { ElMessage.info('这是前端流程占位，未调用认证/改密接口，请勿输入真实秘密。') }
</script>
<template>
  <section><div class="page-heading"><div><h1>账号与安全</h1><p>个人资料、MFA首次绑定、密码重置与登录渠道。</p></div><el-tag>F01 · 待对接</el-tag></div>
    <el-card shadow="never"><el-tabs v-model="step"><el-tab-pane label="个人资料" name="profile" /><el-tab-pane label="MFA绑定" name="mfa" /><el-tab-pane label="密码重置" name="password" /><el-tab-pane label="登录渠道" name="channels" /></el-tabs>
      <el-form label-position="top" class="settings-form"><template v-if="step === 'profile'"><el-form-item label="显示名称"><el-input model-value="前端演示用户" disabled /></el-form-item><el-form-item label="邮箱"><el-input model-value="demo@example.test" disabled /></el-form-item><el-tag>仅前端演示视角</el-tag></template>
      <template v-else-if="step === 'mfa'"><el-steps :active="0" simple><el-step title="获取挑战" /><el-step title="扫描认证器" /><el-step title="确认验证码" /></el-steps><el-empty description="真实二维码和密钥只能由绑定接口一次性返回" :image-size="90" /><el-form-item label="演示验证码"><el-input v-model="value" maxlength="8" /></el-form-item><el-button @click="check">检查确认入口</el-button></template>
      <template v-else-if="step === 'password'"><el-form-item label="邮箱 / 重置令牌"><el-input v-model="value" placeholder="仅演示，不输入真实令牌" /></el-form-item><el-button @click="check">请求重置入口</el-button><el-button @click="check">确认改密入口</el-button></template>
      <template v-else><el-alert title="邮箱 / 短信 / OAuth / 图形验证码尚未启用" :closable="false" /><el-button disabled>短信登录</el-button><el-button disabled>OAuth</el-button></template></el-form>
    </el-card>
  </section>
</template>
