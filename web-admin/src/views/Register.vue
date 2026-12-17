<template>
  <div class="register-container">
    <div class="register-left">
      <div class="brand">
        <div class="brand-logo-window">
          <img src="/app-logo.png" alt="智监随行 Logo" class="brand-logo" />
        </div>
        <h1>智监随行</h1>
        <p>工程监理智能协办平台</p>
      </div>
    </div>
    <div class="register-right">
      <el-card class="register-card" shadow="never">
        <template #header>
          <h2>注册账号</h2>
        </template>

        <el-form :model="form" label-position="top" @submit.prevent="handleSubmit">
          <el-form-item label="用户名">
            <el-input v-model="form.username" placeholder="3-64 位字母、数字或 _ . -" prefix-icon="User" />
          </el-form-item>
          <el-form-item label="密码">
            <el-input
              v-model="form.password"
              type="password"
              placeholder="至少 8 位"
              prefix-icon="Lock"
              show-password
            />
          </el-form-item>
          <el-form-item label="确认密码">
            <el-input
              v-model="confirmPassword"
              type="password"
              placeholder="请再次输入密码"
              prefix-icon="Lock"
              show-password
              @keyup.enter="handleSubmit"
            />
          </el-form-item>

          <p class="tip">注册后为普通成员账号，加入具体项目由项目负责人邀请或提交申请</p>

          <el-form-item>
            <el-button type="primary" :loading="loading" style="width: 100%" @click="handleSubmit">
              注册并登录
            </el-button>
          </el-form-item>
        </el-form>

        <div class="switch-mode">
          <span>已有账号？</span>
          <span class="link" @click="goLogin">去登录</span>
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
const confirmPassword = ref('')

async function handleSubmit() {
  const username = form.username.trim()

  if (!/^[A-Za-z0-9_.-]{3,64}$/.test(username)) {
    ElMessage.warning('用户名需为 3-64 位字母、数字或 _ . -')
    return
  }
  if (form.password.length < 8) {
    ElMessage.warning('密码至少 8 位')
    return
  }
  if (form.password !== confirmPassword.value) {
    ElMessage.warning('两次输入的密码不一致')
    return
  }

  loading.value = true
  try {
    await auth.register({
      username,
      password: form.password,
    })
    ElMessage.success('注册成功')
    router.push('/dashboard')
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '注册失败，请稍后重试')
  } finally {
    loading.value = false
  }
}

function goLogin() {
  router.replace('/login')
}
</script>

<style scoped>
.register-container {
  display: flex;
  min-height: 100vh;
}
.register-left {
  width: 45%;
  background: linear-gradient(135deg, #128a6b 0%, #0a4f3c 100%);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 40px;
}
.brand {
  text-align: center;
}
.brand h1 {
  font-size: 46px;
  color: #fff;
  margin: 18px 0 12px;
  letter-spacing: 4px;
}
.brand-logo-window {
  width: 200px;
  height: 200px;
  margin: 0 auto;
  overflow: hidden;
  border-radius: 40px;
  box-shadow: 0 18px 50px rgba(0, 0, 0, 0.28);
}
.brand-logo {
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: center top;
}
.brand p {
  color: rgba(255, 255, 255, 0.75);
  font-size: 18px;
  margin: 0;
}
.register-right {
  width: 55%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #f5f7fa;
  padding: 40px;
}
.register-card {
  width: 420px;
  border-radius: 10px;
}
.register-card h2 {
  margin: 0;
  text-align: center;
  font-size: 22px;
  color: #333;
}
.tip {
  margin: -4px 0 14px;
  font-size: 12px;
  line-height: 1.6;
  color: #909399;
}
.switch-mode {
  text-align: center;
  margin-top: 4px;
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
@media (max-width: 768px) {
  .register-left {
    display: none;
  }
  .register-right {
    width: 100%;
    padding: 20px;
  }
}
</style>
