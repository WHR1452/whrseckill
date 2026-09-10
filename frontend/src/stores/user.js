import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { getProfile } from '@/api/auth'
import api from '@/api/index'

export const useUserStore = defineStore('user', () => {
  const user = ref(null)
  const isLoggedIn = computed(() => !!user.value)

  // 幂等初始化：多次调用共享同一个请求，避免并发重复拉取。
  let initPromise = null

  function initAuth() {
    const token = sessionStorage.getItem('access_token')
    // 没有 token 直接视为未登录，立即就绪。
    if (!token) {
      return Promise.resolve()
    }
    if (!initPromise) {
      initPromise = fetchProfile()
        .catch(() => {
          // 失败（含 refresh 续期也失败）保持未登录；
          // 拦截器已清除失效 token，这里不重复处理。
          user.value = null
        })
    }
    return initPromise
  }

  async function fetchProfile() {
    const res = await getProfile()
    user.value = res.data
  }

  function setTokens(access, refresh) {
    sessionStorage.setItem('access_token', access)
    if (refresh) {
      sessionStorage.setItem('refresh_token', refresh)
    }
  }

  function logout() {
    user.value = null
    initPromise = null
    sessionStorage.removeItem('access_token')
    sessionStorage.removeItem('refresh_token')
  }

  return {
    user,
    isLoggedIn,
    initAuth,
    fetchProfile,
    setTokens,
    logout,
  }
})
