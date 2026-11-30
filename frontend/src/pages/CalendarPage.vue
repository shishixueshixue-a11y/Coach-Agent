<script setup>
// M9 实现：接 FullCalendar（@fullcalendar/vue3），周/日视图，按状态着色。
// 数据来自 GET /api/lessons?from=&to=，待确认的课程标题以 [待确认] 开头。
</script>

<template>
  <el-card shadow="never">
    <template #header>
      <div class="card-header">
        <span>我的日历</span>
        <el-tag type="info" size="small">M9 实现</el-tag>
      </div>
    </template>

    <el-empty description="按天查看课程、地点与确认状态；待确认的课程会带 [待确认] 前缀。" />
  </el-card>
</template>

<style scoped>
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
</style>
