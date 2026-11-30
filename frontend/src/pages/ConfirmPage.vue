<script setup>
import { useRoute } from 'vue-router'

// 学员点短信里的链接进来：/confirm/<token>
// 这个页面不需要登录，token 本身就是凭证（后端校验签名与有效期）。
// M7 实现：展示课程信息 -> 点"确认参加" -> POST /api/confirm/<token>。
const route = useRoute()
</script>

<template>
  <el-card shadow="never" class="confirm-card">
    <template #header>课程确认</template>

    <el-result icon="info" title="确认页待实现" sub-title="M7 会在这里展示课程时间、地点，并提供确认按钮。">
      <template #extra>
        <el-tag>token: {{ route.params.token }}</el-tag>
      </template>
    </el-result>
  </el-card>
</template>

<style scoped>
.confirm-card {
  max-width: 560px;
  margin: 0 auto;
}
</style>
