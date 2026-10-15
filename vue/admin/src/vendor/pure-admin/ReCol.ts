// Adapted from pure-admin/vue-pure-admin v7.0.0 src/components/ReCol/index.ts.
// MIT License, Copyright (c) 2020-present, pure-admin. See LICENSE.
import { ElCol } from 'element-plus'
import { h, defineComponent } from 'vue'

export default defineComponent({
  name: 'ReCol',
  props: { value: { type: Number, default: 24 } },
  render() {
    const val = this.value
    return h(ElCol, { xs: val, sm: val, md: val, lg: val, xl: val, ...this.$attrs }, { default: () => this.$slots.default?.() })
  },
})
