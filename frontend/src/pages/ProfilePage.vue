<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorText } from '../api/client'
import AppIcon from '../components/AppIcon.vue'

const router = useRouter()
const profile = ref(null)
const loading = ref(false)

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/coach/profile')
    profile.value = data
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    loading.value = false
  }
}

async function logout() {
  try {
    await ElMessageBox.confirm('退出后需要重新登录，确认退出吗？', '退出登录', {
      confirmButtonText: '退出',
      cancelButtonText: '取消',
      type: 'warning'
    })
  } catch {
    return
  }
  localStorage.removeItem('token')
  localStorage.removeItem('coachName')
  ElMessage.success('已退出登录')
  router.replace('/login')
}

// ---------------- 编辑教练信息 ----------------
const editVisible = ref(false)
const saving = ref(false)
const form = ref({
  name: '',
  depot_address: '',
  depot_city: '北京',
  daily_max_minutes: 480,
  work_start: '08:00',
  work_end: '20:00',
  time_preference: ''
})

function openEdit() {
  const p = profile.value
  if (!p) return
  form.value = {
    name: p.name || '',
    depot_address: p.depot_address || '',
    depot_city: p.depot_city || '北京',
    daily_max_minutes: p.daily_max_minutes || 480,
    work_start: p.work_start || '08:00',
    work_end: p.work_end || '20:00',
    time_preference: p.time_preference || ''
  }
  editVisible.value = true
}

async function saveProfile() {
  const f = form.value
  if (!f.depot_address.trim()) {
    ElMessage.warning('出发地必填，排课要用它做起点')
    return
  }
  saving.value = true
  try {
    const { data } = await api.patch('/coach/profile', {
      name: f.name.trim() || null,
      depot_address: f.depot_address.trim(),
      depot_city: f.depot_city.trim() || null,
      daily_max_minutes: f.daily_max_minutes,
      work_start: f.work_start,
      work_end: f.work_end,
      time_preference: f.time_preference.trim() || null
    })
    profile.value = data
    editVisible.value = false
    ElMessage.success('已保存')
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <section class="card enter">
      <div class="card-body profile-head">
        <div class="avatar">{{ (profile?.name || '教').slice(0, 1) }}</div>
        <div class="who">
          <h1 class="title-md">{{ profile?.name || '教练' }}</h1>
          <p class="meta">{{ profile?.phone || '-' }} · {{ profile?.depot_city || '-' }}</p>
        </div>
      </div>
    </section>

    <section class="stats enter enter-1">
      <div class="stat card">
        <span class="stat-value">{{ profile?.students_active ?? '-' }}</span>
        <span class="meta">活跃学员</span>
      </div>
      <div class="stat card">
        <span class="stat-value">{{ profile?.lessons_total ?? '-' }}</span>
        <span class="meta">课程总数</span>
      </div>
    </section>

    <section class="card enter enter-2">
      <div class="card-head">
        <span class="card-title">教练信息</span>
        <div class="head-actions">
          <span class="meta">排课参数</span>
          <button class="edit-btn" type="button" @click="openEdit">编辑</button>
        </div>
      </div>
      <ul class="rows" v-loading="loading">
        <li class="row-item">
          <span class="muted">出发地</span>
          <span>{{ profile?.depot_address || '-' }}</span>
        </li>
        <li class="row-item">
          <span class="muted">城市</span>
          <span>{{ profile?.depot_city || '-' }}</span>
        </li>
        <li class="row-item">
          <span class="muted">每日教学上限</span>
          <span>{{ profile?.daily_max_minutes ?? '-' }} 分钟</span>
        </li>
        <li class="row-item">
          <span class="muted">工作时段</span>
          <span>{{ profile?.work_start || '-' }} – {{ profile?.work_end || '-' }}</span>
        </li>
        <li class="row-item">
          <span class="muted">时间偏好</span>
          <span class="pref">{{ profile?.time_preference || '未设置' }}</span>
        </li>
      </ul>
    </section>

    <el-dialog v-model="editVisible" title="编辑教练信息" width="400px" align-center>
      <div class="edit-body">
        <div class="edit-field">
          <label>称呼</label>
          <el-input v-model="form.name" maxlength="20" placeholder="比如：王教练" />
        </div>
        <div class="edit-field">
          <label>出发地（排课起点）</label>
          <el-input v-model="form.depot_address" type="textarea" :rows="2" />
        </div>
        <div class="edit-field">
          <label>城市</label>
          <el-input v-model="form.depot_city" maxlength="20" />
        </div>
        <div class="edit-field">
          <label>每日教学上限（分钟）</label>
          <el-input-number v-model="form.daily_max_minutes" :min="60" :max="720" :step="30" />
        </div>
        <div class="edit-field two">
          <div>
            <label>上班时间</label>
            <el-time-picker
              v-model="form.work_start"
              format="HH:mm"
              value-format="HH:mm"
              :clearable="false"
              arrow-control
            />
          </div>
          <div>
            <label>下班时间</label>
            <el-time-picker
              v-model="form.work_end"
              format="HH:mm"
              value-format="HH:mm"
              :clearable="false"
              arrow-control
            />
          </div>
        </div>
        <div class="edit-field">
          <label>上课时间偏好（可选，交给模型理解）</label>
          <el-input v-model="form.time_preference" placeholder="比如：尽量不排周一早上" />
        </div>
      </div>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveProfile">保存</el-button>
      </template>
    </el-dialog>

    <el-button class="logout enter enter-3" size="large" :icon="undefined" @click="logout">
      <AppIcon name="logout" :size="18" />
      <span>退出登录</span>
    </el-button>
  </div>
</template>

<style scoped>
.head-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

.edit-btn {
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--ink-2);
  border-radius: 8px;
  padding: 5px 10px;
  font-size: 12px;
  font-family: inherit;
  cursor: pointer;
}

.edit-btn:hover {
  color: var(--ink);
  border-color: var(--line-strong);
}

.edit-body .edit-field {
  margin-bottom: 12px;
}

.edit-body .two {
  display: flex;
  gap: 10px;
}

.edit-body .two > div {
  flex: 1 1 0;
  /* 关键：允许收缩，否则时间选择器（默认 220px 宽）会把右列顶出弹窗 */
  min-width: 0;
}

/* 时间选择器默认固定宽度，这里强制跟随列宽 */
.edit-body .two :deep(.el-date-editor.el-input),
.edit-body .two :deep(.el-input) {
  width: 100%;
}

.edit-body .two :deep(.el-input__wrapper) {
  min-width: 0;
}

@media (max-width: 420px) {
  .edit-body .two {
    flex-direction: column;
  }
}

.edit-body label {
  display: block;
  margin-bottom: 6px;
  font-size: 13px;
  color: var(--ink-2);
}
.profile-head {
  display: flex;
  align-items: center;
  gap: 14px;
}

.avatar {
  width: 52px;
  height: 52px;
  border-radius: 50%;
  background: var(--ink);
  color: #fff;
  display: grid;
  place-items: center;
  font-size: 20px;
  font-weight: 600;
}

.who h1 {
  margin-bottom: 2px;
}

.stats {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  margin-top: 12px;
}

.stat {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 16px 18px;
}

.stat-value {
  font-size: 26px;
  font-weight: 650;
  letter-spacing: -0.02em;
  line-height: 1.2;
}

.card {
  margin-top: 12px;
}

.rows {
  list-style: none;
  margin: 0;
  padding: 0;
}

.row-item {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  padding: 14px 18px;
  font-size: 14px;
  border-top: 1px solid var(--line);
}

.row-item:first-child {
  border-top: 0;
}

.pref {
  text-align: right;
  color: var(--ink-2);
}

.logout {
  width: 100%;
  margin-top: 20px;
  height: 48px;
  border-radius: 12px;
  display: inline-flex;
  gap: 8px;
  color: var(--danger);
  border-color: var(--line);
    background: var(--surface);
}

.logout:hover {
  color: #fff;
  background: var(--danger);
  border-color: var(--danger);
}
</style>
