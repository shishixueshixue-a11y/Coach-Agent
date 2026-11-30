<script setup>
import { useRoute } from 'vue-router'

// 顶部导航 + 内容区。页面切换交给 vue-router，App 不关心具体页面逻辑。
const route = useRoute()
</script>

<template>
  <el-container class="app-shell">
    <el-header class="app-header" height="56px">
      <span class="brand">陪练教练助手</span>
      <el-menu
        :default-active="route.path"
        mode="horizontal"
        router
        :ellipsis="false"
        class="app-nav"
      >
        <el-menu-item index="/chat">对话</el-menu-item>
        <el-menu-item index="/schedule">排课</el-menu-item>
        <el-menu-item index="/calendar">日历</el-menu-item>
      </el-menu>
    </el-header>

    <el-main class="app-main">
      <router-view />
    </el-main>
  </el-container>
</template>

<style scoped>
.app-shell {
  min-height: 100vh;
}

.app-header {
  display: flex;
  align-items: center;
  gap: 24px;
  border-bottom: 1px solid var(--el-border-color-light);
  background: #fff;
}

.brand {
  font-size: 16px;
  font-weight: 600;
  white-space: nowrap;
}

.app-nav {
  border-bottom: none;
}

.app-main {
  background: #f5f7fa;
  padding: 24px;
}
</style>
