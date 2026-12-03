<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, errorText } from '../api/client'
import { nextWeekRange } from '../utils/time'

// 学员确认页由后端渲染 HTML（/confirm/<token>）。这里给出可直接点开的地址。
const CONFIRM_BASE = 'http://127.0.0.1:8000/confirm/'

const students = ref([])
const selected = ref([])
const range = ref(nextWeekRange())
const weeklyFreq = ref(1)
const solving = ref(false)
const confirming = ref(false)
const result = ref(null)
const confirmInfo = ref(null)

function minutesLabel(m) {
  // start_minute 是相对教练上班时间（08:00）的偏移
  const total = 8 * 60 + m
  return `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`
}

const dayRows = () => {
  if (!result.value) return []
  const rows = []
  for (const day of result.value.days || []) {
    if (!day.stops || day.stops.length === 0) continue
    day.stops.forEach((stop, idx) => {
      rows.push({
        date: day.date,
        travel: day.travel_minutes,
        order: idx + 1,
        student: stop.student_name,
        start: minutesLabel(stop.start_minute),
        end: minutesLabel(stop.end_minute),
        duration: stop.duration_minutes
      })
    })
  }
  return rows
}

async function loadStudents() {
  try {
    const { data } = await api.get('/students', { params: { status: 'active', limit: 200 } })
    students.value = data
    selected.value = data.slice(0, 3).map((s) => s.id)
  } catch (err) {
    ElMessage.error(errorText(err))
  }
}

async function solve() {
  if (!selected.value.length) {
    ElMessage.warning('至少选一名学员')
    return
  }
  solving.value = true
  result.value = null
  confirmInfo.value = null
  try {
    const { data } = await api.post('/schedules/solve', {
      start_date: range.value[0],
      end_date: range.value[1],
      student_ids: selected.value,
      weekly_freq: weeklyFreq.value
    })
    result.value = data
    if (data.status === 'infeasible') {
      ElMessage.warning('这组条件排不出来，请看下方原因')
    } else {
      ElMessage.success('求解完成')
    }
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    solving.value = false
  }
}

async function confirmSchedule() {
  if (!result.value) return
  confirming.value = true
  try {
    const { data } = await api.post(`/schedules/${result.value.schedule_id}/confirm`)
    confirmInfo.value = data
    ElMessage.success(`已生成 ${data.lessons_created} 节课并发出发通知`)
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    confirming.value = false
  }
}

onMounted(loadStudents)
</script>

<template>
  <div class="page">
    <el-card shadow="never">
      <template #header>
        <div class="card-header">
          <span>智能排课</span>
          <el-tag size="small" type="info">以总通勤最短为目标</el-tag>
        </div>
      </template>

      <el-form label-width="96px">
        <el-form-item label="参与学员">
          <el-select v-model="selected" multiple filterable placeholder="仅活跃学员可选" style="width: 100%">
            <el-option
              v-for="s in students"
              :key="s.id"
              :label="`${s.name}（${s.address}）`"
              :value="s.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="日期范围">
          <el-date-picker
            v-model="range"
            type="daterange"
            value-format="YYYY-MM-DD"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            :clearable="false"
          />
          <span class="hint">默认下周一到周日；整周内每人排够「每周频次」节</span>
        </el-form-item>
        <el-form-item label="每周频次">
          <el-input-number v-model="weeklyFreq" :min="1" :max="3" />
          <span class="hint">每名学员每周几节课</span>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="solving" @click="solve">开始求解</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card v-if="result" shadow="never" class="result-card">
      <template #header>
        <div class="card-header">
          <span>排课方案</span>
          <el-tag :type="result.status === 'optimal' || result.status === 'feasible' ? 'success' : 'danger'" size="small">
            {{ result.status }}
          </el-tag>
        </div>
      </template>

      <el-alert
        v-if="result.status === 'infeasible' || result.status === 'timeout'"
        type="error"
        :closable="false"
        title="排不出来，原因如下"
        class="mb"
      />
      <ul v-if="result.infeasible && result.infeasible.length" class="reasons">
        <li v-for="(item, i) in result.infeasible" :key="i">
          <b>{{ item.student_name || '整体' }}</b>：{{ item.reason }}
        </li>
      </ul>

      <template v-else>
        <div class="metrics">
          <div class="metric"><span>目标值</span><b>{{ result.objective_value }}</b></div>
          <div class="metric"><span>总通勤</span><b>{{ result.total_travel_minutes }} 分钟</b></div>
          <div class="metric"><span>偏好偏差</span><b>{{ result.preference_penalty }}</b></div>
          <div class="metric"><span>求解耗时</span><b>{{ result.solve_seconds }}s</b></div>
        </div>

        <el-table :data="dayRows()" stripe size="small" style="width: 100%">
          <el-table-column prop="date" label="日期" width="120" />
          <el-table-column prop="order" label="顺序" width="64" />
          <el-table-column prop="start" label="开始" width="80" />
          <el-table-column prop="end" label="结束" width="80" />
          <el-table-column prop="student" label="学员" width="100" />
          <el-table-column prop="duration" label="时长(分)" width="90" />
          <el-table-column prop="travel" label="当天通勤(分)" width="120" />
        </el-table>

        <el-alert
          v-if="result.violations && result.violations.length"
          type="warning"
          :closable="false"
          class="mt"
          :title="`校验器发现 ${result.violations.length} 条问题：${result.violations[0]}`"
        />

        <div class="confirm-bar">
          <span class="tip">确认后才会生成课程、才会给学员发通知。</span>
          <el-button type="primary" :loading="confirming" @click="confirmSchedule">
            确认并发送通知
          </el-button>
        </div>

        <div v-if="confirmInfo" class="confirmed">
          <el-alert
            type="success"
            :closable="false"
            :title="`已生成 ${confirmInfo.lessons_created} 节课，发出 ${confirmInfo.notifications.length} 条通知`"
          />
          <div class="links">
            <div v-for="(n, i) in confirmInfo.notifications" :key="n.id" class="link-row">
              <span>课程 #{{ n.lesson_id }} · 通知 {{ n.status }}</span>
              <a
                v-if="confirmInfo.confirm_links && confirmInfo.confirm_links[i]"
                :href="CONFIRM_BASE + confirmInfo.confirm_links[i]"
                target="_blank"
                rel="noopener"
              >
                打开学员确认页（模拟点短信链接）
              </a>
            </div>
          </div>
        </div>
      </template>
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

.hint {
  margin-left: 10px;
  color: #909399;
  font-size: 12px;
}

.result-card {
  margin-top: 16px;
}

.mb {
  margin-bottom: 12px;
}

.mt {
  margin-top: 12px;
}

.metrics {
  display: flex;
  gap: 28px;
  margin-bottom: 16px;
}

.metric {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.metric span {
  color: #909399;
  font-size: 12px;
}

.metric b {
  font-size: 18px;
}

.reasons {
  margin: 0;
  padding-left: 20px;
  color: #b91c1c;
  line-height: 1.8;
}

.confirm-bar {
  margin-top: 18px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  border-top: 1px dashed #e5e7eb;
  padding-top: 14px;
}

.tip {
  color: #6b7280;
  font-size: 13px;
}

.confirmed {
  margin-top: 14px;
}

.links {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.link-row {
  display: flex;
  justify-content: space-between;
  font-size: 13px;
  color: #374151;
}

.link-row a {
  color: #2563eb;
  text-decoration: none;
}
</style>
