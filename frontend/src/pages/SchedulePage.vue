<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, errorText } from '../api/client'
import AmapPanel from '../components/AmapPanel.vue'
import { nextWeekRange } from '../utils/time'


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

function weekLabel(iso) {
  const d = new Date(`${iso}T00:00:00+08:00`)
  return `周${'日一二三四五六'[d.getDay()]}`
}

// 按天分组，而不是把「日期/时间/学员/时长/通勤」摊成一张宽表：
// 手机上横滑看表很难受，竖排每天一块更像日程本。
const dayGroups = computed(() => {
  if (!result.value) return []
  const days = activeDay.value === 'all' ? daysWithStops.value : activePlan.value ? [activePlan.value] : []
  return days.map((day) => ({
    date: day.date,
    week: weekLabel(day.date),
    travel: day.travel_minutes,
    stops: (day.stops || []).map((stop, idx) => ({
      key: `${day.date}-${stop.student_id}`,
      order: idx + 1,
      studentId: stop.student_id,
      student: stop.student_name,
      start: minutesLabel(stop.start_minute),
      end: minutesLabel(stop.end_minute),
      duration: stop.duration_minutes
    }))
  }))
})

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
      weekly_freq: weeklyFreq.value,
      // 通勤只算"路上要花的时间"：缓冲照算，但最后一节课之后开回家不算
      return_to_depot: false
    })
    result.value = data
    const first = (data.days || []).find((d) => d.stops && d.stops.length)
    activeDay.value = first ? first.date : 'all'
    if (data.status === 'infeasible') {
      ElMessage.warning('这组条件排不出来，请看下方原因')
    } else {
      ElMessage.success('排课完成')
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
    // auto_send=false：只生成课程和"待发送"通知，由教练逐人点发送
    const { data } = await api.post(`/schedules/${result.value.schedule_id}/confirm`, {
      auto_send: false
    })
    confirmInfo.value = data
    ElMessage.success(`已生成 ${data.lessons_created} 节课，逐人确认后发送通知`)
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    confirming.value = false
  }
}

function focusStudent(id) {
  activeStudentId.value = String(activeStudentId.value) === String(id) ? null : id
}

// ---------------- 通知 ----------------
const notiBusy = ref(null)

const STATUS_TEXT = {
  pending: '待发送',
  sent: '已发送',
  delivered: '已送达',
  confirmed: '已确认',
  failed: '发送失败'
}

const statusText = (status) => STATUS_TEXT[status] || status

function maskPhone(phone) {
  if (!phone || phone.length < 7) return phone || ''
  return `${phone.slice(0, 3)}****${phone.slice(-4)}`
}

function fmtSlot(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  const mm = String(d.getMonth() + 1).padStart(2, '0')
  const dd = String(d.getDate()).padStart(2, '0')
  const hh = String(d.getHours()).padStart(2, '0')
  const mi = String(d.getMinutes()).padStart(2, '0')
  return `${mm}-${dd} ${hh}:${mi}`
}

async function copyConfirm(n) {
  if (!n.confirm_url) {
    ElMessage.warning('这条通知没有确认链接')
    return
  }
  try {
    await navigator.clipboard.writeText(n.confirm_url)
    ElMessage.success('链接已复制，可以直接发给学员')
  } catch {
    // http 访问时没有 clipboard 权限，退化成提示，用户可手动复制
    ElMessage.info(n.confirm_url)
  }
}

async function refreshNotification(n) {
  const { data } = await api.get('/notifications', { params: { lesson_id: n.lesson_id } })
  const latest = data[data.length - 1]
  if (latest) {
    n.id = latest.id
    n.status = latest.status
    n.channel = latest.channel
    n.confirm_url = latest.confirm_url
    n.verify = Boolean(latest.payload?.verify)
  }
}

async function mockConfirm(n) {
  notiBusy.value = n.id
  try {
    await api.post('/notifications/mock-receipt', { lesson_id: n.lesson_id })
    await refreshNotification(n)
    ElMessage.success('已标记为学员已确认')
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    notiBusy.value = null
  }
}

const sendingAll = ref(false)

async function sendAll() {
  const pending = (confirmInfo.value?.notifications || []).filter((n) => n.status === 'pending')
  if (!pending.length) {
    ElMessage.info('没有待发送的通知')
    return
  }
  sendingAll.value = true
  try {
    const { data } = await api.post('/notifications/send-batch', {
      notification_ids: pending.map((n) => n.id)
    })
    data.sent.forEach((id) => {
      const hit = confirmInfo.value.notifications.find((n) => n.id === id)
      if (hit) hit.status = 'sent'
    })
    data.failed.forEach((f) => {
      const hit = confirmInfo.value.notifications.find((n) => n.id === f.id)
      if (hit) hit.status = 'failed'
    })
    ElMessage.success(
      `已发送 ${data.sent.length} 条` + (data.failed.length ? `，失败 ${data.failed.length} 条` : '')
    )
    await Promise.all(confirmInfo.value.notifications.map((n) => refreshNotification(n)))
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    sendingAll.value = false
  }
}

async function sendOrResend(n) {
  notiBusy.value = n.id
  try {
    if (n.status === 'pending') {
      await api.post(`/notifications/${n.id}/send`)
      ElMessage.success('通知已发送')
    } else {
      await api.post(`/notifications/${n.id}/resend`)
      ElMessage.success('已重新发送')
    }
    await refreshNotification(n)
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    notiBusy.value = null
  }
}

onMounted(loadStudents)
</script>

<template>
  <div class="page">
    <section class="card enter">
      <div class="card-head head-center">
        <span class="card-title">智能排课</span>
      </div>

      <div class="card-body">
        <el-form label-width="88px" label-position="top">
          <el-form-item label="参与学员">
            <el-select
              v-model="selected"
              multiple
              filterable
              placeholder="仅活跃学员可选"
              style="width: 100%"
              class="student-select"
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
            开始排课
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

            <div class="day-list">
              <section v-for="g in dayGroups" :key="g.date" class="day-block">
                <header class="day-head">
                  <span class="day-date">{{ g.date.slice(5) }}</span>
                  <span class="day-week">{{ g.week }}</span>
                  <span class="day-travel">通勤 {{ g.travel }}′</span>
                </header>

                <ul class="stops">
                  <li
                    v-for="s in g.stops"
                    :key="s.key"
                    class="stop"
                    :class="{ active: String(s.studentId) === String(activeStudentId) }"
                    @click="focusStudent(s.studentId)"
                  >
                    <span class="stop-order">{{ s.order }}</span>
                    <span class="stop-time">{{ s.start }}–{{ s.end }}</span>
                    <span class="stop-name">{{ s.student }}</span>
                    <span class="stop-dur">{{ s.duration }}′</span>
                  </li>
                </ul>
              </section>
            </div>

            <p v-if="dayGroups.length === 0" class="meta tip">这段时间没有排出的课程。</p>

            <p class="meta tip">
              通勤 = 每段驾车时间 + 10 分钟缓冲，不含最后一节课之后开回家的那段；地图上显示的是
              去程纯驾车时间，所以「当天通勤」会比地图数字多出缓冲时间。
            </p>
            <p class="meta tip">点地图标记或表格行可高亮对应学员；切换上面的日期可看当天路线。</p>

            <el-alert
              v-if="result.violations && result.violations.length"
              type="warning"
              :closable="false"
              class="mt"
              :title="`校验器发现 ${result.violations.length} 条问题：${result.violations[0]}`"
            />

            <div class="confirm-bar">
              <span class="meta">确认后生成课程，通知由下方逐人发送</span>
              <el-button type="primary" :loading="confirming" @click="confirmSchedule">
                确认方案
              </el-button>
            </div>
          </div>
        </section>

        <section v-if="confirmInfo" class="card enter enter-2">
          <div class="card-head">
            <span class="card-title">已生成</span>
            <div class="head-actions">
              <span class="meta">
                {{ confirmInfo.lessons_created }} 节课 · {{ confirmInfo.notifications.length }} 条通知
              </span>
              <button
                class="mini mini-primary"
                type="button"
                :disabled="sendingAll"
                @click="sendAll"
              >
                全部发送
              </button>
            </div>
          </div>

          <div class="noti-list">
            <div v-for="n in confirmInfo.notifications" :key="n.id" class="noti-row">
              <div class="noti-main">
                <span class="noti-name">{{ n.student_name || `课程 #${n.lesson_id}` }}</span>
                <span class="meta">{{ fmtSlot(n.start_at) }} · {{ maskPhone(n.phone) }}</span>
              </div>
              <span class="badge" :class="`is-${n.status}`">{{ statusText(n.status) }}</span>
              <div class="noti-actions">
                <button
                  type="button"
                  class="mini"
                  :disabled="notiBusy === n.id"
                  @click="copyConfirm(n)"
                >
                  复制链接
                </button>
                <button
                  type="button"
                  class="mini"
                  :disabled="notiBusy === n.id || n.status === 'confirmed'"
                  @click="mockConfirm(n)"
                >
                  模拟确认
                </button>
                <button
                  type="button"
                  class="mini mini-primary"
                  :disabled="notiBusy === n.id || n.status === 'confirmed'"
                  @click="sendOrResend(n)"
                >
                  {{ n.status === 'pending' ? '发送通知' : '重发' }}
                </button>
              </div>
            </div>
          </div>

          <p class="meta noti-hint">
            {{
              confirmInfo.notifications[0] && confirmInfo.notifications[0].verify
                ? '验证码通道：学员会收到 6 位验证码，打开链接输入后即确认。'
                : 'Mock 通道：短信全文打印在后端控制台，可复制链接发给学员。'
            }}
          </p>
        </section>
      </template>
    </template>
  </div>
</template>

<style scoped>
/* 选中的学员全部展示姓名，不折叠成 +N；放不下就换行 */
.student-select :deep(.el-select__wrapper) {
  align-items: flex-start;
  min-height: 40px;
  padding-top: 4px;
  padding-bottom: 4px;
}

.student-select :deep(.el-select__selection) {
  flex-wrap: wrap;
  gap: 4px;
}

.student-select :deep(.el-tag) {
  max-width: none;
}

.head-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

/* 选中的学员全部展示姓名，不折叠成 +N；放不下就换行 */
.student-select :deep(.el-select__wrapper) {
  align-items: flex-start;
  min-height: 40px;
  padding-top: 4px;
  padding-bottom: 4px;
}

.student-select :deep(.el-select__selection) {
  flex-wrap: wrap;
  gap: 4px;
}

.student-select :deep(.el-tag) {
  max-width: none;
}

.head-center {
  justify-content: center;
  text-align: center;
}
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

/* 按天分组的日程块：竖排阅读，比 5 列宽表在手机上友好 */
.day-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 12px;
}

.day-block {
  border: 1px solid var(--line);
  border-radius: 12px;
  overflow: hidden;
  background: var(--surface);
}

.day-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: var(--surface-2);
  border-bottom: 1px solid var(--line);
  font-size: 12px;
}

.day-date {
  font-weight: 600;
  font-size: 13px;
}

.day-week {
  color: var(--muted);
}

.day-travel {
  margin-left: auto;
  color: var(--ink-2);
}

.stops {
  list-style: none;
  margin: 0;
  padding: 0;
}

.stop {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  border-top: 1px solid var(--line);
  cursor: pointer;
  transition: background-color 0.15s;
}

.stop:first-child {
  border-top: 0;
}

.stop:hover {
  background: var(--surface-2);
}

.stop.active {
  background: #f1f4f9;
}

.stop-order {
  width: 16px;
  flex: 0 0 16px;
  color: var(--muted);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}

.stop-time {
  flex: 0 0 auto;
  min-width: 84px;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  color: var(--ink);
}

.stop-name {
  flex: 1 1 auto;
  min-width: 0;
  font-size: 14px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stop-dur {
  flex: 0 0 auto;
  color: var(--ink-2);
  font-size: 12px;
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

.noti-list {
  display: flex;
  flex-direction: column;
}

.noti-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 18px;
  border-top: 1px solid var(--line);
  flex-wrap: wrap;
}

.noti-row:first-child {
  border-top: 0;
}

.noti-main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  flex: 1 1 auto;
}

.noti-name {
  font-size: 14px;
  font-weight: 500;
}

.badge {
  flex: 0 0 auto;
  font-size: 11px;
  padding: 3px 8px;
  border-radius: 999px;
  border: 1px solid var(--line);
  color: var(--ink-2);
  background: var(--surface-2);
}

.badge.is-sent {
  border-color: #cdd9ee;
  background: #eef3fb;
  color: #2b5c9e;
}

.badge.is-confirmed {
  border-color: #c8e3d3;
  background: #edf7f1;
  color: #1d7a4c;
}

.badge.is-failed {
  border-color: #f0d3d0;
  background: #fdf3f2;
  color: var(--danger);
}

.noti-actions {
  display: flex;
  gap: 6px;
  flex: 0 0 auto;
}

.mini {
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--ink-2);
  border-radius: 8px;
  padding: 6px 10px;
  font-size: 12px;
  font-family: inherit;
  cursor: pointer;
  transition: color 0.15s, border-color 0.15s, background-color 0.15s;
}

.mini:hover:not(:disabled) {
  color: var(--ink);
  border-color: var(--line-strong);
  background: var(--surface-2);
}

.mini:disabled {
  opacity: 0.4;
  cursor: default;
}

/* 主操作（发送通知）比复制/模拟更显眼 */
.mini-primary {
  border-color: var(--ink);
  background: var(--ink);
  color: #fff;
}

.mini-primary:hover:not(:disabled) {
  background: #2b2b2b;
  border-color: #2b2b2b;
  color: #fff;
}

.noti-hint {
  padding: 10px 18px 14px;
  border-top: 1px solid var(--line);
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
