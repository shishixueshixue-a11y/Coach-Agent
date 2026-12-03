<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppIcon from './components/AppIcon.vue'

const route = useRoute()
const router = useRouter()

const navs = [
  { path: '/chat', label: '对话', icon: 'chat' },
  { path: '/students', label: '学员', icon: 'users' },
  { path: '/schedule', label: '排课', icon: 'route' },
  { path: '/calendar', label: '日历', icon: 'calendar' }
]

const isAuthPage = computed(() => route.path === '/login')
const initial = computed(() => (localStorage.getItem('coachName') || '教').trim().slice(0, 1))
const isActive = (path) => route.path === path || route.path.startsWith(`${path}/`)

function goProfile() {
  router.push('/me')
}
</script>

<template>
  <div class="shell">
    <header v-if="!isAuthPage" class="topbar">
      <div class="topbar-inner">
        <router-link to="/chat" class="wordmark">
          <span class="mark" />
          <span class="wordmark-text">陪练助手</span>
        </router-link>

        <nav class="nav">
          <router-link
            v-for="item in navs"
            :key="item.path"
            :to="item.path"
            class="nav-item"
            :class="{ active: isActive(item.path) }"
          >
            <AppIcon :name="item.icon" :size="18" />
            <span class="nav-label">{{ item.label }}</span>
          </router-link>
        </nav>

        <button class="avatar" type="button" title="个人中心" @click="goProfile">
          {{ initial }}
        </button>
      </div>
    </header>

    <main class="main" :class="{ 'main--plain': isAuthPage }">
      <router-view v-slot="{ Component }">
        <transition name="page" mode="out-in">
          <component :is="Component" />
        </transition>
      </router-view>
    </main>
  </div>
</template>

<style scoped>
.shell {
  min-height: 100vh;
}

/* 固定顶栏：半透明 + 毛玻璃，滚动时内容从下方穿过 */
.topbar {
  position: fixed;
  inset: 0 0 auto 0;
  z-index: 20;
  height: var(--header-h);
  background: rgba(246, 246, 244, 0.86);
  backdrop-filter: saturate(180%) blur(14px);
  -webkit-backdrop-filter: saturate(180%) blur(14px);
  border-bottom: 1px solid var(--line);
}

.topbar-inner {
  height: 100%;
  max-width: 760px;
  margin: 0 auto;
  padding: 0 16px;
  display: flex;
  align-items: center;
  gap: 12px;
}

.wordmark {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  text-decoration: none;
  font-weight: 650;
  letter-spacing: -0.02em;
  color: var(--ink);
  flex-shrink: 0;
}

.mark {
  width: 10px;
  height: 10px;
  border-radius: 3px;
  background: var(--ink);
  display: inline-block;
}

.nav {
  flex: 1;
  display: flex;
  justify-content: center;
  gap: 4px;
  overflow-x: auto;
  scrollbar-width: none;
}

.nav::-webkit-scrollbar {
  display: none;
}

.nav-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 12px;
  border-radius: 999px;
  color: var(--muted);
  text-decoration: none;
  font-size: 13px;
  white-space: nowrap;
  transition: background-color 0.16s var(--ease), color 0.16s var(--ease),
    transform 0.16s var(--ease);
}

.nav-item:hover {
  color: var(--ink);
  background: rgba(20, 20, 20, 0.05);
}

.nav-item.active {
  color: #fff;
  background: var(--ink);
}

.nav-item:active {
  transform: scale(0.97);
}

.avatar {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  border: 1px solid var(--line-strong);
  background: var(--surface);
  color: var(--ink);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  flex-shrink: 0;
  transition: transform 0.16s var(--ease), border-color 0.16s;
}

.avatar:hover {
  border-color: var(--ink);
}

.avatar:active {
  transform: scale(0.94);
}

.main {
  padding: calc(var(--header-h) + 16px) 16px calc(24px + var(--safe-bottom));
}

.main--plain {
  padding: 0;
}

/* 窄屏：品牌文字与导航文字收起，只留图标，保证不挤压 */
@media (max-width: 520px) {
  .nav-label {
    display: none;
  }

  .wordmark-text {
    display: none;
  }

  .nav-item {
    padding: 8px 14px;
  }
}
</style>
