<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api, errorText } from '../api/client'
import AppIcon from '../components/AppIcon.vue'

const router = useRouter()
const students = ref([])
const loading = ref(false)
const dialog = ref(false)
const saving = ref(false)

const emptyForm = () => ({
  name: '',
  phone: '',
  address: '',
  purchased_minutes: 360,
  preferred_duration: 60,
  note: ''
})
const form = ref(emptyForm())

const statusMap = {
  active: { label: '活跃', type: 'success' },
  paused: { label: '暂停', type: 'warning' },
  graduated: { label: '已毕业', type: 'info' },
  deleted: { label: '已删除', type: 'danger' }
}

const activeCount = computed(() => students.value.filter((s) => s.status === 'active').length)

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/students', { params: { limit: 200 } })
    students.value = data
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    loading.value = false
  }
}

function openDetail(student) {
  router.push(`/students/${student.id}`)
}

function openCreate() {
  form.value = emptyForm()
  dialog.value = true
}

async function createStudent() {
  if (!form.value.name || !form.value.phone || !form.value.address) {
    ElMessage.warning('姓名、手机号、地址都是必填')
    return
  }
  saving.value = true
  try {
    await api.post('/students', form.value)
    ElMessage.success('建档成功')
    dialog.value = false
    await load()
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
    <header class="head enter">
      <div>
        <h1 class="title-lg">学员</h1>
        <p class="meta">{{ students.length }} 人 · {{ activeCount }} 人在学</p>
      </div>
      <el-button type="primary" round @click="openCreate">新增</el-button>
    </header>

    <section class="list card enter enter-1" v-loading="loading">
      <button
        v-for="student in students"
        :key="student.id"
        type="button"
        class="item"
        @click="openDetail(student)"
      >
        <span class="initial">{{ student.name.slice(0, 1) }}</span>
        <span class="main">
          <span class="name">{{ student.name }}</span>
          <span class="meta">ID {{ student.id }}</span>
        </span>
        <span class="status-dot" :class="student.status" />
        <AppIcon name="back" class="chevron" :size="18" />
      </button>

      <div v-if="!loading && students.length === 0" class="empty">
        <p class="muted">还没有学员</p>
        <el-button type="primary" round @click="openCreate">新增第一个学员</el-button>
      </div>
    </section>

    <p class="foot meta enter enter-2">点任意一行查看档案、课时与偏好</p>

    <el-dialog v-model="dialog" title="新增学员" width="520px">
      <el-form label-width="96px">
        <el-form-item label="姓名" required>
          <el-input v-model="form.name" placeholder="允许同名，系统按 ID 区分" />
        </el-form-item>
        <el-form-item label="手机号" required>
          <el-input v-model="form.phone" maxlength="11" placeholder="11 位手机号" />
        </el-form-item>
        <el-form-item label="上课地址" required>
          <el-input v-model="form.address" placeholder="越具体越好，排课要靠它算通勤" />
        </el-form-item>
        <el-form-item label="购买课时">
          <el-input-number v-model="form.purchased_minutes" :min="0" :step="60" />
          <span class="unit">分钟</span>
        </el-form-item>
        <el-form-item label="偏好时长">
          <el-radio-group v-model="form.preferred_duration">
            <el-radio-button :value="60">60</el-radio-button>
            <el-radio-button :value="90">90</el-radio-button>
            <el-radio-button :value="120">120</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.note" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialog = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="createStudent">建档</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
}

.list {
  padding: 0;
}

.item {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 14px 18px;
  background: transparent;
  border: 0;
  border-top: 1px solid var(--line);
  text-align: left;
  cursor: pointer;
  transition: background-color 0.14s var(--ease);
}

.item:first-child {
  border-top: 0;
}

.item:hover,
.item:active {
  background: var(--surface-2);
}

.initial {
  width: 38px;
  height: 38px;
  border-radius: 50%;
  background: var(--surface-2);
  border: 1px solid var(--line);
  display: grid;
  place-items: center;
  font-weight: 600;
  font-size: 15px;
  color: var(--ink);
  flex-shrink: 0;
}

.main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.name {
  font-size: 15px;
  font-weight: 550;
  letter-spacing: -0.01em;
}

.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--line-strong);
  flex-shrink: 0;
}

.status-dot.active {
  background: var(--ok);
}

.status-dot.paused {
  background: var(--warn);
}

.status-dot.graduated {
  background: var(--line-strong);
}

.status-dot.deleted {
  background: var(--danger);
}

.chevron {
  color: var(--muted);
  transform: rotate(180deg);
  flex-shrink: 0;
}

.empty {
  padding: 40px 18px;
  text-align: center;
  display: flex;
  flex-direction: column;
  gap: 12px;
  align-items: center;
}

.foot {
  margin-top: 12px;
  text-align: center;
}

.unit {
  margin-left: 8px;
  color: var(--muted);
  font-size: 12px;
}

@media (max-width: 420px) {
  .head h1 {
    font-size: 22px;
  }
}
</style>
