<script setup>
import { useRoute } from 'vue-router'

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
        <el-menu-item index="/students">学员</el-menu-item>
        <el-menu-item index="/schedule">排课</el-menu-item>
        <el-menu-item index="/calendar">日历</el-menu-item>
      </el-menu>
      <span class="hint">教练端 · 写操作会先让你确认</span>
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
  gap: 20px;
  border-bottom: 1px solid var(--el-border-color-light);
  background: #fff;
  position: sticky;
  top: 0;
  z-index: 10;
}

.brand {
  font-size: 16px;
  font-weight: 700;
  white-space: nowrap;
  color: #1f2937;
}

.app-nav {
  border-bottom: none;
  flex: 1;
}

.hint {
  font-size: 12px;
  color: #909399;
  white-space: nowrap;
}

.app-main {
  background: #f5f7fa;
  padding: 20px;
}
</style>
