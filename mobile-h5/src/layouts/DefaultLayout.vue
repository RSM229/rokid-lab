<script setup lang="ts">
/**
 * 默认布局（2026-12-17 对齐小程序结构改造）
 * 对齐小程序 tab-bar 五格：待办事项 / 工作记录 / 工作台 / 资料库 / 我
 * - 底部自绘玻璃质感 tabbar（半透明 + blur + 顶线 + 激活渐变块）
 * - 顶部导航：非 tab 页显示返回；工作台（/agent）为全屏对话页，不显示导航栏
 * - 「更多功能」ActionSheet 保留在顶栏右侧，承接影像/文书/隐患/巡检/台账等二级页入口
 */
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useAppStore } from '@/stores/app'
import { hapticLight } from '@/utils/haptic'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const appStore = useAppStore()

const title = computed(() => (route.meta.title as string) || '智监随行')

type TabKey = 'todo' | 'work' | 'agent' | 'kb' | 'mine'
interface TabDef {
  key: TabKey
  label: string
  to: string
}
// 顺序与小程序一致：工作台居中（第 3 格）
const tabs: TabDef[] = [
  { key: 'todo', label: '任务清单', to: '/tasks' },
  { key: 'work', label: '现场日志', to: '/work-records' },
  { key: 'agent', label: '智能助手', to: '/agent' },
  { key: 'kb', label: '规范中心', to: '/knowledge' },
  { key: 'mine', label: '个人中心', to: '/profile' },
]

// 命中的 tab（路径本身或其子路径）→ 高亮
const activeTab = computed<TabKey | ''>(() => {
  const hit = tabs.find((t) => route.path === t.to || route.path.startsWith(`${t.to}/`))
  return hit?.key ?? ''
})
// 是否 tab 顶层页（tab 页不显示返回按钮）
const isTabPage = computed(() => tabs.some((t) => route.path === t.to))
// 工作台对话页：无顶部导航（页面自带透明 nav）
const isAgent = computed(() => route.path === '/agent')
const showNav = computed(() => !isAgent.value)
const showBack = computed(() => !isTabPage.value && !isAgent.value)

function onTabClick(tab: TabDef) {
  hapticLight()
  if (route.path !== tab.to) router.push(tab.to)
}

function onBack() {
  hapticLight()
  router.back()
}

// 更多功能（二级入口，保留原快捷入口 + 补充影像/隐患）
const showMoreSheet = ref(false)
const moreActions = [
  { name: '拍照留档', path: '/images/capture' },
  { name: '现场影像', path: '/images' },
  { name: '工程文书', path: '/documents' },
  { name: '问题整改', path: '/hazards' },
  { name: 'AI 巡检', path: '/inspection' },
  { name: '台账查询', path: '/ledger' },
  { name: '验收流程指引', path: '/knowledge/guide' },
  { name: '消息通知', path: '/notifications' },
]

function onMenu() {
  hapticLight()
  showMoreSheet.value = true
}

function onMoreSelect(action: { name: string }) {
  const target = moreActions.find((a) => a.name === action.name)
  if (target) router.push(target.path)
}
</script>

<template>
  <div class="default-layout">
    <van-nav-bar
      v-if="showNav"
      :title="title"
      fixed
      placeholder
      safe-area-inset-top
      :left-arrow="showBack"
      :left-text="showBack ? '返回' : ''"
      @click-left="onBack"
      right-icon="bars"
      @click-right="onMenu"
    >
      <template v-if="!showBack" #left>
        <van-icon name="shop-o" />
        <span class="nav-shop">{{ auth.user?.project_name || '监理平台' }}</span>
      </template>
    </van-nav-bar>

    <main class="layout-main" :class="{ 'is-agent': isAgent }">
      <router-view v-slot="{ Component }">
        <keep-alive :include="['Agent']">
          <component :is="Component" />
        </keep-alive>
      </router-view>
    </main>

    <!-- 自绘玻璃底栏（对齐小程序 tab-bar） -->
    <nav class="tabbar" role="tablist">
      <button
        v-for="tab in tabs"
        :key="tab.key"
        type="button"
        role="tab"
        class="tab-item"
        :class="{ active: activeTab === tab.key }"
        :aria-selected="activeTab === tab.key"
        @click="onTabClick(tab)"
      >
        <span class="tab-icon-wrap">
          <svg class="tab-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <!-- 待办事项 -->
            <template v-if="tab.key === 'todo'">
              <path d="M8 6h13M8 12h13M8 18h13" />
              <path d="M3.5 6h.01M3.5 12h.01M3.5 18h.01" />
            </template>
            <!-- 工作记录 -->
            <template v-else-if="tab.key === 'work'">
              <path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z" />
              <path d="M14 3v6h6M8 13h8M8 17h5" />
            </template>
            <!-- 工作台（对话） -->
            <template v-else-if="tab.key === 'agent'">
              <path d="M21 12a8.5 8.5 0 0 1-8.5 8.5c-1.5 0-2.9-.4-4.1-1L3 21l1.5-4.4A8.5 8.5 0 1 1 21 12z" />
              <path d="M8.5 12h.01M12 12h.01M15.5 12h.01" />
            </template>
            <!-- 资料库 -->
            <template v-else-if="tab.key === 'kb'">
              <path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z" />
              <path d="M4 19a2 2 0 0 1 2-2h13v4H6a2 2 0 0 1-2-2z" />
            </template>
            <!-- 我 -->
            <template v-else>
              <circle cx="12" cy="8" r="4" />
              <path d="M4 21c0-4 3.6-6 8-6s8 2 8 6" />
            </template>
          </svg>
          <span
            v-if="tab.key === 'agent' && appStore.pendingSyncCount > 0"
            class="tab-badge"
          />
        </span>
        <span class="tab-label">{{ tab.label }}</span>
      </button>
    </nav>

    <!-- 离线状态条 -->
    <div v-if="!appStore.online" class="offline-bar">
      <van-icon name="warning-o" /> 当前离线，数据将在联网后自动同步（待同步 {{ appStore.pendingSyncCount }} 条）
    </div>

    <!-- 更多功能 ActionSheet -->
    <van-action-sheet
      v-model:show="showMoreSheet"
      title="更多功能"
      :actions="moreActions.map((a) => ({ name: a.name }))"
      close-on-click-action
      cancel-text="取消"
      @select="onMoreSelect"
    />
  </div>
</template>

<style scoped>
.default-layout {
  display: flex;
  flex-direction: column;
  min-height: 100vh;
  min-height: 100dvh;
  background: var(--app-bg);
}
.layout-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  padding-bottom: calc(56px + env(safe-area-inset-bottom));
}
.layout-main.is-agent {
  background: #f7f9fb;
}
.nav-shop {
  margin-left: 4px;
  font-size: 14px;
}

/* ---------- 玻璃底栏（对齐小程序 tab-bar） ---------- */
.tabbar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 100;
  display: flex;
  background: rgba(255, 255, 255, 0.94);
  backdrop-filter: blur(20px) saturate(180%);
  -webkit-backdrop-filter: blur(20px) saturate(180%);
  border-top: 1px solid rgba(17, 19, 26, 0.08);
  padding: 6px 6px calc(6px + env(safe-area-inset-bottom));
}
.tab-item {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 3px;
  padding: 6px 0;
  margin: 0 2px;
  border: 1px solid transparent;
  border-radius: 12px;
  background: transparent;
  color: #8a94a6;
  font-family: inherit;
  cursor: pointer;
  position: relative;
  transition: transform 0.12s ease, background 0.2s ease;
  -webkit-tap-highlight-color: transparent;
}
.tab-item:active {
  transform: scale(0.94);
}
.tab-icon-wrap {
  position: relative;
  width: 22px;
  height: 22px;
  display: inline-flex;
}
.tab-icon {
  width: 22px;
  height: 22px;
  display: block;
  opacity: 0.55;
  transition: opacity 0.2s;
}
.tab-label {
  font-size: 11px;
  line-height: 1.2;
}
.tab-item.active {
  background: linear-gradient(135deg, rgba(25, 137, 250, 0.18), rgba(15, 111, 209, 0.18));
  border-color: rgba(25, 137, 250, 0.4);
  box-shadow: 0 2px 8px rgba(25, 137, 250, 0.2), inset 0 1px 0 rgba(255, 255, 255, 0.65);
  color: var(--app-primary);
}
.tab-item.active .tab-label {
  font-weight: 700;
}
.tab-item.active .tab-icon {
  opacity: 1;
}
.tab-item.active::before {
  content: '';
  position: absolute;
  top: -1px;
  left: 50%;
  transform: translateX(-50%);
  width: 22px;
  height: 3px;
  border-radius: 0 0 4px 4px;
  background: linear-gradient(135deg, #3b8cff, #0b5fd0);
}
.tab-badge {
  position: absolute;
  top: -3px;
  right: -3px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #fa5151;
  box-shadow: 0 0 0 1px rgba(255, 255, 255, 0.94);
}

.offline-bar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: calc(56px + env(safe-area-inset-bottom));
  padding: 6px 12px;
  font-size: 12px;
  color: #fff;
  background: #ed6a0c;
  text-align: center;
  z-index: 99;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
}
</style>
