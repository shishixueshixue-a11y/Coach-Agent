<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api, errorText } from '../api/client'

const router = useRouter()
const route = useRoute()

// 演示账号预填，方便验收时直接点登录
const phone = ref('13900000001')
const password = ref('coach123')
const loading = ref(false)

async function submit() {
  if (!phone.value.trim() || !password.value) {
    ElMessage.warning('请输入手机号和密码')
    return
  }
  loading.value = true
  try {
    const { data } = await api.post('/auth/login', {
      phone: phone.value.trim(),
      password: password.value
    })
    localStorage.setItem('token', data.token)
    localStorage.setItem('coachName', data.coach?.name || '教练')
    ElMessage.success('登录成功')
    router.replace(route.query.redirect || '/chat')
  } catch (err) {
    ElMessage.error(errorText(err))
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login">
    <div class="brand enter">
      <span class="mark" />
      <span class="name">陪练助手</span>
    </div>

    <div class="hero enter enter-1">
      <h1 class="title-lg">登录教练工作台</h1>
      <p class="muted">建档、排课、通知与确认，一处完成。</p>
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
            @keyup.enter="submit"
          />
        </div>

        <div class="field">
          <label for="password">密码</label>
          <el-input
            id="password"
            v-model="password"
            size="large"
            type="password"
            show-password
            placeholder="演示密码"
            @keyup.enter="submit"
          />
        </div>

        <el-button class="submit" type="primary" size="large" :loading="loading" @click="submit">
          登录
        </el-button>

        <div class="demo">
          <span class="meta">演示账号</span>
          <code>13900000001 / coach123</code>
        </div>

        <div class="register-link">
          <span class="meta">还没有账号？</span>
          <router-link to="/register">用手机号注册</router-link>
        </div>
      </div>
    </div>

    <p class="foot meta enter enter-3">
      注册教练用手机号 + 短信验证码；演示账号保持原样，随时可登录。
    </p>
  </div>
</template>

<style scoped>
.login {
  min-height: 100vh;
  max-width: 420px;
  margin: 0 auto;
  padding: 12vh 20px 40px;
  display: flex;
  flex-direction: column;
}

.brand {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 40px;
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
  margin-bottom: 24px;
}

.hero p {
  margin-top: 8px;
}

.register-link {
  margin-top: 14px;
  text-align: center;
  font-size: 13px;
}

.register-link a {
  color: var(--ink);
  margin-left: 6px;
  text-decoration: none;
  border-bottom: 1px solid var(--line-strong);
}

.field {
  margin-bottom: 16px;
}

.field label {
  display: block;
  margin-bottom: 8px;
  font-size: 13px;
  color: var(--ink-2);
}

.submit {
  width: 100%;
  margin-top: 8px;
  height: 46px;
  border-radius: 12px;
}

.demo {
  margin-top: 18px;
  padding-top: 14px;
  border-top: 1px solid var(--line);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.demo code {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 12px;
  background: var(--surface-2);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 4px 8px;
  color: var(--ink-2);
}

.foot {
  margin-top: auto;
  text-align: center;
  padding-top: 28px;
}
</style>
