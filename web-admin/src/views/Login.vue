<template>
  <div class="login-container">
    <div class="login-left">
      <div class="brand">
        <div class="brand-logo-window">
          <img src="/app-logo.png" alt="智监随行 Logo" class="brand-logo" />
        </div>
        <h1>智监随行</h1>
        <p>工程监理智能协办平台</p>
      </div>
    </div>
    <div class="login-right">
      <el-card class="login-card" shadow="never">
        <template #header>
          <h2>登录</h2>
        </template>

        <el-form :model="form" label-position="top" @submit.prevent="handleSubmit">
          <el-form-item label="用户名">
            <el-input v-model="form.username" placeholder="请输入用户名" prefix-icon="User" />
          </el-form-item>
          <el-form-item label="密码">
            <el-input
              v-model="form.password"
              type="password"
              placeholder="请输入密码"
              prefix-icon="Lock"
              show-password
              @keyup.enter="handleSubmit"
            />
          </el-form-item>
          <div class="forgot-link">
            <span @click="goForgot">忘记密码？</span>
          </div>
          <el-form-item>
            <el-button type="primary" :loading="loading" style="width: 100%" @click="handleSubmit">
              登录
            </el-button>
          </el-form-item>
        </el-form>

        <div class="switch-mode">
          <span>还没有账号？</span>
          <span class="link" @click="goRegister">立即注册</span>
        </div>
      </el-card>
    </div>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const auth = useAuthStore()
const loading = ref(false)

const form = reactive({
  username: '',
  password: '',
})

function goForgot() {
  router.push('/forgot-password')
}

function goRegister() {
  router.push('/register')
}

async function handleSubmit() {
  if (!form.username) {
    ElMessage.warning('请输入用户名')
    return
  }
  if (!form.password) {
    ElMessage.warning('请输入密码')
    return
  }
  loading.value = true
  try {
    await auth.login(form.username, form.password)
    ElMessage.success('登录成功')
    // 管理员把账号重置为一次性临时口令时，先强制去改密页
    router.push(auth.userInfo?.must_change_password ? '/force-password' : '/dashboard')
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail || '登录失败')
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-container {
  display: flex;
  min-height: 100vh;
}
.login-left {
  width: 45%;
  background: linear-gradient(135deg, #128a6b 0%, #0a4f3c 100%);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 40px;
}
.brand h1 {
  font-size: 46px;
  color: #fff;
  margin: 18px 0 12px;
  letter-spacing: 4px;
}
.brand {
  text-align: center;
}
.brand-logo-window {
  width: 200px;
  height: 200px;
  margin: 0 auto;
  overflow: hidden;
  border-radius: 40px;
  background: transparent;
  box-shadow: 0 18px 50px rgba(0, 0, 0, 0.28);
}
.brand-logo {
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: center top;
}
.brand p {
  color: rgba(255,255,255,0.75);
  font-size: 18px;
  margin: 0;
}
.login-right {
  width: 55%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #f5f7fa;
  padding: 40px;
}
.login-card {
  width: 420px;
  border-radius: 10px;
}
.login-card h2 {
  margin: 0;
  text-align: center;
  font-size: 22px;
  color: #333;
}

.switch-mode {
  text-align: center;
  margin-top: 16px;
  font-size: 14px;
  color: #999;
}
.switch-mode .link {
  color: var(--el-color-primary);
  cursor: pointer;
  margin-left: 4px;
}
.switch-mode .link:hover {
  text-decoration: underline;
}
.forgot-link {
  text-align: right;
  margin: -8px 0 8px;
  font-size: 13px;
}
.forgot-link span {
  color: var(--el-color-primary);
  cursor: pointer;
}
.forgot-link span:hover {
  text-decoration: underline;
}
@media (max-width: 768px) {
  .login-left {
    display: none;
  }
  .login-right {
    width: 100%;
    padding: 20px;
  }
}
</style>
