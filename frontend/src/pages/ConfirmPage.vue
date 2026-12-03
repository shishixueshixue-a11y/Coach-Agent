<script setup>
import { useRoute } from 'vue-router'

// 学员确认页实际由后端渲染（/confirm/<token>），这样短信链接不依赖前端构建产物。
// 这个路由只负责把教练/演示者引导到正确的地址。
const route = useRoute()
const backendUrl = `http://127.0.0.1:8000/confirm/${route.params.token}`
</script>

<template>
  <div class="wrap">
    <el-card shadow="never" class="card">
      <template #header>课程确认</template>
      <el-result
        icon="info"
        title="确认页由后端直接渲染"
        sub-title="短信里的链接指向带签名的确认页，打开即可确认课程。"
      >
        <template #extra>
          <el-button type="primary" tag="a" :href="backendUrl" target="_blank" rel="noopener">
            打开确认页
          </el-button>
        </template>
      </el-result>
    </el-card>
  </div>
</template>

<style scoped>
.wrap {
  max-width: 560px;
  margin: 0 auto;
}
</style>
