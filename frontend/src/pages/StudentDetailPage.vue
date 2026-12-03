<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorText } from '../api/client'
import AppIcon from '../components/AppIcon.vue'
import StudentPreferenceDialog from '../components/StudentPreferenceDialog.vue'

const route = useRoute()
const router = useRouter()

const student = ref(null)
const loading = ref(false)
const changing = ref(false)

const statusMap = {
  active: { label: '活跃', type: 'success' },
  paused: { label: '暂停', type: 'warning' },
  graduated: { label: '已毕业', type: 'info' },
  deleted: { label: '已删除', type: 'danger' }
}

const status = computed(() => statusMap[student.value?.status] || { label: '-', type: 'info' })

// ---------------- 偏好 ----------------
const prefVisible = ref(false)
const WEEKDAY_LABELS = { 1: '周一', 2: '周二', 3: '周三', 4: '周四', 5: '周五', 6: '周六', 7: '周日' }

const weekdayText = computed(() => {
  const days = student.value?.preferred_weekdays
  if (!days || days.length === 0) return '未设置'
  return days.map((d) => WEEKDAY_LABELS[d] || d).join('、')
})

function onPrefSaved(data) {
  student.value = data
}

// ---------------- 编辑资料 ----------------
const editVisible = ref(false)
const saving = ref(false)
const editForm = ref({ name: '', phone: '', address: '', note: '' })

function openEdit() {
  const s = student.value
  if (!s) return
  editForm.value = {
    name: s.name,
    phone: s.phone,
    address: s.address,
    note: s.note || ''
  }
  editVisible.value = true
}

async function saveEdit() {
  const form = editForm.value
  if (!form.name.trim() || !form.phone.trim() || !form.address.trim()) {
    ElMessage.warning('姓名、手机号、地址都不能为空')
    return
  }
  saving.value = true
  try {
    const { data } = await api.patch(`/students/${student.value.id}`, {
      name: form.name.trim(),
      phone: form.phone.trim(),
      address: form.address.trim(),
      note: form.note
    })
    student.value = data
    editVisible.value = false
    ElMessage.success('资料已更新')
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    saving.value = false
  }
}

const progress = computed(() => {
  const s = student.value
  if (!s || !s.purchased_minutes) return null
  return Math.min(100, Math.round((s.driving_minutes / s.purchased_minutes) * 100))
})

async function load() {
  loading.value = true
  try {
    const { data } = await api.get(`/students/${route.params.id}`)
    student.value = data
  } catch (err) {
    ElMessage.error(errorText(err))
    router.replace('/students')
  } finally {
    loading.value = false
  }
}

async function changeStatus(next) {
  const label = statusMap[next].label
  try {
    await ElMessageBox.confirm(`确认把「${student.value.name}」改为${label}吗？`, '状态变更', {
      confirmButtonText: '确认',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  changing.value = true
  try {
    const { data } = await api.patch(`/students/${student.value.id}/status`, { status: next })
    student.value = data
    ElMessage.success(`已改为${label}`)
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    changing.value = false
  }
}

function back() {
  router.push('/students')
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="topbar-row enter">
      <button class="back" type="button" @click="back">
        <AppIcon name="back" :size="18" />
        <span>学员</span>
      </button>
      <el-tag :type="status.type" size="small" effect="plain">{{ status.label }}</el-tag>
    </div>

    <section v-if="student" class="card enter enter-1">
      <div class="card-body hero">
        <span class="avatar">{{ student.name.slice(0, 1) }}</span>
        <div class="who">
          <h1 class="title-md">{{ student.name }}</h1>
          <p class="meta">ID {{ student.id }}</p>
        </div>
      </div>
    </section>

    <section v-if="student" class="card enter enter-2">
      <div class="card-head">
        <span class="card-title">档案</span>
        <button class="pref-btn" type="button" @click="openEdit">编辑资料</button>
      </div>
      <ul class="rows">
        <li class="row-item">
          <span class="muted">手机号</span>
          <span>{{ student.phone }}</span>
        </li>
        <li class="row-item">
          <span class="muted">上课地址</span>
          <span class="right">{{ student.address }}</span>
        </li>
        <li class="row-item">
          <span class="muted">城市</span>
          <span>{{ student.city || '-' }}</span>
        </li>
        <li class="row-item">
          <span class="muted">备注</span>
          <span class="right">{{ student.note || '无' }}</span>
        </li>
      </ul>
    </section>

    <section v-if="student" class="card enter enter-3">
      <div class="card-head">
        <span class="card-title">课时</span>
        <span class="meta">购买 {{ student.purchased_minutes }} 分钟</span>
      </div>
      <div class="card-body">
        <div class="minutes">
          <div class="minute">
            <span class="value">{{ student.driving_minutes }}</span>
            <span class="meta">驾驶课时（分钟）</span>
          </div>
          <div class="minute">
            <span class="value">{{ student.work_minutes }}</span>
            <span class="meta">工作课时（分钟）</span>
          </div>
        </div>

        <el-progress
          v-if="progress !== null"
          class="bar"
          :percentage="progress"
          :stroke-width="6"
          :show-text="false"
          color="#141414"
        />
        <p v-if="progress !== null" class="meta bar-label">
          已完成 {{ progress }}%（{{ student.driving_minutes }} / {{ student.purchased_minutes }} 分钟）
        </p>
      </div>
    </section>

    <section v-if="student" class="card enter enter-3">
      <div class="card-head">
        <span class="card-title">上课偏好</span>
        <button class="pref-btn" type="button" @click="prefVisible = true">编辑偏好</button>
      </div>
      <ul class="rows">
        <li class="row-item">
          <span class="muted">偏好时长</span>
          <span>{{ student.preferred_duration ? `${student.preferred_duration} 分钟` : '未设置' }}</span>
        </li>
        <li class="row-item">
          <span class="muted">偏好星期</span>
          <span>{{ weekdayText }}</span>
        </li>
        <li class="row-item">
          <span class="muted">硬性限制</span>
          <span class="right">{{ student.time_preference_hard || '无' }}</span>
        </li>
        <li class="row-item">
          <span class="muted">软性偏好</span>
          <span class="right">{{ student.time_preference_soft || '无' }}</span>
        </li>
      </ul>
    </section>

    <div v-if="student" class="actions enter enter-3">
      <el-button
        v-if="student.status === 'active'"
        :loading="changing"
        round
        @click="changeStatus('paused')"
      >
        暂停
      </el-button>
      <el-button
        v-if="student.status === 'paused'"
        :loading="changing"
        round
        @click="changeStatus('active')"
      >
        恢复
      </el-button>
      <el-button
        v-if="student.status === 'active'"
        :loading="changing"
        round
        @click="changeStatus('graduated')"
      >
        毕业
      </el-button>
    </div>

    <p v-if="!student && loading" class="meta loading">加载中…</p>

    <el-dialog v-model="editVisible" title="编辑学员资料" width="380px" align-center>
      <div class="edit-body">
        <div class="edit-field">
          <label>姓名</label>
          <el-input v-model="editForm.name" maxlength="20" />
        </div>
        <div class="edit-field">
          <label>手机号</label>
          <el-input v-model="editForm.phone" maxlength="11" />
        </div>
        <div class="edit-field">
          <label>上课地址（改动会重新计算坐标）</label>
          <el-input v-model="editForm.address" type="textarea" :rows="2" />
        </div>
        <div class="edit-field">
          <label>备注</label>
          <el-input v-model="editForm.note" type="textarea" :rows="2" />
        </div>
      </div>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveEdit">保存</el-button>
      </template>
    </el-dialog>

    <StudentPreferenceDialog v-model="prefVisible" :student="student" @saved="onPrefSaved" />
  </div>
</template>

<style scoped>
.edit-body .edit-field {
  margin-bottom: 12px;
}

.edit-body label {
  display: block;
  margin-bottom: 6px;
  font-size: 13px;
  color: var(--ink-2);
}
.pref-btn {
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--ink-2);
  border-radius: 8px;
  padding: 5px 10px;
  font-size: 12px;
  font-family: inherit;
  cursor: pointer;
  transition: color 0.15s, border-color 0.15s, background-color 0.15s;
}

.pref-btn:hover {
  color: var(--ink);
  border-color: var(--line-strong);
  background: var(--surface-2);
}
.topbar-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.back {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border: 0;
  background: transparent;
  color: var(--muted);
  font-size: 14px;
  padding: 6px 4px;
  cursor: pointer;
  transition: color 0.15s;
}

.back:hover {
  color: var(--ink);
}

.card {
  margin-top: 12px;
}

.hero {
  display: flex;
  align-items: center;
  gap: 14px;
}

.avatar {
  width: 54px;
  height: 54px;
  border-radius: 50%;
  background: var(--ink);
  color: #fff;
  display: grid;
  place-items: center;
  font-size: 20px;
  font-weight: 600;
  flex-shrink: 0;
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
  padding: 13px 18px;
  font-size: 14px;
  border-top: 1px solid var(--line);
}

.row-item:first-child {
  border-top: 0;
}

.right {
  text-align: right;
  color: var(--ink-2);
  max-width: 68%;
}

.minutes {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  margin-bottom: 16px;
}

.minute {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.value {
  font-size: 26px;
  font-weight: 650;
  letter-spacing: -0.02em;
  line-height: 1.2;
}

.bar {
  margin-top: 4px;
}

.bar-label {
  margin-top: 8px;
}

.actions {
  display: flex;
  gap: 10px;
  margin-top: 16px;
}

.actions :deep(.el-button) {
  flex: 1;
  height: 44px;
}

.loading {
  text-align: center;
  margin-top: 40px;
}
</style>
