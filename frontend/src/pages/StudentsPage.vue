<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorText } from '../api/client'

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

async function changeStatus(row, status) {
  const label = statusMap[status].label
  try {
    await ElMessageBox.confirm(`确认把「${row.name}」改为${label}吗？`, '状态变更', {
      type: 'warning'
    })
  } catch {
    return
  }
  try {
    await api.patch(`/students/${row.id}/status`, { status })
    ElMessage.success(`已改为${label}`)
    await load()
  } catch (err) {
    ElMessage.error(errorText(err))
  }
}

onMounted(load)
</script>

<template>
  <el-card shadow="never">
    <template #header>
      <div class="card-header">
        <span>学员档案</span>
        <div class="actions">
          <el-tag type="info" size="small">共 {{ students.length }} 人</el-tag>
          <el-button type="primary" size="small" @click="openCreate">新增学员</el-button>
        </div>
      </div>
    </template>

    <el-table v-loading="loading" :data="students" stripe style="width: 100%">
      <el-table-column prop="id" label="ID" width="64" />
      <el-table-column prop="name" label="姓名" width="100" />
      <el-table-column prop="phone" label="手机号" width="130" />
      <el-table-column prop="address" label="上课地址" min-width="200" show-overflow-tooltip />
      <el-table-column label="状态" width="96">
        <template #default="{ row }">
          <el-tag :type="statusMap[row.status]?.type" size="small">
            {{ statusMap[row.status]?.label || row.status }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="课时（购买/驾驶/工作）" width="176">
        <template #default="{ row }">
          {{ row.purchased_minutes }} / {{ row.driving_minutes }} / {{ row.work_minutes }}
        </template>
      </el-table-column>
      <el-table-column label="偏好时长" width="96">
        <template #default="{ row }">{{ row.preferred_duration || '-' }} 分钟</template>
      </el-table-column>
      <el-table-column label="操作" width="190" fixed="right">
        <template #default="{ row }">
          <el-button
            v-if="row.status === 'active'"
            size="small"
            text
            type="warning"
            @click="changeStatus(row, 'paused')"
          >
            暂停
          </el-button>
          <el-button
            v-if="row.status === 'active'"
            size="small"
            text
            @click="changeStatus(row, 'graduated')"
          >
            毕业
          </el-button>
          <el-button
            v-if="row.status === 'paused'"
            size="small"
            text
            type="success"
            @click="changeStatus(row, 'active')"
          >
            恢复
          </el-button>
        </template>
      </el-table-column>
    </el-table>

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
  </el-card>
</template>

<style scoped>
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.actions {
  display: flex;
  gap: 10px;
  align-items: center;
}

.unit {
  margin-left: 8px;
  color: #909399;
  font-size: 12px;
}
</style>
