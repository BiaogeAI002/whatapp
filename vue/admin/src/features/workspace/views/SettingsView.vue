<script setup lang="ts">
import { reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
const tab = ref('品牌')
const form = reactive({ name: 'WA 工作空间', description: '企业客户运营工作台', footer: '联系我们', footerLink: '' })
const candidate = ref(false)
function save() { candidate.value = true; ElMessage.success('本地候选已保存，尚未激活到真实系统') }
</script>
<template>
  <section><div class="page-heading"><div><h1>品牌与系统设置</h1><p>候选配置、验证、激活和回滚各自独立。</p></div><el-tag>F19 · 前端演示</el-tag></div>
    <el-card shadow="never"><el-tabs v-model="tab"><el-tab-pane v-for="item in ['品牌','安全与登录','消息渠道','翻译','邮件','短信','存储']" :key="item" :name="item" :label="item" /></el-tabs>
      <div class="two-columns"><el-form label-position="top">
        <template v-if="tab === '品牌'"><el-form-item label="系统名称"><el-input v-model="form.name" maxlength="80" /></el-form-item><el-form-item label="描述"><el-input v-model="form.description" type="textarea" /></el-form-item><el-form-item label="Logo / Favicon"><input type="file" accept="image/png,image/jpeg,image/webp" aria-label="选择品牌素材" /><small>上传、扫描和派生转换待后端接入。</small></el-form-item><el-form-item label="页脚文字"><el-input v-model="form.footer" /></el-form-item><el-form-item label="页脚链接"><el-input v-model="form.footerLink" placeholder="https://" /></el-form-item></template>
        <template v-else><el-form-item label="供应商 / 策略"><el-input placeholder="待批准的配置字段" disabled /></el-form-item><el-form-item label="秘密配置"><el-input type="password" placeholder="后端接入后仅写入，不回显" disabled /></el-form-item><el-alert title="分类入口已预留，具体配置合同与供应商待确认。" type="info" :closable="false" /></template>
        <div class="table-actions"><el-button type="primary" @click="save">保存本地候选</el-button><el-button disabled>验证</el-button><el-button disabled>激活</el-button><el-button @click="candidate = false">取消候选</el-button></div>
      </el-form><div class="brand-preview"><span class="brand-mark">wa</span><h2>{{ form.name }}</h2><p>{{ form.description }}</p><hr /><small>{{ form.footer }}</small><el-tag class="page-notice">{{ candidate ? '本地候选预览' : '编辑预览' }}</el-tag><p>候选版本和配置测试任务待后端接入。</p></div></div>
    </el-card>
  </section>
</template>
