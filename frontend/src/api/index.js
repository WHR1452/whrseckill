import axios from 'axios'
import { ElMessage } from 'element-plus'

const api = axios.create({
  baseURL: '/api/v1',
  timeout: 10000,
  headers: {
    'Content-Type': 'application/json',
  },
})

// 裸实例：仅用于 refresh token，避免触发自身响应拦截器造成递归。
const rawAxios = axios.create({
  baseURL: '/api/v1',
  timeout: 10000,
  headers: { 'Content-Type': 'application/json' },
})

// Request interceptor: attach JWT token + guest token
api.interceptors.request.use(
  (config) => {
    const token = sessionStorage.getItem('access_token')
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    // 访客令牌：未登录加购时由 cart store 写入 localStorage；这里仅「携带已有令牌」，
    // 不主动生成，避免对无需购物车的匿名请求也制造无谓的匿名购物车。
    const guestToken = localStorage.getItem('guest_token')
    if (guestToken) {
      config.headers['X-Guest-Token'] = guestToken
    }
    return config
  },
  (error) => Promise.reject(error)
)

// ---- 401 自动续期相关 ----
// isRefreshing: 是否正在刷新 access token（保证只发一次刷新请求）
// subscribers: 并发 401 请求的回调队列，刷新成功后统一重发
let isRefreshing = false
let subscribers = []

function onAccessTokenRefreshed(newAccess) {
  subscribers.forEach((cb) => cb(newAccess))
  subscribers = []
}

function addSubscriber(cb) {
  subscribers.push(cb)
}

async function doRefresh(originalRequest) {
  const refresh = sessionStorage.getItem('refresh_token')
  if (!refresh) {
    throw new Error('no_refresh_token')
  }
  // 用裸实例调用刷新接口（返回裸 {access, refresh}）
  const resp = await rawAxios.post('/auth/token/refresh/', { refresh })
  const { access, refresh: newRefresh } = resp.data
  sessionStorage.setItem('access_token', access)
  if (newRefresh) {
    sessionStorage.setItem('refresh_token', newRefresh)
  }
  // 更新原始请求的授权头并重发
  originalRequest.headers.Authorization = `Bearer ${access}`
  onAccessTokenRefreshed(access)
  return api(originalRequest)
}

// 登录失效提示节流：每分钟最多弹一次，避免多个 401 并发时「请登录」刷屏。
let lastLoginNotifyTs = 0
function notifyLoginExpired() {
  const now = Date.now()
  if (now - lastLoginNotifyTs >= 60000) {
    lastLoginNotifyTs = now
    ElMessage.warning('登录已失效，请登录后操作')
  }
}

// Response interceptor: handle errors globally
api.interceptors.response.use(
  (response) => {
    const data = response.data
    // If the API returns a non-success code, show error (silent 请求不弹 toast)
    if (data.code && data.code !== 200 && data.code !== 201) {
      if (!response.config?.silent) ElMessage.error(data.message || '请求失败')
      return Promise.reject(new Error(data.message))
    }
    return data
  },
  async (error) => {
    const { config, response } = error
    if (response && response.status === 401) {
      const refresh = sessionStorage.getItem('refresh_token')
      if (config._retry || !refresh) {
        // 未登录 / 凭证失效且无 refresh：清理失效 token，节流提示「请登录」。
        // 对 GET 请求【移除 Authorization 后匿名重试一次】——商品/分类/秒杀列表等
        // 公开接口在过期 token 下也能正常返回，避免公开页面空白；需鉴权的接口
        // 重试仍 401，由调用方 / 路由守卫兜底。不自动跳转登录页：登录完全由用户
        // 主动触发（点「登录」按钮，或访问 requiresAuth 页面被路由守卫拦截）。
        sessionStorage.removeItem('access_token')
        sessionStorage.removeItem('refresh_token')
        notifyLoginExpired()
        if (!config._retry && (config.method || 'get').toLowerCase() === 'get') {
          config._retry = true
          if (config.headers) delete config.headers.Authorization
          return api(config)
        }
        return Promise.reject(error)
      } else if (isRefreshing) {
        // 已有刷新进行中：排队，等刷新完成后用新 token 重发
        return new Promise((resolve) => {
          addSubscriber((newAccess) => {
            config.headers.Authorization = `Bearer ${newAccess}`
            resolve(api(config))
          })
        })
      } else {
        config._retry = true
        isRefreshing = true
        try {
          return await doRefresh(config)
        } catch (refreshErr) {
          sessionStorage.removeItem('access_token')
          sessionStorage.removeItem('refresh_token')
          notifyLoginExpired()
          return Promise.reject(refreshErr)
        } finally {
          isRefreshing = false
        }
      }
    } else if (error.response) {
      if (config?.silent) {
        return Promise.reject(error)
      }
      const { status, data } = error.response
      switch (status) {
        case 403:
          ElMessage.error(data?.message || '没有权限')
          break
        case 429:
          ElMessage.warning('请求过于频繁，请稍后再试')
          break
        default:
          ElMessage.error(data?.message || '服务器错误')
      }
    } else {
      if (!config?.silent) ElMessage.error('网络连接失败')
    }
    return Promise.reject(error)
  }
)

export default api
