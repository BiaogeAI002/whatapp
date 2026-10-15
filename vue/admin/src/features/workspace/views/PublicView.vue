<script setup lang="ts">
import { ref } from 'vue'
const view = ref('服务')
const consent = ref(false)
const inquiry = ref('')
const messages = ref<string[]>([])
function send() { if (inquiry.value.trim()) { messages.value.push(inquiry.value.trim()); inquiry.value = '' } }
</script>
<template>
  <section><div class="page-heading"><div><h1>公开站点预览</h1><p>固定结构的响应式页面；咨询只保留在当前页面。</p></div><el-tag>F14 · 本地预览</el-tag></div>
    <div class="public-site"><header><strong>示例企业</strong><nav><button v-for="item in ['服务','帮助','画廊','联系我们']" :key="item" :class="{active:view===item}" @click="view = item">{{ item }}</button></nav></header>
      <main><template v-if="view === '服务'"><h1>让客户更容易找到你</h1><p>网站服务模板示例。企业介绍、服务说明和联系方式将在配置完成后展示。</p><div class="public-cards"><article v-for="item in ['产品咨询','服务支持','合作联系']" :key="item"><h2>{{ item }}</h2><p>查看服务说明，或通过本站咨询与团队联系。</p><el-button @click="view = '联系我们'">联系团队</el-button></article></div></template>
      <template v-else-if="view === '帮助'"><h1>帮助中心</h1><el-collapse><el-collapse-item title="如何联系企业？" name="1">使用本站咨询入口，不收集外部账号密码或验证码。</el-collapse-item><el-collapse-item title="隐私与分析" name="2">必要咨询和可选分析分开，撤回分析不影响咨询。</el-collapse-item></el-collapse></template>
      <template v-else-if="view === '画廊'"><h1>服务画廊</h1><div class="public-cards"><article v-for="item in ['企业介绍','产品展示','服务案例']" :key="item"><div class="media-placeholder">素材待配置</div><h2>{{ item }}</h2></article></div></template>
      <template v-else><h1>联系我们</h1><p>本地咨询演示，不会投递给客服。</p><el-input v-model="inquiry" type="textarea" :rows="4" aria-label="咨询内容" /><el-button type="primary" class="page-notice" :disabled="!inquiry.trim()" @click="send">添加本地咨询</el-button><p v-for="(message,i) in messages" :key="i" class="preview-message">{{ message }}</p></template></main>
      <footer><el-checkbox v-model="consent">允许可选访问分析（仅界面演示，无采集）</el-checkbox><p>隐私政策 · 服务条款 · 本站咨询</p></footer>
    </div>
  </section>
</template>
