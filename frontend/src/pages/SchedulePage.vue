<script setup>
// M5 出求解器、M9 做页面：选学员 -> 选日期范围 -> 每学员节数/时长 -> 求解 -> 看方案 -> 确认生效。
// 这里先放表单骨架，字段和 POST /api/schedules/solve 的请求体一一对应。
</script>

<template>
  <el-card shadow="never">
    <template #header>
      <div class="card-header">
        <span>智能排课</span>
        <el-tag type="info" size="small">M5 / M9 实现</el-tag>
      </div>
    </template>

    <el-form label-width="96px" disabled>
      <el-form-item label="参与学员">
        <el-select placeholder="仅活跃学员可选" multiple style="width: 100%" />
      </el-form-item>
      <el-form-item label="日期范围">
        <el-date-picker type="daterange" start-placeholder="开始日期" end-placeholder="结束日期" />
      </el-form-item>
      <el-form-item label="每周频次">
        <el-input-number :min="1" :max="7" :value="1" />
      </el-form-item>
      <el-form-item label="每节时长">
        <el-radio-group :model-value="90">
          <el-radio-button :value="60">60 分钟</el-radio-button>
          <el-radio-button :value="90">90 分钟</el-radio-button>
          <el-radio-button :value="120">120 分钟</el-radio-button>
        </el-radio-group>
      </el-form-item>
      <el-form-item>
        <el-button type="primary" disabled>开始求解</el-button>
      </el-form-item>
    </el-form>
  </el-card>
</template>

<style scoped>
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
</style>
