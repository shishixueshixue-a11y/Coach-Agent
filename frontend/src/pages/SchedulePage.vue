<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, errorText } from '../api/client'
import AmapPanel from '../components/AmapPanel.vue'
import { nextWeekRange } from '../utils/time'

const CONFIRM_BASE = 'http://127.0.0.1:8000/confirm/'

const students = ref([])
const profile = ref(null)
const selected = ref([])
const range = ref(nextWeekRange())
const weeklyFreq = ref(1)
const solving = ref(false)
const confirming = ref(false)
const result = ref(null)
const confirmInfo = ref(null)
const activeDay = ref('all')
const activeStudentId = ref(null)

function minutesLabel(m) {
  const total = 8 * 60 + m
  return `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`
}

const selectedStudents = computed(() =>
  students.value.filter((s) => selected.value.includes(s.id) && s.lng && s.lat)
)

const points = computed(() => {
  const list = []
  if (profile.value?.depot_lng) {
    list.push({ id: 'depot', name: '出发地', lng: profile.value.depot_lng, lat: profile.value.depot_lat })
  }
  return [...list, ...selectedStudents.value.map((s) => ({ id: s.id, name: s.name, lng: s.lng, lat: s.lat }))]
})

const daysWithStops = computed(() =>
  (result.value?.days || []).filter((d) => d.stops && d.stops.length > 0)
)

const dayOptions = computed(() => [
  { value: 'all', label: '全部' },
  ...daysWithStops.value.map((d) => ({
    value: d.date,
    label: `${d.date.slice(5)} 周${'日一二三四五六'[new Date(`${d.date}T00:00:00+08:00`).getDay()]}`
  }))
])

const activePlan = computed(() => {
  if (!result.value) return null
  if (activeDay.value === 'all') return null
  return daysWithStops.value.find((d) => d.date === activeDay.value) || null
})

const routeIds = computed(() => {
  if (!activePlan.value) return []
  return activePlan.value.stops.map((s) => s.student_id)
})

const rows = computed(() => {
  if (!result.value) return []
  const days = activeDay.value === 'all' ? daysWithStops.value : activePlan.value ? [activePlan.value] : []
  const list = []
  for (const day of days) {
    day.stops.forEach((stop, idx) => {
      list.push({
        date: day.date,
        order: idx + 1,
        travel: day.travel_minutes,
        studentId: stop.student_id,
        student: stop.student_name,
        start: minutesLabel(stop.start_minute),
        end: minutesLabel(stop.end_minute),
        duration: stop.duration_minutes
      })
    })
  }
  return list
})

function rowClass({ row }) {
  return String(row.studentId) === String(activeStudentId.value) ? 'is-active' : ''
}

async function loadStudents() {
  try {
    const [{ data: list }, { data: me }] = await Promise.all([
      api.get('/students', { params: { status: 'active', limit: 200 } }),
      api.get('/coach/profile')
    ])
    students.value = list
    profile.value = me
    selected.value = list.slice(0, 3).map((s) => s.id)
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
  activeDay.value = 'all'
  activeStudentId.value = null
  try {
    const { data } = await api.post('/schedules/solve', {
      start_date: range.value[0],
      end_date: range.value[1],
      student_ids: selected.value,
      weekly_freq: weeklyFreq.value
    })
    result.value = data
    const first = (data.days || []).find((d) => d.stops && d.stops.length)
    activeDay.value = first ? first.date : 'all'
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
    ElMessage.success(`已生成 ${data.lessons_created} 节课并发出 ${data.notifications.length} 条通知`)
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    confirming.value = false
  }
}

function focusStudent(id) {
  activeStudentId.value = String(activeStudentId.value) === String(id) ? null : id
}

onMounted(loadStudents)
</script>

<template>
  <div class="page">
    <section class="card enter">
      <div class="card-head">
        <span class="card-title">智能排课</span>
        <span class="meta">以总通勤最短为目标</span>
      </div>

      <div class="card-body">
        <el-form label-width="88px" label-position="top">
          <el-form-item label="参与学员">
            <el-select
              v-model="selected"
              multiple
              filterable
              collapse-tags
              collapse-tags-tooltip
              placeholder="仅活跃学员可选"
              style="width: 100%"
            >
              <el-option v-for="s in students" :key="s.id" :label="s.name" :value="s.id" />
            </el-select>
          </el-form-item>

          <div class="grid-2">
            <el-form-item label="日期范围">
              <el-date-picker
                v-model="range"
                type="daterange"
                value-format="YYYY-MM-DD"
                start-placeholder="开始"
                end-placeholder="结束"
                :clearable="false"
                style="width: 100%"
              />
            </el-form-item>
            <el-form-item label="每周频次">
              <el-input-number v-model="weeklyFreq" :min="1" :max="3" style="width: 100%" />
            </el-form-item>
          </div>

          <el-button type="primary" size="large" class="solve-btn" :loading="solving" @click="solve">
            开始求解
          </el-button>
        </el-form>
      </div>
    </section>

    <template v-if="result">
      <section class="card enter enter-1">
        <div class="card-head">
          <span class="card-title">路线地图</span>
          <el-tag
            size="small"
            effect="plain"
            :type="result.status === 'optimal' || result.status === 'feasible' ? 'success' : 'danger'"
          >
            {{ result.status }}
          </el-tag>
        </div>

        <div class="card-body">
          <AmapPanel
            :points="points"
            :route-ids="routeIds"
            :active-id="activeStudentId"
            @select="focusStudent"
          />
        </div>
      </section>

      <section v-if="result.status === 'infeasible' || result.status === 'timeout'" class="card enter enter-1">
        <div class="card-head"><span class="card-title">排不出来</span></div>
        <ul class="reasons">
          <li v-for="(item, i) in result.infeasible" :key="i">
            <b>{{ item.student_name || '整体' }}</b>：{{ item.reason }}
          </li>
        </ul>
      </section>

      <template v-else>
        <section class="card enter enter-1">
          <div class="card-head">
            <span class="card-title">方案</span>
            <span class="meta">{{ result.solve_seconds }}s 求解</span>
          </div>

          <div class="card-body">
            <div class="metrics">
              <div class="metric"><span class="meta">目标值</span><b>{{ result.objective_value }}</b></div>
              <div class="metric">
                <span class="meta">总通勤</span><b>{{ result.total_travel_minutes }} 分钟</b>
              </div>
              <div class="metric"><span class="meta">偏好偏差</span><b>{{ result.preference_penalty }}</b></div>
            </div>

            <div class="tabs">
              <button
                v-for="opt in dayOptions"
                :key="opt.value"
                type="button"
                class="tab"
                :class="{ active: activeDay === opt.value }"
                @click="activeDay = opt.value"
              >
                {{ opt.label }}
              </button>
            </div>

            <div class="table-wrap">
              <el-table :data="rows" size="small" :row-class-name="rowClass" @row-click="(row) => focusStudent(row.studentId)">
                <el-table-column label="日期" width="88">
                  <template #default="{ row }">{{ row.date.slice(5) }}</template>
                </el-table-column>
                <el-table-column prop="order" label="#" width="44" />
                <el-table-column label="时间" width="104">
                  <template #default="{ row }">{{ row.start }}–{{ row.end }}</template>
                </el-table-column>
                <el-table-column prop="student" label="学员" width="86" />
                <el-table-column label="时长" width="70">
                  <template #default="{ row }">{{ row.duration }}′</template>
                </el-table-column>
                <el-table-column label="当天通勤" width="92">
                  <template #default="{ row }">{{ row.travel }}′</template>
                </el-table-column>
              </el-table>
            </div>

            <p class="meta tip">点地图标记或表格行可高亮对应学员；切换上面的日期可看当天路线。</p>

            <el-alert
              v-if="result.violations && result.violations.length"
              type="warning"
              :closable="false"
              class="mt"
              :title="`校验器发现 ${result.violations.length} 条问题：${result.violations[0]}`"
            />

            <div class="confirm-bar">
              <span class="meta">确认后才会生成课程、才会给学员发通知</span>
              <el-button type="primary" :loading="confirming" @click="confirmSchedule">
                确认并发送通知
              </el-button>
            </div>
          </div>
        </section>

        <section v-if="confirmInfo" class="card enter enter-2">
          <div class="card-head">
            <span class="card-title">已生成</span>
            <span class="meta">
              {{ confirmInfo.lessons_created }} 节课 · {{ confirmInfo.notifications.length }} 条通知
            </span>
          </div>
          <ul class="links">
            <li v-for="(n, i) in confirmInfo.notifications" :key="n.id" class="link-row">
              <span class="meta">课程 #{{ n.lesson_id }} · {{ n.status }}</span>
              <a
                v-if="confirmInfo.confirm_links && confirmInfo.confirm_links[i]"
                :href="CONFIRM_BASE + confirmInfo.confirm_links[i]"
                target="_blank"
                rel="noopener"
              >
                学员确认页 ↗
              </a>
            </li>
          </ul>
        </section>
      </template>
    </template>
  </div>
</template>

<style scoped>
.grid-2 {
  display: grid;
  grid-template-columns: 1.6fr 1fr;
  gap: 12px;
}

.solve-btn {
  width: 100%;
  height: 46px;
  border-radius: 12px;
  margin-top: 4px;
}

.metrics {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
  margin-bottom: 16px;
}

.metric {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.metric b {
  font-size: 20px;
  font-weight: 650;
  letter-spacing: -0.02em;
}

.tabs {
  display: flex;
  gap: 6px;
  overflow-x: auto;
  padding-bottom: 8px;
  margin-bottom: 6px;
  scrollbar-width: none;
}

.tabs::-webkit-scrollbar {
  display: none;
}

.tab {
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--muted);
  border-radius: 999px;
  padding: 5px 12px;
  font-size: 12px;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color 0.15s, color 0.15s, border-color 0.15s;
}

.tab.active {
  background: var(--ink);
  border-color: var(--ink);
  color: #fff;
}

.table-wrap {
  overflow-x: auto;
}

.table-wrap :deep(.el-table__row) {
  cursor: pointer;
}

.table-wrap :deep(.el-table__row.is-active) {
  background: var(--surface-2);
}

.table-wrap :deep(.el-table__row.is-active td) {
  background: var(--surface-2) !important;
  font-weight: 600;
}

.tip {
  margin-top: 10px;
}

.mt {
  margin-top: 12px;
}

.confirm-bar {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--line);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.reasons {
  margin: 0;
  padding: 16px 18px 16px 34px;
  color: var(--danger);
  line-height: 1.8;
}

.links {
  list-style: none;
  margin: 0;
  padding: 0;
}

.link-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 12px 18px;
  border-top: 1px solid var(--line);
}

.link-row:first-child {
  border-top: 0;
}

.link-row a {
  color: var(--ink);
  text-decoration: none;
  border-bottom: 1px solid var(--line-strong);
}

@media (max-width: 520px) {
  .grid-2 {
    grid-template-columns: 1fr;
  }

  .metrics {
    grid-template-columns: repeat(3, 1fr);
    gap: 8px;
  }

  .metric b {
    font-size: 17px;
  }
}
</style>
