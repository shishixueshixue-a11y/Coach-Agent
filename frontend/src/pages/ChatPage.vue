<script setup>
import { nextTick, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, errorText } from '../api/client'
import { fmtDateTime, fmtTime } from '../utils/time'
import AppIcon from '../components/AppIcon.vue'

const messages = ref([
  {
    role: 'assistant',
    content:
      '你好，我是陪练助手。\n可以直接说：帮我添加学员张三，望京SOHO，手机号 138…；或者：为李明建一节课，明天上午 9 点到 10 点。\n\n会改数据的操作，我都会先请你确认。'
  }
])
const input = ref('')
const sending = ref(false)
const conversationId = ref(null)
const threadId = ref(null)
const pending = ref(null)
const listRef = ref(null)

const conversations = ref([])
const historyOpen = ref(false)
const loadingHistory = ref(false)

const quickPrompts = ['我明天有几节课？', '帮我查一下学员', '给王芳建一节课，下周三上午 9 点到 10 点']

async function scrollToBottom() {
  await nextTick()
  if (listRef.value) listRef.value.scrollTop = listRef.value.scrollHeight
}

async function loadConversations() {
  try {
    const { data } = await api.get('/conversations', { params: { limit: 50 } })
    conversations.value = data
  } catch (err) {
    ElMessage.error(errorText(err))
  }
}

async function openConversation(id) {
  loadingHistory.value = true
  try {
    const { data } = await api.get(`/conversations/${id}`)
    conversationId.value = data.id
    threadId.value = data.thread_id
    pending.value = null
    messages.value = data.messages.map((m) => ({
      role: m.role,
      content: m.content,
      createdAt: m.created_at,
      tools: (m.tool_calls || []).map((c) => c.name)
    }))
    if (messages.value.length === 0) {
      messages.value = [{ role: 'assistant', content: '这个对话还没有内容。' }]
    }
    historyOpen.value = false
    scrollToBottom()
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    loadingHistory.value = false
  }
}

async function openHistory() {
  historyOpen.value = true
  await loadConversations()
}

function appendAssistant(data) {
  if (data.status === 'confirm_required') {
    pending.value = data.interrupt || {}
    messages.value.push({
      role: 'assistant',
      content: '这一步会修改数据，请确认：',
      confirm: true,
      createdAt: new Date().toISOString()
    })
    return
  }
  messages.value.push({
    role: 'assistant',
    content: data.reply || '（没有返回内容）',
    tools: (data.tool_calls || []).map((c) => c.name),
    createdAt: new Date().toISOString()
  })
}

async function send(text) {
  const content = (text ?? input.value).trim()
  if (!content || sending.value) return

  messages.value.push({ role: 'user', content, createdAt: new Date().toISOString() })
  input.value = ''
  pending.value = null
  sending.value = true
  scrollToBottom()

  try {
    const { data } = await api.post('/chat', {
      message: content,
      conversation_id: conversationId.value
    })
    conversationId.value = data.conversation_id
    threadId.value = data.thread_id
    appendAssistant(data)
    loadConversations()
  } catch (err) {
    ElMessage.error(errorText(err))
    messages.value.push({
      role: 'assistant',
      content: `出错了：${errorText(err)}`,
      error: true,
      createdAt: new Date().toISOString()
    })
  } finally {
    sending.value = false
    scrollToBottom()
  }
}

async function decide(decision) {
  if (!conversationId.value) return
  sending.value = true
  try {
    const { data } = await api.post('/chat/resume', {
      conversation_id: conversationId.value,
      decision
    })
    pending.value = null
    appendAssistant(data)
    loadConversations()
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    sending.value = false
    scrollToBottom()
  }
}

function newSession() {
  conversationId.value = null
  threadId.value = null
  pending.value = null
  messages.value = [{ role: 'assistant', content: '新对话已开始，请说你的需求。' }]
}

onMounted(async () => {
  await loadConversations()
  if (conversations.value.length > 0) {
    await openConversation(conversations.value[0].id)
  }
})
</script>

<template>
  <div class="page chat-page">
    <section class="card chat">
      <header class="card-head chat-head">
        <div class="row">
          <span class="card-title">对话</span>
          <span class="dot" :class="{ live: conversationId }" />
        </div>
        <div class="head-actions">
          <button class="ghost-btn" type="button" @click="openHistory">
            <AppIcon name="calendar" :size="16" />
            <span>历史</span>
          </button>
          <button class="ghost-btn" type="button" @click="newSession">新对话</button>
        </div>
      </header>

      <div ref="listRef" class="stream">
        <div
          v-for="(m, i) in messages"
          :key="i"
          class="msg"
          :class="m.role === 'user' ? 'is-user' : 'is-assistant'"
        >
          <div class="bubble-wrap">
            <div class="bubble" :class="{ 'is-error': m.error }">
              <div class="content">{{ m.content }}</div>

              <div v-if="m.tools && m.tools.length" class="tools">
                <span v-for="t in m.tools" :key="t" class="tool-chip">{{ t }}</span>
              </div>

              <div v-if="m.confirm" class="confirm">
                <div v-if="pending && pending.summary && pending.summary.length" class="confirm-list">
                  <div v-for="(s, k) in pending.summary" :key="k" class="confirm-item">
                    <span class="tool-chip">{{ s.tool }}</span>
                    <code>{{ JSON.stringify(s.arguments) }}</code>
                  </div>
                </div>
                <div class="confirm-actions">
                  <el-button type="primary" size="small" :loading="sending" @click="decide('yes')">
                    确认执行
                  </el-button>
                  <el-button size="small" :disabled="sending" @click="decide('no')">取消</el-button>
                </div>
              </div>
            </div>
            <span v-if="m.createdAt" class="msg-time meta">{{ fmtTime(m.createdAt) }}</span>
          </div>
        </div>

        <div v-if="sending" class="msg is-assistant">
          <div class="bubble typing"><span /><span /><span /></div>
        </div>
      </div>

      <footer class="composer">
        <div class="quick">
          <button
            v-for="p in quickPrompts"
            :key="p"
            type="button"
            class="quick-chip"
            @click="send(p)"
          >
            {{ p }}
          </button>
        </div>
        <div class="input-row">
          <el-input
            v-model="input"
            type="textarea"
            :autosize="{ minRows: 1, maxRows: 4 }"
            resize="none"
            placeholder="说一句话，或描述要排的课…"
            @keydown.enter.exact.prevent="send()"
          />
          <button class="send-btn" type="button" :disabled="sending || !input.trim()" @click="send()">
            <AppIcon name="chat" :size="20" />
          </button>
        </div>
        <p class="hint meta">Enter 发送 · 写操作会先弹出确认</p>
      </footer>
    </section>

    <el-drawer v-model="historyOpen" direction="btt" size="58%" title="历史对话">
      <div v-loading="loadingHistory" class="history">
        <button
          v-for="item in conversations"
          :key="item.id"
          type="button"
          class="history-item"
          :class="{ active: item.id === conversationId }"
          @click="openConversation(item.id)"
        >
          <span class="history-title">{{ item.title }}</span>
          <span class="meta">{{ fmtDateTime(item.last_message_at) }}</span>
          <span class="meta count">{{ item.message_count }} 条</span>
        </button>

        <el-empty v-if="!loadingHistory && conversations.length === 0" description="还没有历史对话" />
      </div>
    </el-drawer>
  </div>
</template>

<style scoped>
.chat-page {
  max-width: 760px;
}

.chat {
  display: flex;
  flex-direction: column;
  height: calc(100vh - var(--header-h) - 56px);
  min-height: 420px;
}

.chat-head {
  flex-shrink: 0;
}

.head-actions {
  display: flex;
  gap: 6px;
}

.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--line-strong);
  transition: background-color 0.2s;
}

.dot.live {
  background: var(--ok);
}

.ghost-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--muted);
  border-radius: 999px;
  padding: 6px 12px;
  font-size: 12px;
  cursor: pointer;
  transition: color 0.15s, border-color 0.15s;
}

.ghost-btn:hover {
  color: var(--ink);
  border-color: var(--line-strong);
}

.stream {
  flex: 1;
  overflow-y: auto;
  padding: 18px;
  background: var(--surface-2);
  scroll-behavior: smooth;
}

.msg {
  display: flex;
  margin-bottom: 14px;
  animation: rise 0.2s var(--ease) both;
}

.msg.is-user {
  justify-content: flex-end;
}

.bubble-wrap {
  max-width: 82%;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.is-user .bubble-wrap {
  align-items: flex-end;
}

.bubble {
  padding: 10px 14px;
  border-radius: 14px;
  background: var(--surface);
  border: 1px solid var(--line);
  font-size: 14px;
  line-height: 1.65;
  white-space: pre-wrap;
  word-break: break-word;
}

.is-user .bubble {
  background: var(--ink);
  border-color: var(--ink);
  color: #fff;
}

.bubble.is-error {
  background: #fdf3f2;
  border-color: #f0d3d0;
  color: var(--danger);
}

.msg-time {
  font-size: 11px;
  padding: 0 4px;
}

.tools {
  margin-top: 8px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.tool-chip {
  font-size: 11px;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  color: var(--ink-2);
  background: var(--surface-2);
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 2px 6px;
}

.confirm {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--line);
}

.confirm-item {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 6px;
}

.confirm-item code {
  font-size: 11px;
  color: var(--muted);
  word-break: break-all;
}

.confirm-actions {
  display: flex;
  gap: 8px;
  margin-top: 10px;
}

.typing {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  padding: 14px;
}

.typing span {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--muted);
  animation: bounce 1s infinite ease-in-out;
}

.typing span:nth-child(2) {
  animation-delay: 0.15s;
}

.typing span:nth-child(3) {
  animation-delay: 0.3s;
}

@keyframes bounce {
  0%, 80%, 100% { opacity: 0.35; transform: translateY(0); }
  40% { opacity: 1; transform: translateY(-2px); }
}

.composer {
  flex-shrink: 0;
  border-top: 1px solid var(--line);
  background: var(--surface);
  padding: 12px 14px calc(12px + var(--safe-bottom));
}

.quick {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.quick-chip {
  border: 1px solid var(--line);
  background: transparent;
  color: var(--muted);
  border-radius: 999px;
  padding: 5px 10px;
  font-size: 12px;
  cursor: pointer;
  transition: color 0.15s, background-color 0.15s, border-color 0.15s;
}

.quick-chip:hover {
  color: var(--ink);
  background: var(--surface-2);
  border-color: var(--line-strong);
}

.input-row {
  display: flex;
  gap: 10px;
  align-items: flex-end;
}

.send-btn {
  width: 44px;
  height: 44px;
  flex-shrink: 0;
  border-radius: 12px;
  border: 1px solid var(--ink);
  background: var(--ink);
  color: #fff;
  display: grid;
  place-items: center;
  cursor: pointer;
  transition: transform 0.12s var(--ease), opacity 0.15s;
}

.send-btn:active {
  transform: scale(0.96);
}

.send-btn:disabled {
  opacity: 0.35;
  cursor: default;
}

.hint {
  margin-top: 8px;
  text-align: center;
}

.history {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.history-item {
  display: grid;
  grid-template-columns: 1fr auto;
  grid-template-areas:
    'title time'
    'count count';
  gap: 2px 10px;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid transparent;
  background: transparent;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.15s, border-color 0.15s;
}

.history-item:hover {
  background: var(--surface-2);
}

.history-item.active {
  border-color: var(--line);
  background: var(--surface-2);
}

.history-title {
  grid-area: title;
  font-size: 14px;
  font-weight: 550;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.history-item .meta:first-of-type {
  grid-area: time;
  font-size: 11px;
  text-align: right;
}

.count {
  grid-area: count;
  font-size: 11px;
}
</style>
