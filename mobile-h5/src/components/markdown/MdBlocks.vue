<script setup lang="ts">
/**
 * 结构化 Markdown 块渲染（对齐小程序 pages/agent/index.wxml 的 bubble-blocks 分支）
 * 支持：标题 / 段落 / 列表(两层) / 表格(默认8行可展开) / 代码块 / 引用 / 分隔线
 * 超过 60 块默认折叠，可「展开全文」。
 */
import { computed, ref } from 'vue'
import MdInline from './MdInline.vue'
import type { MdBlock } from '@/utils/markdown'

const props = defineProps<{ blocks: MdBlock[] }>()

const COLLAPSED_BLOCKS = 60
const COLLAPSED_TABLE_ROWS = 8

const expandedAll = ref(false)
const expandedTables = ref<Record<number, boolean>>({})

const visibleBlocks = computed(() =>
  expandedAll.value ? props.blocks : props.blocks.slice(0, COLLAPSED_BLOCKS),
)

function tableRows(block: Extract<MdBlock, { type: 'table' }>, blockIndex: number) {
  return expandedTables.value[blockIndex] ? block.rows : block.rows.slice(0, COLLAPSED_TABLE_ROWS)
}

function toggleTable(blockIndex: number) {
  expandedTables.value = {
    ...expandedTables.value,
    [blockIndex]: !expandedTables.value[blockIndex],
  }
}
</script>

<template>
  <div class="md-blocks">
    <template v-for="(block, bi) in visibleBlocks" :key="bi">
      <!-- 标题 -->
      <div v-if="block.type === 'heading'" class="md-heading" :class="`md-heading-${block.level}`">
        <MdInline :segments="block.segments" />
      </div>

      <!-- 段落 -->
      <p v-else-if="block.type === 'paragraph'" class="md-paragraph">
        <MdInline :segments="block.segments" />
      </p>

      <!-- 列表 -->
      <div v-else-if="block.type === 'list'" class="md-list">
        <div
          v-for="(li, liIndex) in block.items"
          :key="liIndex"
          class="md-list-row"
          :class="{ 'md-list-depth-1': li.depth }"
        >
          <span class="md-list-marker">{{ block.ordered ? `${liIndex + 1}.` : '•' }}</span>
          <div class="md-list-text"><MdInline :segments="li.segments" /></div>
        </div>
      </div>

      <!-- 表格 -->
      <div v-else-if="block.type === 'table'" class="md-table-wrap">
        <div class="md-table-scroll">
          <table class="md-table">
            <thead>
              <tr class="md-tr md-thead">
                <th v-for="(cell, ci) in block.header" :key="ci" class="md-td md-th">
                  <MdInline :segments="cell" />
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(row, ri) in tableRows(block, bi)" :key="ri" class="md-tr">
                <td v-for="(cell, ci) in row" :key="ci" class="md-td">
                  <MdInline :segments="cell" />
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <button
          v-if="block.rows.length > COLLAPSED_TABLE_ROWS"
          type="button"
          class="md-table-toggle"
          @click="toggleTable(bi)"
        >
          {{ expandedTables[bi] ? '收起表格' : `展开全部 ${block.rows.length} 行` }}
        </button>
      </div>

      <!-- 代码块 -->
      <div v-else-if="block.type === 'code'" class="md-code-wrap">
        <pre class="md-code-block"><code>{{ block.text }}</code></pre>
      </div>

      <!-- 引用 -->
      <blockquote v-else-if="block.type === 'quote'" class="md-quote">
        <MdInline :segments="block.segments" />
      </blockquote>

      <!-- 分隔线 -->
      <hr v-else-if="block.type === 'hr'" class="md-hr" />
    </template>

    <button
      v-if="blocks.length > COLLAPSED_BLOCKS"
      type="button"
      class="md-expand"
      @click="expandedAll = !expandedAll"
    >
      {{ expandedAll ? '收起全文' : '展开全文' }}
    </button>
  </div>
</template>

<style scoped>
.md-blocks {
  display: block;
  width: 100%;
}
.md-paragraph {
  margin: 0 0 6px;
  font-size: 15px;
  line-height: 1.65;
  color: #243447;
  white-space: pre-wrap;
  word-break: break-word;
}
.md-paragraph:last-child {
  margin-bottom: 0;
}
.md-heading {
  margin: 9px 0 5px;
  font-weight: 700;
  line-height: 1.35;
  color: #11131a;
}
.md-heading-1 {
  font-size: 17px;
}
.md-heading-2 {
  font-size: 15.5px;
}
.md-heading-3,
.md-heading-4,
.md-heading-5,
.md-heading-6 {
  font-size: 14px;
  font-weight: 600;
}
.md-list {
  margin: 2px 0 6px;
}
.md-list-row {
  display: flex;
  align-items: flex-start;
  gap: 5px;
  font-size: 15px;
  line-height: 1.65;
  color: #243447;
}
.md-list-depth-1 {
  padding-left: 12px;
}
.md-list-marker {
  flex: none;
  color: #8a94a6;
  font-size: 15px;
  line-height: 1.65;
}
.md-list-text {
  flex: 1;
  min-width: 0;
  white-space: pre-wrap;
  word-break: break-word;
}
.md-table-wrap {
  width: 100%;
  margin: 4px 0 8px;
}
.md-table-scroll {
  width: 100%;
  overflow-x: auto;
}
.md-table {
  border-collapse: collapse;
  border-top: 1px solid rgba(17, 19, 26, 0.1);
}
.md-tr {
  display: table-row;
}
.md-td {
  padding: 5px 8px;
  font-size: 13px;
  line-height: 1.5;
  border-bottom: 1px solid rgba(17, 19, 26, 0.08);
  border-right: 1px solid rgba(17, 19, 26, 0.08);
  white-space: nowrap;
  color: #243447;
  text-align: left;
}
.md-td:last-child {
  border-right: 0;
}
.md-th {
  font-weight: 600;
  background: rgba(17, 19, 26, 0.04);
}
.md-table-toggle {
  display: block;
  padding: 5px 0 1px;
  border: none;
  background: transparent;
  font-family: inherit;
  font-size: 12px;
  color: #3b8cff;
  cursor: pointer;
}
.md-code-wrap {
  margin: 4px 0 8px;
  border-radius: 8px;
  background: rgba(17, 19, 26, 0.05);
  overflow-x: auto;
}
.md-code-block {
  margin: 0;
  padding: 8px 10px;
  font-family: 'SFMono-Regular', Consolas, monospace;
  font-size: 12.5px;
  line-height: 1.5;
  white-space: pre;
  color: #243447;
}
.md-quote {
  margin: 4px 0 8px;
  padding-left: 9px;
  border-left: 3px solid rgba(17, 19, 26, 0.14);
  color: #65737d;
  font-size: 14px;
  line-height: 1.65;
  white-space: pre-wrap;
}
.md-hr {
  height: 1px;
  margin: 8px 0;
  border: none;
  background: rgba(17, 19, 26, 0.1);
}
.md-expand {
  display: block;
  width: 100%;
  padding: 8px 0 2px;
  border: none;
  background: transparent;
  font-family: inherit;
  font-size: 12.5px;
  color: #7a8b9a;
  cursor: pointer;
}
</style>
