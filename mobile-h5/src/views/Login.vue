<script setup lang="ts">
/**
 * 登录页（智监随行 H5）
 * 账号 + 密码登录
 */
import { ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { showFailToast, showSuccessToast } from 'vant'
import { useAuthStore } from '@/stores/auth'
import { hapticSuccess, hapticError } from '@/utils/haptic'

const logoUrl = `${import.meta.env.BASE_URL}app-logo.png`

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()

// 密码登录
const username = ref('')
const password = ref('')

const loading = ref(false)

const goRegister = () => router.push('/register')
const goForgot = () => router.push('/forgot-password')

function afterLogin() {
  hapticSuccess()
  showSuccessToast('登录成功')
  if (auth.user?.must_change_password) {
    router.replace('/force-password')
    return
  }
  const redirect = (route.query.redirect as string) || '/'
  router.replace(redirect)
}

async function onSubmit() {
  if (!username.value || !password.value) {
    showFailToast('请输入用户名和密码')
    hapticError()
    return
  }
  loading.value = true
  try {
    await auth.login(username.value, password.value)
    afterLogin()
  } catch (e: any) {
    hapticError()
    showFailToast(e?.response?.data?.detail || '登录失败，请检查账号或密码')
  } finally {
    loading.value = false
  }
}

</script>

<template>
  <div class="login-page">
    <div class="login-header">
      <img :src="logoUrl" alt="智监随行" class="logo" />
      <h1 class="title">智监随行</h1>
      <p class="subtitle">现场影像 · 文书处理 · 问题整改</p>
    </div>

    <div class="login-card">
      <van-form @submit="onSubmit">
        <van-cell-group inset>
          <van-field
            v-model="username"
            name="username"
            label="账号"
            placeholder="请输入账号"
            left-icon="manager-o"
            clearable
            :rules="[{ required: true, message: '请输入账号' }]"
          />
          <van-field
            v-model="password"
            type="password"
            name="password"
            label="密码"
            placeholder="请输入密码"
            left-icon="lock"
            :rules="[{ required: true, message: '请输入密码' }]"
          />
        </van-cell-group>

        <div class="login-actions">
          <van-button
            round
            block
            type="primary"
            native-type="submit"
            :loading="loading"
            loading-text="登录中..."
          >登录</van-button>

          <div class="register-link">
            还没有账号？
            <span @click="goRegister">立即注册</span>
          </div>
          <div class="forgot-link">
            <span @click="goForgot">忘记密码？</span>
          </div>
          <p class="tip">
            使用账号和密码登录，账号由管理员开通或自助注册
          </p>
        </div>
      </van-form>
    </div>

  </div>
</template>

<style scoped>
.login-page {
  min-height: 100vh;
  min-height: 100dvh;
  background: linear-gradient(160deg, #0f8f6e 0%, #0b6f55 55%, #094d3b 100%);
  padding: calc(env(safe-area-inset-top) + 48px) 20px 24px;
  display: flex;
  flex-direction: column;
}
.login-header {
  text-align: center;
  color: #fff;
  margin-bottom: 28px;
}
.logo {
  display: block;
  width: 88px;
  height: 88px;
  margin: 0 auto 16px;
  border-radius: 22px;
  object-fit: cover;
  box-shadow: 0 10px 26px rgba(0, 0, 0, 0.22);
}
.title {
  margin: 0 0 6px;
  font-size: 24px;
  font-weight: 700;
}
.subtitle {
  margin: 0;
  font-size: 13px;
  opacity: 0.85;
}
.login-card {
  background: #fff;
  border-radius: 18px;
  padding: 16px 0 8px;
  box-shadow: 0 8px 28px rgba(0, 0, 0, 0.08);
}
.login-actions {
  padding: 20px 16px 8px;
}
.tip {
  margin: 14px 0 0;
  font-size: 12px;
  color: #969799;
  text-align: center;
}
.register-link {
  text-align: center;
  margin-top: 12px;
  font-size: 14px;
  color: #666;
}
.register-link span {
  color: #0b8a68;
  font-weight: 500;
  cursor: pointer;
}
.register-link span:active {
  opacity: 0.7;
}
.forgot-link {
  text-align: center;
  margin-top: 8px;
  font-size: 14px;
}
.forgot-link span {
  color: #0b8a68;
  font-weight: 500;
  cursor: pointer;
}
.forgot-link span:active {
  opacity: 0.7;
}
</style>
