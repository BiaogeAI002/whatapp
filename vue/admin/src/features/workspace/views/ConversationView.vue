<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
const route = useRoute()
const support = computed(() => route.path === '/customer-service')
const query = ref('')
const selected = ref(0)
const draft = ref('')
const threads = ref([
  { name: '示例客户 · 产品咨询', state: '待处理', messages: [{ text: '你好，想了解你们的服务。', outgoing: false }] },
  { name: '示例客户 · 售后咨询', state: '待处理', messages: [{ text: '可以帮我查看一下进度吗？', outgoing: false }] },
  { name: '示例访客 · 网站留言', state: '未读', messages: [{ text: '请问客服什么时候在线？', outgoing: false }] },
])
const thread = computed(() => threads.value[selected.value]!)
const visible = computed(() => threads.value.map((item, i) => ({ ...item, i })).filter(item => item.name.includes(query.value)))
function send() { if (!draft.value.trim()) return; thread.value.messages.push({ text: draft.value.trim(), outgoing: true }); draft.value = '' }
function pending(label: string) { ElMessage.info(`${label}待后端接入，本次不会影响真实会话。`) }
</script>
<template>
  <section><div class="page-heading"><div><h1>{{ support ? '网站客服' : '消息工作台' }}</h1><p>本地消息演示，不发送外部消息。连接状态、已读及回执待接入。</p></div><el-tag>前端演示</el-tag></div>
    <el-card shadow="never" :body-style="{padding:'0'}"><div class="conversation-grid">
      <aside class="thread-list"><el-select model-value="demo" aria-label="选择连接"><el-option value="demo" label="演示连接 / 本站客服" /></el-select><el-input v-model="query" placeholder="搜索对话" aria-label="搜索对话" clearable /><button v-for="item in visible" :key="item.i" class="thread-button" :class="{selected:selected===item.i}" @click="selected = item.i"><strong>{{ item.name }}</strong><span>{{ item.state }}</span></button><el-empty v-if="!visible.length" description="没有匹配对话" :image-size="50" /></aside>
      <div class="chat-area"><header><strong>{{ thread.name }}</strong><div><el-button v-for="label in support ? ['接手','转交','关闭'] : ['关注','归档','标记已读']" :key="label" link type="primary" @click="pending(label)">{{ label }}</el-button></div></header><div class="message-list"><div v-for="(message,i) in thread.messages" :key="i" class="message" :class="{outgoing:message.outgoing}">{{ message.text }}<small>{{ message.outgoing ? '仅本地草稿消息' : '虚构示例消息' }}</small></div></div><div class="composer"><div><el-button size="small" @click="draft = '您好，感谢咨询。请告诉我们您需要了解的内容。'">插入话术</el-button><el-button size="small" @click="pending('翻译')">翻译</el-button><el-button size="small" @click="pending('媒体')">媒体</el-button></div><el-input v-model="draft" type="textarea" :rows="3" placeholder="输入本地演示消息" aria-label="消息草稿" maxlength="4096" @keydown.enter.exact.prevent="send" /><div class="composer-footer"><span>Enter 添加消息 · Shift+Enter 换行</span><el-button type="primary" :disabled="!draft.trim()" @click="send">添加本地消息</el-button></div></div></div>
      <aside class="contact-panel"><h3>客户详情</h3><el-descriptions :column="1"><el-descriptions-item label="身份">虚构客户</el-descriptions-item><el-descriptions-item label="渠道">{{ support ? '本站咨询' : '企业消息' }}</el-descriptions-item><el-descriptions-item label="同意">待后端读取</el-descriptions-item><el-descriptions-item label="负责人">演示成员</el-descriptions-item></el-descriptions><el-alert title="尚未连接真实渠道" type="info" :closable="false" /></aside>
    </div></el-card>
  </section>
</template>
