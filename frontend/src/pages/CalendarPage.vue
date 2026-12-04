<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorText } from '../api/client'
import { fmtTime, todayISO } from '../utils/time'
import StudentPreferenceDialog from '../components/StudentPreferenceDialog.vue'

/**
 * 日历（月视图）+ 当天详情。
 * - 格子只放"时间 + 姓名"，状态用左侧小圆点表示，保持简洁；
 * - 点任意一天 → 下钻看当天详情，可新增 / 改时间 / 删除；
 * - 任何改动都会同时刷新月视图与详情，两边不会出现"改完这里没变"。
 */

const today = todayISO()
const cursor = ref(new Date(`${today}T00:00:00+08:00`)) // 当前月
const selectedDay = ref(today)

const monthLessons = ref([])
const dayLessons = ref([])
const loadingMonth = ref(false)
const loadingDay = ref(false)
// 切日期的请求序号：连续点不同日期时，只让最后一次响应落地
let daySeq = 0
const students = ref([])
const profile = ref(null)

// 当天路线：出发地 → 学员1 → 学员2 …（不画返程），每段里程/耗时来自 /api/map/route
const routeLegs = ref([])
const routeTotals = ref(null)
const loadingRoute = ref(false)

const STATUS = {
  pending: { label: '待确认', cls: 'pending' },
  confirmed: { label: '已确认', cls: 'confirmed' },
  completed: { label: '已完成', cls: 'completed' },
  cancelled: { label: '已取消', cls: 'cancelled' }
}

const WEEKDAYS = ['一', '二', '三', '四', '五', '六', '日']

const pad = (n) => String(n).padStart(2, '0')
const toISO = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`

const monthLabel = computed(() => {
  const d = cursor.value
  return `${d.getFullYear()} 年 ${d.getMonth() + 1} 月`
})

const monthStart = computed(() => {
  const d = cursor.value
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-01`
})

const monthEnd = computed(() => {
  const d = cursor.value
  const last = new Date(d.getFullYear(), d.getMonth() + 1, 0)
  return toISO(last)
})

const byDay = computed(() => {
  const map = {}
  monthLessons.value.forEach((l) => {
    if (!map[l.date]) map[l.date] = []
    map[l.date].push(l)
  })
  return map
})

const cells = computed(() => {
  const first = new Date(cursor.value.getFullYear(), cursor.value.getMonth(), 1)
  const offset = (first.getDay() + 6) % 7 // 周一开头
  const start = new Date(first)
  start.setDate(1 - offset)
  const list = []
  for (let i = 0; i < 42; i += 1) {
    const d = new Date(start)
    d.setDate(start.getDate() + i)
    const iso = toISO(d)
    list.push({
      iso,
      day: d.getDate(),
      inMonth: d.getMonth() === first.getMonth(),
      isToday: iso === today,
      isSelected: iso === selectedDay.value,
      lessons: byDay.value[iso] || []
    })
  }
  return list
})

const dayTitle = computed(() => {
  const d = new Date(`${selectedDay.value}T00:00:00+08:00`)
  const week = '日一二三四五六'[d.getDay()]
  return `${d.getMonth() + 1} 月 ${d.getDate()} 日 · 周${week}`
})

// 手动排课只列活跃学员：停课/毕业学员后端会 409，没必要让教练先踩一次
const activeStudents = computed(() => students.value.filter((s) => s.status === 'active'))

const daySummary = computed(() => {
  const list = dayLessons.value.filter((l) => l.type === 'lesson' && l.status !== 'cancelled')
  const minutes = list.reduce((sum, l) => sum + l.duration_minutes, 0)
  return { count: list.length, minutes }
})

async function loadMonth() {
  loadingMonth.value = true
  try {
    const { data } = await api.get('/lessons', {
      params: { date_from: monthStart.value, date_to: monthEnd.value, limit: 500 }
    })
    // 删除是软删（status=cancelled），日历上不再显示，历史仍留在库里
    monthLessons.value = data.filter((l) => l.status !== 'cancelled')
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    loadingMonth.value = false
  }
}

async function loadDay() {
  const seq = ++daySeq
  loadingDay.value = true
  dayLessons.value = []
  try {
    const { data } = await api.get('/lessons', { params: { date: selectedDay.value } })
    if (seq !== daySeq) return
    dayLessons.value = data.filter((l) => l.status !== 'cancelled')
  } catch (err) {
    if (seq !== daySeq) return
    ElMessage.error(errorText(err))
  } finally {
    if (seq === daySeq) loadingDay.value = false
  }
  await loadRoute(seq)
}

// ---------------- 当天路线 ----------------
function studentOf(lesson) {
  return students.value.find((s) => s.id === lesson.student_id) || null
}

const dayStops = computed(() =>
  dayLessons.value.filter((l) => l.type === 'lesson' && l.status !== 'cancelled')
)

const hasDepot = computed(() => Boolean(profile.value?.depot_lng && profile.value?.depot_lat))

async function loadRoute(seq = daySeq) {
  routeLegs.value = []
  routeTotals.value = null
  if (!hasDepot.value) return

  const points = [[profile.value.depot_lng, profile.value.depot_lat]]
  let missing = false
  dayStops.value.forEach((l) => {
    const s = studentOf(l)
    if (!s?.lng || !s?.lat) {
      missing = true
      return
    }
    points.push([s.lng, s.lat])
  })
  // 只要有一个学员缺坐标，整条路线就不画：否则段与段会对错人
  if (missing || points.length < 2) return

  loadingRoute.value = true
  try {
    const { data } = await api.post('/map/route', { points })
    if (seq !== daySeq) return
    routeLegs.value = data.legs
    routeTotals.value = data
  } catch {
    // 路线算不出来不该挡住日程：保留课程列表，只是不显示里程
    if (seq !== daySeq) return
    routeLegs.value = []
  } finally {
    if (seq === daySeq) loadingRoute.value = false
  }
}

// 事件类课程不参与路线，所以不能用列表下标直接对 routeLegs 取值
const legIndexByLesson = computed(() => {
  const map = {}
  let leg = 0
  dayLessons.value.forEach((l) => {
    if (l.type === 'lesson' && l.status !== 'cancelled') {
      map[l.id] = leg
      leg += 1
    }
  })
  return map
})

function legTextFor(lesson) {
  const index = legIndexByLesson.value[lesson.id]
  const leg = index === undefined ? null : routeLegs.value[index]
  if (!leg) return ''
  return `${(leg.distance_m / 1000).toFixed(1)} km · ${Math.round(leg.duration_s / 60)} 分钟`
}

const routeTotalText = computed(() => {
  if (!routeTotals.value) return ''
  const km = (routeTotals.value.distance_m / 1000).toFixed(1)
  return `${km} km · 驾车约 ${routeTotals.value.duration_minutes} 分钟`
})

// ---------------- 学员偏好 ----------------
const prefVisible = ref(false)
const prefStudent = ref(null)

function openPreference(student) {
  if (!student) return
  prefStudent.value = student
  prefVisible.value = true
}

function onPrefSaved(data) {
  const idx = students.value.findIndex((s) => s.id === data.id)
  if (idx >= 0) students.value[idx] = data
}

async function reloadAll() {
  await Promise.all([loadMonth(), loadDay()])
}

function pickDay(cell) {
  selectedDay.value = cell.iso
  lastAction.value = null
  if (!cell.inMonth) {
    cursor.value = new Date(`${cell.iso}T00:00:00+08:00`)
    loadMonth()
  }
  loadDay()
}

function shiftMonth(delta) {
  // 必须归一到 1 号再换月：否则 1/31 点"下个月"会溢出到 3 月，直接跳过 2 月。
  const d = new Date(cursor.value.getFullYear(), cursor.value.getMonth() + delta, 1)
  cursor.value = d
  selectedDay.value = toISO(d)
  lastAction.value = null
  reloadAll()
}

function goToday() {
  cursor.value = new Date(`${today}T00:00:00+08:00`)
  selectedDay.value = today
  lastAction.value = null
  reloadAll()
}

function shiftDay(delta) {
  const d = new Date(`${selectedDay.value}T00:00:00+08:00`)
  d.setDate(d.getDate() + delta)
  selectedDay.value = toISO(d)
  cursor.value = new Date(`${selectedDay.value}T00:00:00+08:00`)
  lastAction.value = null
  reloadAll()
}

// ---------------- 时间计算 ----------------
function addMinutes(hhmm, minutes) {
  const [h, m] = hhmm.split(':').map(Number)
  const total = h * 60 + m + minutes
  const dayShift = Math.floor(total / 1440)
  const rest = ((total % 1440) + 1440) % 1440
  return {
    hhmm: `${pad(Math.floor(rest / 60))}:${pad(rest % 60)}`,
    dayShift
  }
}

function toISOString(dayISO, hhmm, dayShift = 0) {
  const [h, m] = hhmm.split(':').map(Number)
  const d = new Date(`${dayISO}T00:00:00+08:00`)
  d.setDate(d.getDate() + dayShift)
  d.setHours(h, m, 0, 0)
  // 跨天时要落到第二天；统一带 +08:00，后端按 aware datetime 校验
  return `${toISO(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}:00+08:00`
}

// ---------------- 改时间 ----------------
const editVisible = ref(false)
const editSaving = ref(false)
const editLesson = ref(null)
const editForm = ref({ id: null, name: '', day: '', start: '09:00', duration: 90 })

// 最近一次写操作：删除/改时间都留一份可撤销的快照
const lastAction = ref(null)

async function undoLast() {
  const action = lastAction.value
  if (!action) return
  try {
    if (action.kind === 'delete') {
      await api.post(`/lessons/${action.lesson.id}/restore`)
      // 删的是已确认课程：恢复状态后补一次确认，才算真的回到删除前
      if (action.lesson.status === 'confirmed') {
        await api.post(`/lessons/${action.lesson.id}/confirm`)
      }
    } else {
      await api.patch(`/lessons/${action.lesson.id}`, {
        start_at: action.prev.start_at,
        end_at: action.prev.end_at,
        duration_minutes: action.prev.duration_minutes
      })
      // 改时间会把已确认课程打回 pending 并发出改课通知；
      // 撤销时状态也要一起还原，否则界面说"已撤销"、课程却还是待确认。
      if (action.prev.status === 'confirmed') {
        await api.post(`/lessons/${action.lesson.id}/confirm`)
      }
    }
    lastAction.value = null
    ElMessage.success('已撤销')
    await reloadAll()
  } catch (err) {
    ElMessage.error(errorText(err))
  }
}

const editEndPreview = computed(() => {
  const { hhmm, dayShift } = addMinutes(editForm.value.start, editForm.value.duration)
  return dayShift > 0 ? `${hhmm}（次日）` : hhmm
})

function openEdit(lesson) {
  editLesson.value = lesson
  editForm.value = {
    id: lesson.id,
    name: lesson.student_name || '个人事务',
    day: lesson.date,
    start: fmtTime(lesson.start_at),
    duration: lesson.duration_minutes
  }
  editVisible.value = true
}

async function saveEdit() {
  const { id, day, start, duration } = editForm.value
  const { dayShift } = addMinutes(start, duration)
  editSaving.value = true
  try {
    await api.patch(`/lessons/${id}`, {
      start_at: toISOString(day, start, 0),
      end_at: toISOString(day, addMinutes(start, duration).hhmm, dayShift),
      duration_minutes: duration
    })
    editVisible.value = false
    const prev = editLesson.value
      ? {
          start_at: editLesson.value.start_at,
          end_at: editLesson.value.end_at,
          duration_minutes: editLesson.value.duration_minutes,
          status: editLesson.value.status
        }
      : null
    lastAction.value = prev ? { kind: 'update', lesson: editLesson.value, prev } : null
    ElMessage.success('时间已更新')
    await reloadAll()
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    editSaving.value = false
  }
}

// ---------------- 删除 ----------------
async function removeLesson(lesson) {
  const label = `${fmtTime(lesson.start_at)} ${lesson.student_name || '个人事务'}`
  try {
    await ElMessageBox.confirm(`确定删除「${label}」这节课吗？删除后不可恢复。`, '删除课程', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    // 已确认的课程需要显式 force，避免误删
    await api.delete(`/lessons/${lesson.id}`, {
      params: { force: lesson.status === 'confirmed' }
    })
    lastAction.value = { kind: 'delete', lesson }
    ElMessage.success('已删除')
    await reloadAll()
  } catch (err) {
    ElMessage.error(errorText(err))
  }
}

// ---------------- 手动确认（教练代学员确认）----------------
const confirmVisible = ref(false)
const confirmTarget = ref(null)
const confirmSaving = ref('') // '' | 'confirm' | 'cancel'

function openConfirm(lesson) {
  if (!lesson || lesson.status !== 'pending') return
  confirmTarget.value = lesson
  confirmVisible.value = true
}

async function confirmFromDialog() {
  const lesson = confirmTarget.value
  if (!lesson) return
  confirmSaving.value = 'confirm'
  try {
    await api.post(`/lessons/${lesson.id}/confirm`)
    confirmVisible.value = false
    ElMessage.success('课程已确认')
    await reloadAll()
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    confirmSaving.value = ''
  }
}

async function cancelFromDialog() {
  const lesson = confirmTarget.value
  if (!lesson) return
  confirmSaving.value = 'cancel'
  try {
    await api.delete(`/lessons/${lesson.id}`)
    confirmVisible.value = false
    ElMessage.success('课程已取消')
    await reloadAll()
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    confirmSaving.value = ''
  }
}

// ---------------- 新增（手动排课）----------------
const createVisible = ref(false)
const createSaving = ref(false)
const createForm = ref({ student_id: null, start: '09:00', duration: 90, address: '' })

const createEndPreview = computed(() => {
  const { hhmm, dayShift } = addMinutes(createForm.value.start, createForm.value.duration)
  return dayShift > 0 ? `${hhmm}（次日）` : hhmm
})

async function loadStudents() {
  try {
    const { data } = await api.get('/students', { params: { limit: 200 } })
    students.value = data
  } catch {
    students.value = []
  }
}

function openCreate() {
  createForm.value = { student_id: null, start: '09:00', duration: 90, address: '' }
  createVisible.value = true
  if (students.value.length === 0) loadStudents()
}

function onStudentChange(id) {
  const s = students.value.find((x) => x.id === id)
  if (!s) return
  createForm.value.address = s.address || ''
  // 选中带偏好的学员时，时长默认跟偏好走；仍可手动改
  if (s.preferred_duration) createForm.value.duration = s.preferred_duration
}

async function saveCreate() {
  const { student_id: studentId, start, duration, address } = createForm.value
  if (!studentId) {
    ElMessage.warning('请选择学员')
    return
  }
  const student = students.value.find((x) => x.id === studentId)
  const { hhmm, dayShift } = addMinutes(start, duration)
  createSaving.value = true
  try {
    await api.post('/lessons', {
      student_id: studentId,
      type: 'lesson',
      start_at: toISOString(selectedDay.value, start, 0),
      end_at: toISOString(selectedDay.value, hhmm, dayShift),
      duration_minutes: duration,
      address: address || student?.address || null,
      lng: student?.lng ?? null,
      lat: student?.lat ?? null
    })
    createVisible.value = false
    ElMessage.success('已排课')
    await reloadAll()
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    createSaving.value = false
  }
}

async function loadProfile() {
  try {
    const { data } = await api.get('/coach/profile')
    profile.value = data
  } catch {
    profile.value = null
  }
}

onMounted(async () => {
  // 先把学员与出发地拿到：当天路线要用它们的坐标
  await Promise.all([loadStudents(), loadProfile()])
  await Promise.all([loadMonth(), loadDay()])
})
</script>

<template>
  <div class="page">
    <section class="card">
      <header class="cal-head">
        <div class="row">
          <button class="nav-btn" type="button" title="上个月" @click="shiftMonth(-1)">‹</button>
          <span class="cal-title">{{ monthLabel }}</span>
          <button class="nav-btn" type="button" title="下个月" @click="shiftMonth(1)">›</button>
          <button class="today-btn" type="button" @click="goToday">今天</button>
        </div>
        <span class="meta">点某一天查看详情；待确认的课点状态徽标可手动确认</span>
      </header>

      <div class="weekdays">
        <span v-for="w in WEEKDAYS" :key="w">周{{ w }}</span>
      </div>

      <div class="grid" :class="{ loading: loadingMonth }">
        <button
          v-for="cell in cells"
          :key="cell.iso"
          type="button"
          class="cell"
          :class="{ dim: !cell.inMonth, today: cell.isToday, selected: cell.isSelected }"
          @click="pickDay(cell)"
        >
          <span class="day-num">{{ cell.day }}</span>
          <span class="chips">
            <span
              v-for="l in cell.lessons"
              :key="l.id"
              class="chip"
              :class="STATUS[l.status]?.cls"
            >
              <i class="dot" />
              <span class="chip-time">{{ fmtTime(l.start_at) }}</span>
              <span class="chip-name">{{ l.student_name || '事务' }}</span>
            </span>
          </span>
        </button>
      </div>
    </section>

    <section class="card detail">
      <header class="detail-head">
        <div>
          <span class="detail-title">{{ dayTitle }}</span>
          <span class="meta">
            {{ daySummary.count }} 节课 · 教学 {{ daySummary.minutes }} 分钟
          </span>
        </div>
        <div class="detail-actions">
          <button class="mini" type="button" @click="shiftDay(-1)">前一天</button>
          <button class="mini" type="button" @click="shiftDay(1)">后一天</button>
          <button class="mini mini-primary" type="button" @click="openCreate">＋ 手动排课</button>
        </div>
      </header>

      <div v-if="lastAction" class="undo-bar">
        <span class="meta">
          {{ lastAction.kind === 'delete' ? '刚删除了一节课' : '刚修改了上课时间' }}
        </span>
        <button class="mini" type="button" @click="undoLast">撤销</button>
      </div>

      <div v-if="dayLessons.length === 0" class="empty">
        <span class="meta">{{ loadingDay ? '加载中…' : '这天还没有安排' }}</span>
      </div>

      <template v-else>
        <div v-if="hasDepot" class="route-head">
          <span class="route-from">出发地 · {{ profile.depot_address }}</span>
          <span class="meta">
            {{ loadingRoute ? '路线计算中…' : routeTotalText || '无可算路线' }}
          </span>
        </div>

        <ul class="day-list">
          <template v-for="(l, i) in dayLessons" :key="l.id">
            <li v-if="hasDepot && legTextFor(l)" class="leg-row">
              <span class="leg-line" />
              <span class="meta">↓ 上一站到此处 · {{ legTextFor(l) }}</span>
            </li>
            <li class="day-row">
              <div class="time-col">
                <span class="time">{{ fmtTime(l.start_at) }}</span>
                <span class="meta">{{ fmtTime(l.end_at) }}</span>
              </div>
              <div class="info-col">
                <span class="name">{{ l.student_name || '个人事务' }}</span>
                <span class="meta ellipsis">{{ l.address || '地点待定' }}</span>
              </div>
              <button
                v-if="l.status === 'pending'"
                class="badge badge-action"
                :class="STATUS[l.status]?.cls"
                type="button"
                title="点击手动确认这节课"
                @click="openConfirm(l)"
              >
                {{ STATUS[l.status]?.label || l.status }}
              </button>
              <span v-else class="badge" :class="STATUS[l.status]?.cls">
                {{ STATUS[l.status]?.label || l.status }}
              </span>
              <div class="ops">
                <button
                  v-if="l.student_id"
                  class="mini"
                  type="button"
                  @click="openPreference(studentOf(l))"
                >
                  偏好
                </button>
                <button class="mini" type="button" @click="openEdit(l)">改时间</button>
                <button class="mini danger" type="button" @click="removeLesson(l)">删除</button>
              </div>
            </li>
          </template>
        </ul>
      </template>
    </section>

    <!-- 改时间：时分滚动选择器 -->
    <el-dialog v-model="editVisible" title="修改上课时间" width="360px" align-center>
      <div class="dialog-body">
        <p class="meta">{{ editForm.name }} · {{ editForm.day }}</p>
        <div class="field">
          <label>开始时间</label>
          <el-time-picker
            v-model="editForm.start"
            format="HH:mm"
            value-format="HH:mm"
            :clearable="false"
            arrow-control
            placeholder="选择时分"
          />
        </div>
        <div class="field">
          <label>时长</label>
          <el-radio-group v-model="editForm.duration">
            <el-radio-button :value="60">60 分钟</el-radio-button>
            <el-radio-button :value="90">90 分钟</el-radio-button>
            <el-radio-button :value="120">120 分钟</el-radio-button>
          </el-radio-group>
        </div>
        <p class="meta">结束时间：{{ editEndPreview }}</p>
      </div>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="editSaving" @click="saveEdit">保存</el-button>
      </template>
    </el-dialog>

    <StudentPreferenceDialog
      v-model="prefVisible"
      :student="prefStudent"
      @saved="onPrefSaved"
    />

    <!-- 待确认课程：教练代学员确认 / 取消 -->
    <el-dialog v-model="confirmVisible" title="确认这节课" width="380px" align-center>
      <div v-if="confirmTarget" class="dialog-body">
        <p class="confirm-name">{{ confirmTarget.student_name || '个人事务' }}</p>
        <dl class="confirm-meta">
          <div>
            <dt>时间</dt>
            <dd>
              {{ confirmTarget.date }} {{ fmtTime(confirmTarget.start_at) }}–{{
                fmtTime(confirmTarget.end_at)
              }}
            </dd>
          </div>
          <div>
            <dt>地点</dt>
            <dd>{{ confirmTarget.address || '地点待定' }}</dd>
          </div>
          <div>
            <dt>时长</dt>
            <dd>{{ confirmTarget.duration_minutes }} 分钟</dd>
          </div>
        </dl>
        <p class="confirm-tip">
          适用于学员已通过电话/微信口头确认的情况。确认后状态变为「已确认」，不会额外发送短信；
          如果学员还没回复，请先在排课页发送通知。
        </p>
      </div>
      <template #footer>
        <el-button :disabled="!!confirmSaving" @click="confirmVisible = false">关闭</el-button>
        <el-button
          type="danger"
          plain
          :loading="confirmSaving === 'cancel'"
          :disabled="confirmSaving === 'confirm'"
          @click="cancelFromDialog"
        >
          取消这节课
        </el-button>
        <el-button
          type="primary"
          :loading="confirmSaving === 'confirm'"
          :disabled="confirmSaving === 'cancel'"
          @click="confirmFromDialog"
        >
          确认课程
        </el-button>
      </template>
    </el-dialog>

    <!-- 手动排课 -->
    <el-dialog v-model="createVisible" title="手动排课" width="380px" align-center>
      <div class="dialog-body">
        <p class="meta">{{ selectedDay }}</p>
        <div class="field">
          <label>学员</label>
          <el-select
            v-model="createForm.student_id"
            placeholder="选择学员"
            filterable
            style="width: 100%"
            @change="onStudentChange"
          >
            <el-option v-for="s in activeStudents" :key="s.id" :label="s.name" :value="s.id" />
          </el-select>
        </div>
        <div class="field">
          <label>开始时间</label>
          <el-time-picker
            v-model="createForm.start"
            format="HH:mm"
            value-format="HH:mm"
            :clearable="false"
            arrow-control
            placeholder="选择时分"
          />
        </div>
        <div class="field">
          <label>时长</label>
          <el-radio-group v-model="createForm.duration">
            <el-radio-button :value="60">60</el-radio-button>
            <el-radio-button :value="90">90</el-radio-button>
            <el-radio-button :value="120">120</el-radio-button>
          </el-radio-group>
        </div>
        <div class="field">
          <label>地点</label>
          <el-input v-model="createForm.address" placeholder="默认用学员地址" />
        </div>
        <p class="meta">结束时间：{{ createEndPreview }}</p>
      </div>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" :loading="createSaving" @click="saveCreate">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.page {
  max-width: 1080px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.cal-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 16px;
  border-bottom: 1px solid var(--line);
  flex-wrap: wrap;
  gap: 8px;
}

.row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.cal-title {
  font-weight: 600;
  font-size: 15px;
  min-width: 110px;
  text-align: center;
}

.nav-btn {
  width: 30px;
  height: 30px;
  border-radius: 8px;
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--ink-2);
  font-size: 16px;
  line-height: 1;
  cursor: pointer;
}

.nav-btn:hover {
  border-color: var(--line-strong);
  color: var(--ink);
}

.today-btn {
  margin-left: 6px;
  padding: 5px 10px;
  border-radius: 8px;
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--ink-2);
  font-size: 12px;
  cursor: pointer;
}

.today-btn:hover {
  color: var(--ink);
  border-color: var(--line-strong);
}

.weekdays {
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  padding: 8px 8px 0;
  color: var(--muted);
  font-size: 12px;
  text-align: center;
}

.grid {
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  gap: 1px;
  background: var(--line);
  border-top: 1px solid var(--line);
  margin-top: 8px;
}

.grid.loading {
  opacity: 0.6;
}

.cell {
  min-height: 96px;
  padding: 6px 6px 8px;
  border: 0;
  background: var(--surface);
  text-align: left;
  display: flex;
  flex-direction: column;
  gap: 4px;
  cursor: pointer;
  font-family: inherit;
}

.cell:hover {
  background: var(--surface-2);
}

.cell.dim {
  background: #fbfbf9;
}

.cell.dim .day-num {
  color: var(--muted);
}

.cell.today .day-num {
  background: var(--ink);
  color: #fff;
  border-radius: 999px;
  padding: 1px 7px;
}

.cell.selected {
  box-shadow: inset 0 0 0 2px var(--ink);
  border-radius: 6px;
}

.day-num {
  font-size: 12px;
  color: var(--ink-2);
  align-self: flex-start;
}

.chips {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.chip {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  line-height: 1.5;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex: 0 0 6px;
  background: var(--muted);
}

.chip.pending .dot {
  background: #d99a2b;
}

.chip.confirmed .dot {
  background: #1d8a4f;
}

.chip.completed .dot {
  background: #8a8a80;
}

.chip.cancelled .dot {
  background: #c0392b;
}

.chip-time {
  color: var(--ink-2);
  font-variant-numeric: tabular-nums;
}

.chip-name {
  color: var(--ink);
  overflow: hidden;
  text-overflow: ellipsis;
}

.more {
  font-size: 11px;
  color: var(--muted);
}

.detail {
  padding-bottom: 4px;
}

.detail-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--line);
  flex-wrap: wrap;
}

.detail-title {
  font-weight: 600;
  margin-right: 10px;
}

.detail-actions {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.undo-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 16px;
  background: #fdf8e8;
  border-bottom: 1px solid #f0e3bd;
}

.route-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  padding: 10px 16px;
  border-bottom: 1px solid var(--line);
  background: var(--surface-2);
  font-size: 12px;
  flex-wrap: wrap;
}

.route-from {
  color: var(--ink);
  font-weight: 500;
}

.leg-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 16px 4px 22px;
}

.leg-line {
  width: 1px;
  height: 18px;
  background: repeating-linear-gradient(
    to bottom,
    var(--line-strong) 0,
    var(--line-strong) 3px,
    transparent 3px,
    transparent 6px
  );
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

.mini:hover {
  color: var(--ink);
  border-color: var(--line-strong);
  background: var(--surface-2);
}

.mini-primary {
  border-color: var(--ink);
  background: var(--ink);
  color: #fff;
}

.mini-primary:hover {
  background: #2b2b2b;
  border-color: #2b2b2b;
  color: #fff;
}

.mini.danger:hover {
  color: var(--danger);
  border-color: #e7c3bf;
  background: #fdf3f2;
}

.day-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.day-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  border-top: 1px solid var(--line);
  flex-wrap: wrap;
}

.day-row:first-child {
  border-top: 0;
}

.time-col {
  display: flex;
  flex-direction: column;
  min-width: 52px;
}

.time {
  font-variant-numeric: tabular-nums;
  font-size: 14px;
}

.info-col {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  flex: 1 1 160px;
}

.name {
  font-size: 14px;
  font-weight: 500;
}

.ellipsis {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.badge {
  font-size: 11px;
  padding: 3px 8px;
  border-radius: 999px;
  border: 1px solid var(--line);
  background: var(--surface-2);
  color: var(--ink-2);
  flex: 0 0 auto;
}

.badge.pending {
  border-color: #ecd9b0;
  background: #fdf6e6;
  color: #8a6218;
}

.badge.confirmed {
  border-color: #c8e3d3;
  background: #edf7f1;
  color: #1d7a4c;
}

.badge.cancelled {
  border-color: #f0d3d0;
  background: #fdf3f2;
  color: var(--danger);
}

/* 待确认徽标本身就是"手动确认"入口 */
.badge-action {
  cursor: pointer;
  font-family: inherit;
  line-height: inherit;
  box-sizing: border-box;
  appearance: none;
  transition:
    background 0.15s ease,
    border-color 0.15s ease;
}

.badge-action::after {
  content: "›";
  margin-left: 3px;
  opacity: 0.55;
}

.badge-action:hover {
  border-color: #c9a34a;
  background: #fbefd2;
}

.badge-action:focus-visible {
  outline: 2px solid #c9a34a;
  outline-offset: 2px;
}

.confirm-name {
  margin: 0 0 12px;
  font-size: 17px;
  font-weight: 600;
}

.confirm-meta {
  display: grid;
  gap: 10px;
  margin: 0 0 14px;
}

.confirm-meta > div {
  display: grid;
  grid-template-columns: 44px 1fr;
  gap: 10px;
  font-size: 14px;
}

.confirm-meta dt {
  color: var(--ink-3);
}

.confirm-meta dd {
  margin: 0;
  color: var(--ink);
}

.confirm-tip {
  margin: 0;
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--surface-2);
  color: var(--ink-2);
  font-size: 12px;
  line-height: 1.6;
}

.ops {
  display: flex;
  gap: 6px;
  flex: 0 0 auto;
}

.empty {
  padding: 28px 16px;
  text-align: center;
}

.dialog-body .field {
  margin-bottom: 12px;
}

.dialog-body label {
  display: block;
  margin-bottom: 6px;
  font-size: 13px;
  color: var(--ink-2);
}

@media (max-width: 640px) {
  .cell {
    min-height: 78px;
    padding: 4px;
  }

  .chip-name {
    display: none;
  }

  .chip-time {
    font-size: 10px;
  }

  .weekdays {
    font-size: 11px;
  }
}
</style>
