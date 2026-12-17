<script setup lang="ts">
/**
 * Markdown 行内片段渲染（对齐小程序 bubble-blocks 内的 seg 分支）：
 * cite=来源角标 / bold=加粗 / code=行内代码 / 其余为普通文本
 */
import type { MdInline } from '@/utils/markdown'

defineProps<{ segments: MdInline[] }>()
</script>

<template>
  <template v-for="(seg, i) in segments" :key="i">
    <sup v-if="seg.cite" class="md-cite">{{ seg.text }}</sup>
    <strong v-else-if="seg.bold" class="md-bold">{{ seg.text }}</strong>
    <code v-else-if="seg.code" class="md-inline-code">{{ seg.text }}</code>
    <template v-else>{{ seg.text }}</template>
  </template>
</template>

<style scoped>
.md-bold {
  font-weight: 600;
  color: #11131a;
}
.md-inline-code {
  font-family: 'SFMono-Regular', Consolas, monospace;
  font-size: 13px;
  line-height: 1.5;
  padding: 1px 5px;
  border-radius: 4px;
  background: rgba(17, 19, 26, 0.06);
  color: #243447;
}
.md-cite {
  display: inline-block;
  padding: 0 3px;
  margin: 0 1px;
  border-radius: 4px;
  background: rgba(17, 19, 26, 0.06);
  color: #5b6472;
  font-size: 10px;
  font-weight: 600;
  line-height: 1.5;
  vertical-align: super;
}
</style>
