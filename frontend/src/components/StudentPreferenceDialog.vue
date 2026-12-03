<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api, errorText } from '../api/client'

/**
 * 学员偏好编辑：时长 + 星期。
 * 两处复用（学员详情、日历当天详情），所以抽成独立组件，保存后只 emit 事件，
 * 由调用方决定怎么刷新，避免"组件里偷偷改 store"。
 */
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  student: { type: Object, default: null }
})
const emit = defineEmits(['update:modelValue', 'saved'])

const DURATIONS = [
  { value: null, label: '不限' },
  { value: 60, label: '60 分钟' },
  { value: 90, label: '90 分钟' },
  { value: 120, label: '120 分钟' }
]

const WEEKDAYS = [
  { value: 1, label: '周一' },
  { value: 2, label: '周二' },
  { value: 3, label: '周三' },
  { value: 4, label: '周四' },
  { value: 5, label: '周五' },
  { value: 6, label: '周六' },
  { value: 7, label: '周日' }
]

const duration = ref(null)
const weekdays = ref([])
const saving = ref(false)

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v)
})

watch(
  () => [props.modelValue, props.student],
  () => {
    if (!props.modelValue) return
    duration.value = props.student?.preferred_duration ?? null
    weekdays.value = [...(props.student?.preferred_weekdays || [])]
  },
  { immediate: true }
)

function toggleWeekday(day) {
  if (weekdays.value.includes(day)) {
    weekdays.value = weekdays.value.filter((d) => d !== day)
  } else {
    weekdays.value = [...weekdays.value, day].sort((a, b) => a - b)
  }
}

async function save() {
  if (!props.student) return
  saving.value = true
  try {
    const { data } = await api.patch(`/students/${props.student.id}`, {
      preferred_duration: duration.value,
      preferred_weekdays: weekdays.value.length ? weekdays.value : null
    })
    emit('saved', data)
    ElMessage.success('偏好已保存')
    visible.value = false
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <el-dialog v-model="visible" title="学员偏好" width="380px" align-center>
    <div class="pref">
      <p class="meta">{{ student?.name }} · 偏好只影响排课建议，不锁定日历</p>

      <div class="field">
        <label>每次课时长</label>
        <div class="chips">
          <button
            v-for="d in DURATIONS"
            :key="String(d.value)"
            type="button"
            class="chip"
            :class="{ on: duration === d.value }"
            @click="duration = d.value"
          >
            {{ d.label }}
          </button>
        </div>
      </div>

      <div class="field">
        <label>可上课的星期（可多选，不选表示不限）</label>
        <div class="chips">
          <button
            v-for="w in WEEKDAYS"
            :key="w.value"
            type="button"
            class="chip"
            :class="{ on: weekdays.includes(w.value) }"
            @click="toggleWeekday(w.value)"
          >
            {{ w.label }}
          </button>
        </div>
      </div>

      <p class="meta">
        当前选择：{{ duration ? `${duration} 分钟` : '时长不限' }} ·
        {{ weekdays.length ? weekdays.map((d) => WEEKDAYS.find((w) => w.value === d)?.label).join('、') : '星期不限' }}
      </p>
    </div>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="save">保存</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.pref .field {
  margin-bottom: 16px;
}

.pref label {
  display: block;
  margin-bottom: 8px;
  font-size: 13px;
  color: var(--ink-2);
}

.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.chip {
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--ink-2);
  border-radius: 999px;
  padding: 6px 12px;
  font-size: 12px;
  font-family: inherit;
  cursor: pointer;
  transition: color 0.15s, border-color 0.15s, background-color 0.15s;
}

.chip:hover {
  border-color: var(--line-strong);
  color: var(--ink);
}

.chip.on {
  background: var(--ink);
  border-color: var(--ink);
  color: #fff;
}
</style>
