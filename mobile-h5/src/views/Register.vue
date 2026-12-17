<template>
  <div class="register-page">
    <div class="register-header">
      <img :src="logoUrl" alt="智监随行" class="logo" />
      <h1>注册账号</h1>
      <p>工程监理智能协办平台</p>
    </div>

    <div class="register-card">
      <van-form @submit="onSubmit">
        <van-cell-group inset>
          <van-field
            v-model="form.username"
            name="username"
            label="用户名"
            placeholder="3-64 位字母、数字或 _ . -"
            left-icon="manager-o"
            clearable
            :rules="[{ required: true, message: '请输入用户名' }]"
          />
          <van-field
            v-model="form.password"
            type="password"
            name="password"
            label="密码"
            placeholder="至少 8 位"
            left-icon="lock"
            :rules="[{ required: true, message: '请输入密码' }]"
          />
          <van-field
            v-model="confirmPassword"
            type="password"
            name="confirm_password"
            label="确认密码"
            placeholder="请再次输入密码"
            left-icon="lock"
            :rules="[{ required: true, message: '请再次输入密码' }]"
          />
        </van-cell-group>

        <p class="tip">注册后为普通成员账号，加入具体项目由项目负责人邀请或提交申请</p>

        <div class="register-actions">
          <van-button
            round
            block
            type="primary"
            native-type="submit"
            :loading="loading"
            loading-text="注册中..."
          >注册并登录</van-button>
          <div class="login-link">
            已有账号？
            <span @click="goLogin">去登录</span>
          </div>
        </div>
      </van-form>
    </div>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { showFailToast, showSuccessToast } from 'vant'
import { useAuthStore } from '@/stores/auth'
import { hapticSuccess, hapticError } from '@/utils/haptic'

const logoUrl = `${import.meta.env.BASE_URL}app-logo.png`
const router = useRouter()
const auth = useAuthStore()

const form = reactive({
  username: '',
  password: '',
})
const confirmPassword = ref('')
const loading = ref(false)

async function onSubmit() {
  const username = form.username.trim()

  if (!/^[A-Za-z0-9_.-]{3,64}$/.test(username)) {
    showFailToast('用户名需为 3-64 位字母、数字或 _ . -')
    return
  }
  if (form.password.length < 8) {
    showFailToast('密码至少 8 位')
    return
  }
  if (form.password !== confirmPassword.value) {
    showFailToast('两次输入的密码不一致')
    return
  }

  loading.value = true
  try {
    await auth.register({
      username,
      password: form.password,
    })
    hapticSuccess()
    showSuccessToast('注册成功')
    router.replace('/')
  } catch (e: any) {
    hapticError()
    showFailToast(e?.response?.data?.detail || '注册失败，请稍后重试')
  } finally {
    loading.value = false
  }
}

function goLogin() {
  router.replace('/login')
}
</script>

<style scoped>
.register-page {
  min-height: 100vh;
  background: linear-gradient(180deg, #0f8f6e 0%, #0b6f55 220px, #f5f7fa 220px);
  padding: 30px 18px;
  box-sizing: border-box;
}

.register-header {
  text-align: center;
  margin-bottom: 20px;
  color: #fff;
}

.logo {
  display: block;
  width: 64px;
  height: 64px;
  margin: 0 auto 12px;
  border-radius: 16px;
  object-fit: cover;
  box-shadow: 0 6px 16px rgba(0, 0, 0, 0.2);
}

.register-header h1 {
  margin: 0;
  font-size: 24px;
  color: #fff;
}

.register-header p {
  margin: 8px 0 0;
  color: rgba(255, 255, 255, 0.8);
  font-size: 14px;
}

.register-card {
  background: white;
  border-radius: 14px;
  padding: 8px 0 4px;
  box-shadow: 0 4px 18px rgba(0, 0, 0, 0.06);
}

.tip {
  margin: 12px 16px 0;
  font-size: 12px;
  line-height: 1.6;
  color: #969799;
}

.register-actions {
  margin: 18px 16px 14px;
}

.login-link {
  text-align: center;
  margin-top: 12px;
  font-size: 14px;
  color: #666;
}

.login-link span {
  color: #0b8a68;
  font-weight: 500;
  cursor: pointer;
}
</style>
