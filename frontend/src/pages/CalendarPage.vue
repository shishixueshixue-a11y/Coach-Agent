<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, errorText } from '../api/client'
import { fmtDay, fmtTime, todayISO } from '../utils/time'

const day = ref(todayISO())
const lessons = ref([])
const loading = ref(false)

const statusMap = {
  pending: { label: '待确认', type: 'warning' },
  confirmed: { label: '学生已确认', type: 'success' },
  completed: { label: '已完成', type: 'info' },
  cancelled: { label: '已取消', type: 'danger' }
}

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/lessons', { params: { date: day.value } })
    lessons.value = data
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    loading.value = false
  }
}

function shiftDay(delta) {
  const d = new Date(`${day.value}T00:00:00+08:00`)
  d.setDate(d.getDate() + delta)
  day.value = d.toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' })
  load()
}

const lessonsOnly = () => lessons.value.filter((l) => l.type === 'lesson').length
const totalMinutes = () => lessons.value.reduce((sum, l) => sum + (l.type === 'lesson' ? l.duration_minutes : 0), 0)

onMounted(load)
</script>

<template>
  <div class="page">
    <el-card shadow="never">
      <template #header>
        <div class="card-header">
          <span>我的日历</span>
          <div class="actions">
            <el-button size="small" @click="shiftDay(-1)">前一天</el-button>
            <el-date-picker
              v-model="day"
              type="date"
              value-format="YYYY-MM-DD"
              :clearable="false"
              style="width: 150px"
              @change="load"
            />
            <el-button size="small" @click="shiftDay(1)">后一天</el-button>
          </div>
        </div>
      </template>

      <div class="summary">
        <span>{{ fmtDay(`${day}T00:00:00+08:00`) }}</span>
        <el-tag type="info" size="small">课程 {{ lessonsOnly() }} 节</el-tag>
        <el-tag type="info" size="small">教学 {{ totalMinutes() }} 分钟</el-tag>
      </div>

      <el-table v-loading="loading" :data="lessons" stripe style="width: 100%">
        <el-table-column label="时间" width="140">
          <template #default="{ row }">{{ fmtTime(row.start_at) }} - {{ fmtTime(row.end_at) }}</template>
        </el-table-column>
        <el-table-column label="内容" width="120">
          <template #default="{ row }">{{ row.type === 'event' ? '个人事务' : '驾驶课' }}</template>
        </el-table-column>
        <el-table-column label="状态" width="130">
          <template #default="{ row }">
            <el-tag :type="statusMap[row.status]?.type" size="small">
              {{ statusMap[row.status]?.label || row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="address" label="地点" min-width="220" show-overflow-tooltip />
        <el-table-column label="时长" width="90">
          <template #default="{ row }">{{ row.duration_minutes }} 分钟</template>
        </el-table-column>
      </el-table>

      <el-empty v-if="!loading && lessons.length === 0" description="这天没有安排" />
    </el-card>
  </div>
</template>

<style scoped>
.page {
  max-width: 1080px;
  margin: 0 auto;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.actions {
  display: flex;
  gap: 8px;
  align-items: center;
}

.summary {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 12px;
  font-weight: 600;
}
</style>
