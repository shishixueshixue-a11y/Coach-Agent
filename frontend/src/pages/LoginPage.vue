<script setup>
// M3 实现：POST /api/auth/login，拿 JWT 存 localStorage，再跳转对话页。
// 现在是静态骨架，用来确认路由与表单布局。
</script>

<template>
  <div class="login-wrap">
    <el-card shadow="always" class="login-card">
      <template #header>教练登录</template>

      <el-form label-position="top">
        <el-form-item label="手机号">
          <el-input placeholder="11 位手机号" maxlength="11" />
        </el-form-item>
        <el-form-item label="验证码 / 密码">
          <el-input placeholder="开发阶段可用固定验证码" />
        </el-form-item>
        <el-button type="primary" class="login-btn" disabled>登录</el-button>
      </el-form>
    </el-card>
  </div>
</template>

<style scoped>
.login-wrap {
  display: flex;
  justify-content: center;
  padding-top: 8vh;
}

.login-card {
  width: 360px;
}

.login-btn {
  width: 100%;
}
</style>
