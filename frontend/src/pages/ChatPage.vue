<script setup>
import { nextTick, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, errorText } from '../api/client'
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
const threadId = ref(null)
const pending = ref(null)
const listRef = ref(null)

const quickPrompts = ['我明天有几节课？', '帮我查一下学员', '给王芳建一节课，下周三上午 9 点到 10 点']

async function scrollToBottom() {
  await nextTick()
  if (listRef.value) listRef.value.scrollTop = listRef.value.scrollHeight
}

function appendAssistant(data) {
  if (data.status === 'confirm_required') {
    pending.value = data.interrupt || {}
    messages.value.push({ role: 'assistant', content: '这一步会修改数据，请确认：', confirm: true })
    return
  }
  messages.value.push({
    role: 'assistant',
    content: data.reply || '（没有返回内容）',
    tools: (data.tool_calls || []).map((c) => c.name)
  })
}

async function send(text) {
  const content = (text ?? input.value).trim()
  if (!content || sending.value) return

  messages.value.push({ role: 'user', content })
  input.value = ''
  pending.value = null
  sending.value = true
  scrollToBottom()

  try {
    const { data } = await api.post('/chat', { message: content, thread_id: threadId.value })
    threadId.value = data.thread_id
    appendAssistant(data)
  } catch (err) {
    ElMessage.error(errorText(err))
    messages.value.push({ role: 'assistant', content: `出错了：${errorText(err)}`, error: true })
  } finally {
    sending.value = false
    scrollToBottom()
  }
}

async function decide(decision) {
  if (!threadId.value) return
  sending.value = true
  try {
    const { data } = await api.post('/chat/resume', { thread_id: threadId.value, decision })
    pending.value = null
    appendAssistant(data)
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    sending.value = false
    scrollToBottom()
  }
}

function newSession() {
  threadId.value = null
  pending.value = null
  messages.value = [{ role: 'assistant', content: '新会话已开始，请说你的需求。' }]
}
</script>

<template>
  <div class="page chat-page">
    <section class="card chat">
      <header class="card-head chat-head">
        <div class="row">
          <span class="card-title">对话</span>
          <span class="dot" :class="{ live: threadId }" />
        </div>
        <button class="ghost-btn" type="button" @click="newSession">新会话</button>
      </header>

      <div ref="listRef" class="stream">
        <div
          v-for="(m, i) in messages"
          :key="i"
          class="msg"
          :class="m.role === 'user' ? 'is-user' : 'is-assistant'"
        >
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
        </div>

        <div v-if="sending" class="msg is-assistant">
          <div class="bubble typing">
            <span /><span /><span />
          </div>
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
          <button
            class="send-btn"
            type="button"
            :disabled="sending || !input.trim()"
            @click="send()"
          >
            <AppIcon name="chat" :size="20" />
          </button>
        </div>
        <p class="hint meta">Enter 发送 · 写操作会先弹出确认</p>
      </footer>
    </section>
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
  margin-bottom: 12px;
  animation: rise 0.2s var(--ease) both;
}

.msg.is-user {
  justify-content: flex-end;
}

.bubble {
  max-width: 82%;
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
</style>
