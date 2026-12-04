<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, errorText } from '../api/client'
import { fmtTime } from '../utils/time'
import AppIcon from '../components/AppIcon.vue'
import ConversationSidebar from '../components/ConversationSidebar.vue'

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
const drawerOpen = ref(false)

// ---------------- 图片识别（地址截图 / 纸质资料） ----------------
const fileInput = ref(null)
const imageBusy = ref(false)
const plusOpen = ref(false)
const uploadMode = ref('address')
const ocrVisible = ref(false)
const ocrSaving = ref(false)
const ocrTarget = ref(null)
const chatStudents = ref([])
const ocrForm = ref({ name: '', phone: '', address: '', lng: null, lat: null })
const ocrMode = ref('address') // address=地址截图 / paper=纸质资料 / file=PDF

// 语音：点麦克风开始/结束录音，识别完把文字填进输入框
const recording = ref(false)
const transcribing = ref(false)
const recordStarting = ref(false)
const recSeconds = ref(0)
let recorder = null
let recordStream = null
let recordChunks = []
let recordTimer = null
let recTicker = null

// TTS：server = 走后端合成，client = 浏览器 speechSynthesis
const ttsMode = ref('client')
const activeMsg = ref(null) // 正在朗读的那条消息（用于显示暂停按钮）
const paused = ref(false)
let audioEl = null
let audioUrl = ''
let ttsSeq = 0

// 会话请求序号：切会话/新建对话时自增，晚到的响应直接丢弃，
// 否则 LLM 的慢回复会写进另一个会话，下一条消息也会发错地方。
let chatSeq = 0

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
  drawerOpen.value = false
  stopSpeak()
  const seq = ++chatSeq
  sending.value = false
  try {
    const { data } = await api.get(`/conversations/${id}`)
    if (seq !== chatSeq) return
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
    scrollToBottom()
  } catch (err) {
    if (seq !== chatSeq) return
    ElMessage.error(errorText(err))
  }
}

function afterDelete(id) {
  loadConversations()
  if (String(id) === String(conversationId.value)) {
    newSession()
  }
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

  const seq = ++chatSeq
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
    if (seq !== chatSeq) return
    conversationId.value = data.conversation_id
    threadId.value = data.thread_id
    appendAssistant(data)
    loadConversations()
  } catch (err) {
    if (seq !== chatSeq) return
    ElMessage.error(errorText(err))
    messages.value.push({
      role: 'assistant',
      content: `出错了：${errorText(err)}`,
      error: true,
      createdAt: new Date().toISOString()
    })
  } finally {
    if (seq === chatSeq) sending.value = false
    scrollToBottom()
  }
}

function onEnter(event) {
  // 中文输入法选词时的回车不能当发送，也不能 preventDefault
  if (event.isComposing || event.keyCode === 229) return
  event.preventDefault()
  send()
}

async function decide(decision) {
  if (!conversationId.value) return
  const seq = ++chatSeq
  sending.value = true
  try {
    const { data } = await api.post('/chat/resume', {
      conversation_id: conversationId.value,
      decision
    })
    if (seq !== chatSeq) return
    pending.value = null
    appendAssistant(data)
    loadConversations()
  } catch (err) {
    if (seq !== chatSeq) return
    ElMessage.error(errorText(err))
  } finally {
    if (seq === chatSeq) sending.value = false
    scrollToBottom()
  }
}

function newSession() {
  drawerOpen.value = false
  stopSpeak()
  chatSeq += 1
  sending.value = false
  conversationId.value = null
  threadId.value = null
  pending.value = null
  messages.value = [{ role: 'assistant', content: '新对话已开始，请说你的需求。' }]
}

async function transcribeBlob(blob, filename) {
  transcribing.value = true
  try {
    const form = new FormData()
    form.append('file', blob, filename)
    const { data } = await api.post('/asr/transcribe', form)
    input.value = data.text
    ElMessage.success('已转成文字，确认或修改后发送')
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    transcribing.value = false
  }
}

async function toggleRecord() {
  if (transcribing.value || recordStarting.value) return
  if (recording.value) {
    recorder?.stop()
    return
  }
  if (!navigator.mediaDevices?.getUserMedia) {
    ElMessage.warning('当前页面不是 HTTPS，浏览器禁用了麦克风；请用 localhost 或 HTTPS 访问')
    return
  }
  recordStarting.value = true
  try {
    recordStream = await navigator.mediaDevices.getUserMedia({ audio: true })
  } catch (err) {
    ElMessage.warning(`无法打开麦克风：${err?.name || '未知错误'}，请检查浏览器权限`)
    return
  } finally {
    recordStarting.value = false
  }

  recordChunks = []
  // 浏览器默认 webm/opus，后端会转成 mp3 再送去识别
  recorder = new MediaRecorder(recordStream)
  recorder.ondataavailable = (e) => {
    if (e.data && e.data.size) recordChunks.push(e.data)
  }
  recorder.onstop = async () => {
    recording.value = false
    clearTimeout(recordTimer)
    clearInterval(recTicker)
    recTicker = null
    recordStream?.getTracks().forEach((t) => t.stop())
    recordStream = null
    const type = recorder?.mimeType || 'audio/webm'
    const ext = type.includes('mp4') ? 'm4a' : 'webm'
    const blob = new Blob(recordChunks, { type })
    if (blob.size < 1200) {
      ElMessage.warning('录得太短了，说完整一句再停')
      return
    }
    await transcribeBlob(blob, `record.${ext}`)
  }
  recorder.start()
  recording.value = true
  recSeconds.value = 0
  recTicker = setInterval(() => {
    recSeconds.value += 1
  }, 1000)
  // 最长 60 秒，防止忘了停把内存录满
  recordTimer = setTimeout(() => {
    if (recording.value) {
      ElMessage.info('已录满 60 秒，自动结束')
      recorder?.stop()
    }
  }, 60000)
}

function stopSpeak() {
  ttsSeq += 1 // 让还在路上的合成请求作废，避免它回来后又播一遍
  if (audioEl) {
    audioEl.onended = null
    audioEl.pause()
    audioEl = null
  }
  if (audioUrl) {
    URL.revokeObjectURL(audioUrl)
    audioUrl = ''
  }
  window.speechSynthesis?.cancel()
  activeMsg.value = null
  paused.value = false
}

/**
 * 一个按钮三态：朗读 → 暂停 → 继续。
 * 服务端合成会缓存 Audio 对象和 blob URL，暂停/继续是本地操作，不会重新请求。
 */
async function toggleSpeak(message) {
  const content = String(message?.content || '').trim()
  if (!content) return

  // 点的是正在播的那条：暂停 / 继续
  if (activeMsg.value === message) {
    if (ttsMode.value === 'server' && audioEl) {
      if (audioEl.paused) {
        try {
          await audioEl.play()
          paused.value = false
        } catch {
          ElMessage.warning('浏览器拦截了播放，请再点一次')
        }
      } else {
        audioEl.pause()
        paused.value = true
      }
      return
    }
    if (ttsMode.value !== 'server') {
      const synth = window.speechSynthesis
      if (!synth) return
      if (synth.paused) {
        synth.resume()
        paused.value = false
      } else if (synth.speaking) {
        synth.pause()
        paused.value = true
      }
      return
    }
  }

  stopSpeak()
  const seq = ++ttsSeq
  const text = content.slice(0, 500)

  if (ttsMode.value === 'server') {
    try {
      const { data } = await api.post('/tts/speak', { text }, { responseType: 'blob' })
      const url = URL.createObjectURL(data)
      if (seq !== ttsSeq) {
        URL.revokeObjectURL(url)
        return
      }
      audioUrl = url
      audioEl = new Audio(audioUrl)
      audioEl.onended = stopSpeak
      activeMsg.value = message
      paused.value = false
      try {
        await audioEl.play()
      } catch {
        stopSpeak()
        ElMessage.warning('浏览器拦截了播放，请再点一次')
      }
    } catch (err) {
      if (seq !== ttsSeq) return
      stopSpeak()
      ElMessage.error(errorText(err))
    }
    return
  }

  if (!window.speechSynthesis) {
    ElMessage.warning('当前浏览器不支持朗读')
    return
  }
  const utter = new SpeechSynthesisUtterance(text)
  utter.lang = 'zh-CN'
  utter.onend = stopSpeak
  utter.onerror = stopSpeak
  activeMsg.value = message
  paused.value = false
  window.speechSynthesis.speak(utter)
}

function pick(mode) {
  uploadMode.value = mode
  ocrMode.value = mode === 'file' ? 'paper' : mode
  plusOpen.value = false
  fileInput.value?.click()
}

async function onUpload(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return

  // accept 只是选择器过滤，用户仍可选"所有文件"；大图/大 PDF 传完才报错太浪费。
  const limit = uploadMode.value === 'address' ? 5 * 1024 * 1024 : 10 * 1024 * 1024
  if (file.size > limit) {
    ElMessage.warning(`文件太大（上限 ${Math.round(limit / 1024 / 1024)}MB）`)
    return
  }

  imageBusy.value = true
  try {
    const form = new FormData()
    form.append('file', file)
    let data
    if (uploadMode.value === 'address') {
      ;({ data } = await api.post('/vision/extract-address', form))
      ocrMode.value = 'address'
      ocrForm.value = { name: '', phone: '', address: data.address, lng: data.lng, lat: data.lat }
    } else if (uploadMode.value === 'paper') {
      ;({ data } = await api.post('/vision/extract-student', form))
      ocrMode.value = 'paper'
      ocrForm.value = {
        name: data.name || '',
        phone: data.phone || '',
        address: data.address || '',
        lng: data.lng,
        lat: data.lat
      }
    } else {
      ;({ data } = await api.post('/vision/extract-file', form))
      ocrMode.value = 'file'
      ocrForm.value = {
        name: data.name || '',
        phone: data.phone || '',
        address: data.address || '',
        lng: data.lng,
        lat: data.lat
      }
    }
    ocrTarget.value = null
    if (chatStudents.value.length === 0) await loadChatStudents()
    ocrVisible.value = true
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    imageBusy.value = false
  }
}

async function saveOcr() {
  const form = ocrForm.value
  ocrSaving.value = true
  try {
    if (ocrTarget.value) {
      await api.patch(`/students/${ocrTarget.value}`, { address: form.address })
      const name = chatStudents.value.find((s) => s.id === ocrTarget.value)?.name || '学员'
      messages.value.push({
        role: 'assistant',
        content: `已把 ${name} 的上课地址更新为：${form.address}`,
        createdAt: new Date().toISOString()
      })
      ElMessage.success('地址已更新')
    } else {
      if (!form.name.trim() || !form.phone.trim()) {
        ElMessage.warning('新建学员需要填写姓名和手机号')
        return
      }
      await api.post('/students', {
        name: form.name.trim(),
        phone: form.phone.trim(),
        address: form.address
      })
      messages.value.push({
        role: 'assistant',
        content: `已从图片识别地址并建档：${form.name} · ${form.address}`,
        createdAt: new Date().toISOString()
      })
      ElMessage.success('已建档')
    }
    await loadChatStudents()
    ocrVisible.value = false
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    ocrSaving.value = false
  }
}

async function loadTtsMode() {
  try {
    const { data } = await api.get('/tts/status')
    ttsMode.value = data.mode
  } catch {
    // 拿不到就用浏览器朗读，功能不中断
    ttsMode.value = 'client'
  }
}

onMounted(async () => {
  await Promise.all([loadConversations(), loadTtsMode()])
  if (conversations.value.length > 0) {
    await openConversation(conversations.value[0].id)
  }
})

onBeforeUnmount(() => {
  clearTimeout(recordTimer)
  clearInterval(recTicker)
  recordStream?.getTracks().forEach((t) => t.stop())
  stopSpeak()
})
</script>

<template>
  <div class="chat-layout">
    <aside class="side">
      <ConversationSidebar
        :conversations="conversations"
        :active-id="conversationId"
        @select="openConversation"
        @deleted="afterDelete"
      />
    </aside>

    <section class="card chat">
      <header class="card-head chat-head">
        <div class="row">
          <button class="mobile-history" type="button" title="历史对话" @click="drawerOpen = true">
            <AppIcon name="calendar" :size="18" />
          </button>
          <span class="card-title">对话</span>
          <span class="dot" :class="{ live: conversationId }" />
        </div>
        <div class="head-right">
          <span class="meta status-text">{{ conversationId ? '已保存，可随时回来继续' : '新对话' }}</span>
          <button class="new-chat-btn" type="button" @click="newSession">＋ 新对话</button>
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

              <button
                v-if="m.role === 'assistant' && m.content && !m.confirm"
                class="play-btn"
                :class="{ playing: activeMsg === m }"
                type="button"
                :title="activeMsg === m && !paused ? '暂停朗读' : '朗读这条回复'"
                @click="toggleSpeak(m)"
              >
                <AppIcon :name="activeMsg === m && !paused ? 'pause' : 'volume'" :size="14" />
              </button>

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

        <div class="pill" :class="{ 'is-rec': recording, 'is-busy': transcribing }">
          <template v-if="recording">
            <span class="rec-dot" />
            <span class="rec-text">正在录音 {{ recSeconds }}s</span>
            <span class="rec-tip">说完点右侧结束</span>
            <button class="stop-btn" type="button" title="结束录音" @click="toggleRecord">
              <AppIcon name="stop" :size="15" />
            </button>
          </template>

          <template v-else>
            <el-popover
              v-model:visible="plusOpen"
              placement="top-start"
              :width="196"
              popper-class="plus-pop"
            >
              <template #reference>
                <button
                  class="mic-btn"
                  type="button"
                  :disabled="imageBusy || sending"
                  title="上传图片或文件"
                >
                  <AppIcon name="plus" :size="18" />
                </button>
              </template>
              <div class="plus-menu">
                <button type="button" @click="pick('address')">图片识别地址</button>
                <button type="button" @click="pick('paper')">纸质资料建档</button>
                <button type="button" @click="pick('file')">上传文件（PDF / 图片）</button>
              </div>
            </el-popover>

            <button
              class="mic-btn"
              type="button"
              :disabled="transcribing || sending"
              title="点一下开始说话"
              @click="toggleRecord"
            >
              <AppIcon name="mic" :size="18" />
            </button>

            <input
              ref="fileInput"
              type="file"
              accept="image/*,application/pdf"
              hidden
              @change="onUpload"
            />

            <el-input
              v-model="input"
              class="pill-input"
              type="textarea"
              :autosize="{ minRows: 1, maxRows: 3 }"
              resize="none"
              :placeholder="transcribing ? '正在识别语音…' : '说一句话，或描述要排的课…'"
              @keydown.enter.exact="onEnter"
            />

            <button
              class="send-btn"
              type="button"
              :disabled="sending || !input.trim()"
              @click="send()"
            >
              <AppIcon name="arrow" :size="18" />
            </button>
          </template>
        </div>
      </footer>
    </section>

    <el-drawer
      v-model="drawerOpen"
      direction="ltr"
      size="82%"
      :with-header="false"
      class="side-drawer"
    >
      <ConversationSidebar
        :conversations="conversations"
        :active-id="conversationId"
        @select="openConversation"
        @deleted="afterDelete"
      />
    </el-drawer>

    <el-dialog
      v-model="ocrVisible"
      :title="ocrMode === 'paper' ? '纸质资料识别' : ocrMode === 'file' ? '文件识别' : '地址截图识别'"
      width="380px"
      align-center
    >
      <div class="ocr-body">
        <p class="meta">
          {{
            ocrMode === 'address'
              ? '已从图片中识别出地址，可以直接建档，或更新到已有学员。'
              : '已从资料中抽取字段，核对后再建档（识别结果不会自动入库）。'
          }}
        </p>

        <div class="ocr-field">
          <label>地址</label>
          <el-input v-model="ocrForm.address" type="textarea" :rows="2" />
        </div>

        <div class="ocr-field">
          <label>更新到已有学员（可选）</label>
          <el-select
            v-model="ocrTarget"
            clearable
            filterable
            placeholder="不选则新建一名学员"
            style="width: 100%"
          >
            <el-option
              v-for="s in chatStudents"
              :key="s.id"
              :label="`${s.name} · ${s.address}`"
              :value="s.id"
            />
          </el-select>
        </div>

        <template v-if="!ocrTarget">
          <div class="ocr-field">
            <label>姓名</label>
            <el-input v-model="ocrForm.name" placeholder="学员姓名" />
          </div>
          <div class="ocr-field">
            <label>手机号</label>
            <el-input v-model="ocrForm.phone" maxlength="11" placeholder="11 位手机号" />
          </div>
        </template>
      </div>

      <template #footer>
        <el-button @click="ocrVisible = false">取消</el-button>
        <el-button type="primary" :loading="ocrSaving" @click="saveOcr">
          {{ ocrTarget ? '更新地址' : '建档' }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
/* “＋”菜单：弹层挂在 body 上，作用域样式要用 :global */
:global(.plus-pop.el-popover) {
  padding: 6px;
}

:global(.plus-pop .plus-menu) {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

:global(.plus-pop .plus-menu button) {
  display: block;
  width: 100%;
  padding: 9px 10px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--ink);
  font-family: inherit;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
}

:global(.plus-pop .plus-menu button:hover) {
  background: var(--surface-2);
}

.ocr-body .ocr-field {
  margin-bottom: 12px;
}

.ocr-body label {
  display: block;
  margin-bottom: 6px;
  font-size: 13px;
  color: var(--ink-2);
}
/* 侧边栏 + 主对话区：桌面双栏，窄屏单栏（侧栏收进抽屉） */
.chat-layout {
  display: grid;
  grid-template-columns: 272px minmax(0, 1fr);
  gap: 16px;
  max-width: 1120px;
  margin: 0 auto;
  height: calc(100vh - var(--header-h) - 40px);
  min-height: 520px;
}

.side {
  height: 100%;
  border: 1px solid var(--line);
  border-radius: var(--r-lg);
  background: var(--surface);
  overflow: hidden;
}

.chat {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}

.chat-head {
  flex-shrink: 0;
}

.head-right {
  display: flex;
  align-items: center;
  gap: 10px;
}

.new-chat-btn {
  height: 34px;
  padding: 0 14px;
  border-radius: 10px;
  border: 1px solid var(--ink);
  background: var(--ink);
  color: #fff;
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: transform 0.12s var(--ease), opacity 0.15s;
}

.new-chat-btn:active {
  transform: scale(0.97);
}

.mobile-history {
  display: none;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--muted);
  border-radius: 10px;
  width: 34px;
  height: 34px;
  place-items: center;
  cursor: pointer;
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

.stream {
  flex: 1;
  min-height: 0;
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
  margin-bottom: 10px;
  overflow-x: auto;
  padding-bottom: 2px;
  scrollbar-width: none;
  -webkit-overflow-scrolling: touch;
  /* 右侧渐隐：暗示还能横向滑，但不出现滚动条 */
  -webkit-mask-image: linear-gradient(to right, #000 86%, transparent);
  mask-image: linear-gradient(to right, #000 86%, transparent);
}

.quick::-webkit-scrollbar {
  display: none;
}

.quick-chip {
  flex: 0 0 auto;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--muted);
  border-radius: 999px;
  padding: 6px 12px;
  font-size: 12px;
  white-space: nowrap;
  cursor: pointer;
  transition: color 0.15s, background-color 0.15s, border-color 0.15s;
}

.quick-chip:hover {
  color: var(--ink);
  background: var(--surface-2);
  border-color: var(--line-strong);
}

/* 单行胶囊：＋ / 输入 / 发送 收进同一层，聚焦时轻微上浮 */
.pill {
  display: flex;
  align-items: flex-end;
  gap: 4px;
  min-height: 52px;
  padding: 8px;
  border: 1px solid var(--line);
  border-radius: 26px;
  background: var(--surface);
  transition: border-color 0.18s, box-shadow 0.18s, background-color 0.18s,
    transform 0.18s var(--ease);
}

.pill:focus-within {
  border-color: var(--line-strong);
  box-shadow: 0 8px 22px rgba(20, 20, 20, 0.07);
  transform: translateY(-1px);
}

.pill.is-rec {
  border-color: #e4c7c3;
  background: #fdf7f6;
}

.pill.is-busy {
  opacity: 0.7;
}

.mic-btn {
  width: 36px;
  height: 36px;
  flex: 0 0 36px;
  border: none;
  border-radius: 50%;
  background: transparent;
  color: var(--ink-2);
  display: grid;
  place-items: center;
  cursor: pointer;
  transition: background-color 0.15s, color 0.15s, transform 0.15s var(--ease);
}

.mic-btn:hover {
  background: var(--surface-2);
  color: var(--ink);
}

.mic-btn:active {
  transform: scale(0.92);
}

.mic-btn:disabled {
  opacity: 0.35;
  cursor: default;
}

.pill-input {
  flex: 1 1 auto;
  min-width: 0;
}

.pill-input :deep(.el-textarea__inner) {
  background: transparent;
  border: none;
  box-shadow: none;
  padding: 7px 2px;
  min-height: auto;
  font-family: inherit;
  font-size: 14px;
  line-height: 22px;
  color: var(--ink);
}

.pill-input :deep(.el-textarea__inner::placeholder) {
  color: var(--muted);
}

/* 助手回复右下角的朗读按钮 */
.play-btn {
  display: grid;
  place-items: center;
  margin: 6px 0 0 auto;
  width: 24px;
  height: 24px;
  padding: 0;
  border: 1px solid transparent;
  border-radius: 7px;
  background: transparent;
  color: var(--muted);
  cursor: pointer;
  transition: color 0.15s, background-color 0.15s;
}

.play-btn:hover {
  color: var(--ink);
  background: var(--surface-2);
}

/* 正在朗读：图标换成暂停，按钮保持高亮，点击可随时暂停 */
.play-btn.playing {
  color: var(--ink);
  background: var(--surface-2);
  border-color: var(--line);
}

.play-btn:disabled {
  opacity: 0.4;
  cursor: default;
}

.send-btn {
  width: 36px;
  height: 36px;
  flex: 0 0 36px;
  border: 1px solid var(--ink);
  border-radius: 50%;
  background: var(--ink);
  color: #fff;
  display: grid;
  place-items: center;
  cursor: pointer;
  transition: transform 0.12s var(--ease), opacity 0.15s;
}

.send-btn:hover:not(:disabled) {
  transform: translateY(-1px);
}

.send-btn:active:not(:disabled) {
  transform: scale(0.94);
}

.send-btn:disabled {
  opacity: 0.25;
  cursor: default;
}

/* 录音态：整个胶囊变成一条状态条 */
.rec-dot {
  width: 8px;
  height: 8px;
  margin: 14px 2px 14px 10px;
  border-radius: 50%;
  background: var(--danger);
  animation: rec-blink 1s ease-in-out infinite;
}

.rec-text {
  padding: 7px 0;
  font-size: 13px;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}

.rec-tip {
  flex: 1 1 auto;
  padding: 7px 0;
  font-size: 12px;
  color: var(--muted);
}

.stop-btn {
  width: 36px;
  height: 36px;
  flex: 0 0 36px;
  border: none;
  border-radius: 50%;
  background: var(--danger);
  color: #fff;
  display: grid;
  place-items: center;
  cursor: pointer;
  transition: transform 0.12s var(--ease);
}

.stop-btn:active {
  transform: scale(0.94);
}

@keyframes rec-blink {
  50% {
    opacity: 0.2;
  }
}

.hint {
  margin-top: 8px;
  text-align: center;
}

/* 窄屏：侧栏收进左侧抽屉，主区占满 */
@media (max-width: 520px) {
  .status-text {
    display: none;
  }
}

@media (max-width: 900px) {
  .chat-layout {
    grid-template-columns: 1fr;
    height: calc(100vh - var(--header-h) - 24px);
  }

  .side {
    display: none;
  }

  .mobile-history {
    display: grid;
  }
}
</style>

<style>
.side-drawer .el-drawer__body {
  padding: 0;
}
</style>
