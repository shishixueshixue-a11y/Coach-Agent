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
        <span class="meta">排课参数</span>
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

    <el-button class="logout enter enter-3" size="large" :icon="undefined" @click="logout">
      <AppIcon name="logout" :size="18" />
      <span>退出登录</span>
    </el-button>
  </div>
</template>

<style scoped>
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
