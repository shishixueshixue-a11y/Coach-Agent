<script setup>
// M9 实现：消息流（SSE 流式）、确认卡片、图片上传、语音按钮。
// 现在只验证路由与布局，接后端是 M6 之后的事。
</script>

<template>
  <el-card shadow="never">
    <template #header>
      <div class="card-header">
        <span>教练对话</span>
        <el-tag type="info" size="small">M6 / M9 实现</el-tag>
      </div>
    </template>

    <el-empty description="在这里用一句话建档、排课、改课；写操作会先让你确认。" />

    <el-input placeholder="例如：帮我添加学员张三，望京 SOHO，手机号 138..." disabled>
      <template #append>
        <el-button disabled>发送</el-button>
      </template>
    </el-input>
  </el-card>
</template>

<style scoped>
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
</style>
