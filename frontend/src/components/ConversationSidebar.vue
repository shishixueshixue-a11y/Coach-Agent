<script setup>
import { computed } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorText } from '../api/client'
import { todayISO } from '../utils/time'
import AppIcon from './AppIcon.vue'

const props = defineProps({
  conversations: { type: Array, default: () => [] },
  activeId: { type: [Number, String], default: null }
})
const emit = defineEmits(['select', 'new', 'deleted'])

const groups = computed(() => {
  const today = todayISO()
  const yesterday = new Date(new Date(`${today}T00:00:00+08:00`).getTime() - 86400000)
    .toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' })

  const bucket = { 今天: [], 昨天: [], 更早: [] }
  for (const item of props.conversations) {
    const day = new Date(item.last_message_at).toLocaleDateString('sv-SE', {
      timeZone: 'Asia/Shanghai'
    })
    if (day === today) bucket.今天.push(item)
    else if (day === yesterday) bucket.昨天.push(item)
    else bucket.更早.push(item)
  }
  return Object.entries(bucket).filter(([, list]) => list.length > 0)
})

function timeLabel(iso) {
  const date = new Date(iso)
  const day = date.toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' })
  if (day === todayISO()) {
    return date.toLocaleTimeString('zh-CN', {
      timeZone: 'Asia/Shanghai',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false
    })
  }
  return date.toLocaleDateString('zh-CN', {
    timeZone: 'Asia/Shanghai',
    month: '2-digit',
    day: '2-digit'
  })
}

async function remove(item, event) {
  event.stopPropagation()
  try {
    await ElMessageBox.confirm(`删除对话「${item.title}」？消息会一并删除。`, '删除对话', {
      confirmButtonText: '删除',
      cancelButtonText: '取消',
      type: 'warning'
    })
  } catch {
    return
  }
  try {
    await api.delete(`/conversations/${item.id}`)
    ElMessage.success('已删除')
    emit('deleted', item.id)
  } catch (err) {
    ElMessage.error(errorText(err))
  }
}
</script>

<template>
  <div class="sidebar">
    <div class="side-head">
      <span class="side-title">对话</span>
      <button class="new-btn" type="button" @click="emit('new')">
        <span class="plus">＋</span>
        新对话
      </button>
    </div>

    <div class="side-list">
      <template v-for="[label, items] in groups" :key="label">
        <p class="group-label">{{ label }}</p>
        <div
          v-for="item in items"
          :key="item.id"
          class="conv"
          :class="{ active: String(item.id) === String(activeId) }"
          role="button"
          tabindex="0"
          @click="emit('select', item.id)"
          @keydown.enter="emit('select', item.id)"
        >
          <AppIcon name="chat" :size="15" class="conv-icon" />
          <span class="conv-main">
            <span class="conv-title">{{ item.title }}</span>
            <span class="conv-meta">{{ item.message_count }} 条 · {{ timeLabel(item.last_message_at) }}</span>
          </span>
          <button class="del" type="button" title="删除对话" @click="remove(item, $event)">×</button>
        </div>
      </template>

      <p v-if="conversations.length === 0" class="empty">还没有历史对话</p>
    </div>
  </div>
</template>

<style scoped>
.sidebar {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}

.side-head {
  padding: 14px 12px 10px;
  border-bottom: 1px solid var(--line);
}

.side-title {
  display: block;
  font-size: 12px;
  color: var(--muted);
  padding: 0 4px 8px;
}

.new-btn {
  width: 100%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 38px;
  border-radius: 10px;
  border: 1px solid var(--ink);
  background: var(--ink);
  color: #fff;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: transform 0.12s var(--ease), opacity 0.15s;
}

.new-btn:active {
  transform: scale(0.985);
}

.plus {
  font-size: 15px;
  line-height: 1;
}

.side-list {
  flex: 1;
  overflow-y: auto;
  padding: 8px 8px 16px;
}

.group-label {
  font-size: 11px;
  color: var(--muted);
  padding: 10px 8px 6px;
}

.conv {
  width: 100%;
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 9px 8px;
  border: 0;
  border-radius: 10px;
  background: transparent;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.14s var(--ease);
}

.conv:hover {
  background: rgba(20, 20, 20, 0.045);
}

.conv.active {
  background: rgba(20, 20, 20, 0.08);
}

.conv-icon {
  color: var(--muted);
  margin-top: 2px;
  flex-shrink: 0;
}

.conv-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.conv-title {
  font-size: 13px;
  color: var(--ink);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.conv-meta {
  font-size: 11px;
  color: var(--muted);
}

.del {
  border: 0;
  background: transparent;
  color: var(--muted);
  font-size: 16px;
  line-height: 1;
  padding: 2px 4px;
  border-radius: 6px;
  opacity: 0;
  cursor: pointer;
  transition: opacity 0.15s, color 0.15s, background-color 0.15s;
}

.conv:hover .del {
  opacity: 1;
}

.del:hover {
  color: var(--danger);
  background: rgba(178, 59, 50, 0.08);
}

.empty {
  padding: 24px 8px;
  text-align: center;
  font-size: 12px;
  color: var(--muted);
}
</style>
