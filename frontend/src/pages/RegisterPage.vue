<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api, errorText } from '../api/client'

const router = useRouter()

const phone = ref('')
const code = ref('')
const name = ref('')
const depot = ref('北京市朝阳区望京SOHO')
const password = ref('')
const confirmPassword = ref('')

const sending = ref(false)
const submitting = ref(false)
const countdown = ref(0)
let timer = null

const phoneOk = computed(() => /^1[3-9]\d{9}$/.test(phone.value.trim()))
const canSubmit = computed(
  () =>
    phoneOk.value &&
    code.value.trim().length >= 4 &&
    password.value.length >= 6 &&
    password.value === confirmPassword.value
)

async function sendCode() {
  if (!phoneOk.value) {
    ElMessage.warning('请先填写 11 位手机号')
    return
  }
  sending.value = true
  try {
    const { data } = await api.post('/auth/send-code', { phone: phone.value.trim() })
    ElMessage.success(data.debug_code ? `验证码已生成（Mock：${data.debug_code}）` : '验证码已发送，请查看短信')
    countdown.value = 60
    timer = setInterval(() => {
      countdown.value -= 1
      if (countdown.value <= 0) {
        clearInterval(timer)
        timer = null
      }
    }, 1000)
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    sending.value = false
  }
}

async function submit() {
  if (!phoneOk.value) {
    ElMessage.warning('手机号格式不正确')
    return
  }
  if (password.value.length < 6) {
    ElMessage.warning('密码至少 6 位')
    return
  }
  if (password.value !== confirmPassword.value) {
    ElMessage.warning('两次输入的密码不一致')
    return
  }
  submitting.value = true
  try {
    const { data } = await api.post('/auth/register', {
      phone: phone.value.trim(),
      code: code.value.trim(),
      password: password.value,
      name: name.value.trim() || undefined,
      depot_address: depot.value.trim()
    })
    localStorage.setItem('token', data.token)
    localStorage.setItem('coachName', data.coach?.name || '教练')
    ElMessage.success('注册成功，已自动登录')
    router.replace('/students')
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    submitting.value = false
  }
}

onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
})
</script>

<template>
  <div class="login">
    <div class="brand enter">
      <span class="mark" />
      <span class="name">陪练助手</span>
    </div>

    <div class="hero enter enter-1">
      <h1 class="title-lg">注册教练账号</h1>
      <p class="muted">短信验证手机号，设置密码后即可开始建档排课。</p>
    </div>

    <div class="card enter enter-2">
      <div class="card-body">
        <div class="field">
          <label for="phone">手机号</label>
          <el-input
            id="phone"
            v-model="phone"
            size="large"
            maxlength="11"
            placeholder="11 位手机号"
          />
        </div>

        <div class="field">
          <label for="code">短信验证码</label>
          <div class="code-row">
            <el-input
              id="code"
              v-model="code"
              size="large"
              maxlength="8"
              inputmode="numeric"
              placeholder="6 位验证码"
            />
            <button
              class="code-btn"
              type="button"
              :disabled="sending || countdown > 0 || !phoneOk"
              @click="sendCode"
            >
              {{ countdown > 0 ? `${countdown}s` : '获取验证码' }}
            </button>
          </div>
        </div>

        <div class="field">
          <label for="name">称呼（可选）</label>
          <el-input id="name" v-model="name" size="large" maxlength="20" placeholder="比如：王教练" />
        </div>

        <div class="field">
          <label for="depot">出发地（排课起点）</label>
          <el-input id="depot" v-model="depot" size="large" placeholder="北京市朝阳区望京SOHO" />
        </div>

        <div class="field">
          <label for="password">设置密码</label>
          <el-input
            id="password"
            v-model="password"
            size="large"
            type="password"
            show-password
            placeholder="至少 6 位"
          />
        </div>

        <div class="field">
          <label for="confirm">确认密码</label>
          <el-input
            id="confirm"
            v-model="confirmPassword"
            size="large"
            type="password"
            show-password
            placeholder="再输入一次"
            @keyup.enter="submit"
          />
        </div>

        <el-button
          class="submit"
          type="primary"
          size="large"
          :loading="submitting"
          :disabled="!canSubmit"
          @click="submit"
        >
          注册并登录
        </el-button>

        <div class="alt">
          <span class="meta">已经有账号？</span>
          <router-link to="/login">去登录</router-link>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.login {
  min-height: 100vh;
  max-width: 420px;
  margin: 0 auto;
  padding: 10vh 20px 40px;
  display: flex;
  flex-direction: column;
}

.brand {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 32px;
}

.mark {
  width: 12px;
  height: 12px;
  border-radius: 4px;
  background: var(--ink);
}

.name {
  font-weight: 650;
  letter-spacing: -0.02em;
}

.hero {
  margin-bottom: 20px;
}

.hero p {
  margin-top: 8px;
}

.field {
  margin-bottom: 14px;
}

.field label {
  display: block;
  margin-bottom: 8px;
  font-size: 13px;
  color: var(--ink-2);
}

.code-row {
  display: flex;
  gap: 8px;
}

.code-btn {
  flex: 0 0 auto;
  min-width: 104px;
  padding: 0 12px;
  border: 1px solid var(--line-strong);
  border-radius: 10px;
  background: var(--surface);
  color: var(--ink);
  font-size: 13px;
  font-family: inherit;
  cursor: pointer;
  transition: background-color 0.15s, opacity 0.15s;
}

.code-btn:hover:not(:disabled) {
  background: var(--surface-2);
}

.code-btn:disabled {
  opacity: 0.45;
  cursor: default;
}

.submit {
  width: 100%;
  margin-top: 6px;
  height: 46px;
  border-radius: 12px;
}

.alt {
  margin-top: 16px;
  text-align: center;
  font-size: 13px;
}

.alt a {
  color: var(--ink);
  margin-left: 6px;
  text-decoration: none;
  border-bottom: 1px solid var(--line-strong);
}
</style>
