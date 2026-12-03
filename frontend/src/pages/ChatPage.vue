<script setup>
import { nextTick, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, errorText } from '../api/client'

const messages = ref([
  {
    role: 'assistant',
    content:
      '你好，我是陪练教练助手。你可以直接说：\n· 帮我添加学员张三，望京SOHO，手机号 138...\n· 为李明建一节课，明天上午 9 点到 10 点\n· 帮我给这批学员排下周的课\n\n所有会改数据的操作，我都会先让你确认。'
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
  const tools = (data.tool_calls || []).map((c) => c.name)
  messages.value.push({
    role: 'assistant',
    content: data.reply || '（没有返回内容）',
    tools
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
  <div class="chat-wrap">
    <el-card shadow="never" class="chat-card" body-style="padding: 0">
      <template #header>
        <div class="card-header">
          <span>教练对话</span>
          <div class="header-right">
            <el-tag size="small" type="info">{{ threadId ? '会话进行中' : '新会话' }}</el-tag>
            <el-button size="small" text @click="newSession">新会话</el-button>
          </div>
        </div>
      </template>

      <div ref="listRef" class="message-list">
        <div
          v-for="(m, i) in messages"
          :key="i"
          class="message"
          :class="m.role === 'user' ? 'is-user' : 'is-assistant'"
        >
          <div class="bubble" :class="{ 'is-error': m.error }">
            <div class="content">{{ m.content }}</div>

            <div v-if="m.tools && m.tools.length" class="tools">
              <el-tag v-for="t in m.tools" :key="t" size="small" type="success" effect="plain">
                调用 {{ t }}
              </el-tag>
            </div>

            <div v-if="m.confirm" class="confirm">
              <div v-if="pending && pending.summary && pending.summary.length" class="confirm-items">
                <div v-for="(s, k) in pending.summary" :key="k" class="confirm-item">
                  <el-tag size="small" type="warning">{{ s.tool }}</el-tag>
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
      </div>

      <div class="composer">
        <div class="quick">
          <el-tag
            v-for="p in quickPrompts"
            :key="p"
            class="quick-tag"
            size="small"
            effect="plain"
            @click="send(p)"
          >
            {{ p }}
          </el-tag>
        </div>
        <div class="input-row">
          <el-input
            v-model="input"
            type="textarea"
            :autosize="{ minRows: 1, maxRows: 4 }"
            resize="none"
            placeholder="例如：帮我给王芳建一节课，下周三上午 9 点到 10 点"
            @keydown.enter.exact.prevent="send()"
          />
          <el-button type="primary" :loading="sending" @click="send()">发送</el-button>
        </div>
        <div class="tip">Enter 发送 · 写操作会先弹出确认卡片</div>
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.chat-wrap {
  max-width: 880px;
  margin: 0 auto;
}

.chat-card {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 116px);
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.message-list {
  flex: 1;
  overflow-y: auto;
  padding: 16px 18px;
  background: #fbfcfe;
}

.message {
  display: flex;
  margin-bottom: 14px;
}

.message.is-user {
  justify-content: flex-end;
}

.bubble {
  max-width: 78%;
  padding: 10px 14px;
  border-radius: 12px;
  background: #fff;
  border: 1px solid #e5e7eb;
  line-height: 1.65;
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 14px;
}

.is-user .bubble {
  background: #2563eb;
  border-color: #2563eb;
  color: #fff;
}

.bubble.is-error {
  background: #fef2f2;
  border-color: #fecaca;
  color: #b91c1c;
}

.tools {
  margin-top: 8px;
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.confirm {
  margin-top: 10px;
  border-top: 1px dashed #e5e7eb;
  padding-top: 10px;
}

.confirm-item {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 6px;
  flex-wrap: wrap;
}

.confirm-item code {
  font-size: 12px;
  background: #f3f4f6;
  padding: 2px 6px;
  border-radius: 4px;
  color: #374151;
}

.confirm-actions {
  margin-top: 10px;
  display: flex;
  gap: 8px;
}

.composer {
  border-top: 1px solid #e5e7eb;
  padding: 12px 16px 10px;
  background: #fff;
}

.quick {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}

.quick-tag {
  cursor: pointer;
}

.input-row {
  display: flex;
  gap: 10px;
  align-items: flex-end;
}

.tip {
  margin-top: 6px;
  font-size: 12px;
  color: #9ca3af;
}
</style>
