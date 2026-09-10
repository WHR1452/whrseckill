import { defineStore } from 'pinia'
import { ref } from 'vue'
import { getSeckillList, getSeckillDetail, getSeckillSign, seckillPurchase, getSeckillResult } from '@/api/auth'
import { setServerOffset } from '@/utils/time'

// 兼容后端两种响应结构：
//  - 包裹式：{ code, message, data }            → 返回 data 内层
//  - 裸对象：详情 {id,title,...} / 列表 {count,results,...} → 原样返回
// 详情接口有 2s 缓存：未命中返回包裹、命中返回裸对象，前端必须兼容两种，
// 否则 2s 内刷新会拿到裸对象、解析失败导致详情页空白。
function unwrap(res) {
  const body = res?.data ?? res
  if (body && typeof body === 'object' && !Array.isArray(body) && 'code' in body && 'data' in body) {
    return body.data
  }
  return body
}

export const useSeckillStore = defineStore('seckill', () => {
  const activities = ref([])
  const currentActivity = ref(null)
  const loading = ref(false)
  const purchasing = ref(false)
  const result = ref(null)
  // 幂等键：一次抢购意图稳定生成一次，purchase 内的网络重试/补偿复用同一 key，
  // 后端据此拦截重复扣减/重复入队。
  const currentIdemKey = ref(null)
  // 轮询开关：组件卸载/重新抢购时置 false，中断进行中的短轮询，
  // 避免旧请求泄漏到其它详情页（purchasing 为全局状态）。
  let pollingActive = false

  async function fetchActivities(params = {}) {
    loading.value = true
    try {
      const res = await getSeckillList(params)
      // 后端列表可能返回「{code,message,data} 包裹」或裸对象（缓存命中路径），
      // 统一用 unwrap 兼容两种结构，避免偶发空白。
      const payload = unwrap(res)
      activities.value = payload?.results ?? (Array.isArray(payload) ? payload : [])
    } finally {
      loading.value = false
    }
  }

  async function fetchDetail(id) {
    loading.value = true
    try {
      const res = await getSeckillDetail(id)
      // 后端详情可能返回「{code,message,data} 包裹」或裸对象（2s 缓存命中路径），
      // 用 unwrap 兼容两种结构，取内层详情对象（含 title/price/stock/server_time）。
      const detail = unwrap(res)
      currentActivity.value = detail
      // Calibrate the local clock against server time for accurate countdown.
      if (detail?.server_time) {
        setServerOffset(detail.server_time)
      }
    } catch (err) {
      // 加载失败（网络/服务端异常）时清空，避免残留包裹对象导致页面空渲染。
      currentActivity.value = null
    } finally {
      loading.value = false
    }
  }

  async function purchase(activityId) {
    purchasing.value = true
    result.value = null
    try {
      // Step 1: Get sign token
      const signRes = await getSeckillSign(activityId)
      const { token } = signRes.data

      // 幂等键：本页面实例首次抢购时生成，后续重试复用同一 key。
      if (!currentIdemKey.value) {
        currentIdemKey.value =
          (typeof crypto !== 'undefined' && crypto.randomUUID)
            ? crypto.randomUUID()
            : `s_${Date.now()}_${Math.random().toString(16).slice(2)}`
      }

      // Step 2: Submit purchase with sign token + idempotency key
      const purchaseRes = await seckillPurchase({
        activity_id: activityId,
        sign_token: token,
        idempotency_key: currentIdemKey.value,
      })

      result.value = purchaseRes.data

      // Step 3: 轮询建单结果（短连接，替代原 SSE 长连）。把后端返回的
      // order_no 作为精确追踪柄，限购>1 也不会误报。
      if (purchaseRes.data?.queue) {
        await streamResult(activityId, purchaseRes.data.order_no)
      }

      return result.value
    } catch (err) {
      // 下单被后端拒绝（限购达上限 / 已结束 / 系统错误等）：把错误信息写入
      // result，由详情页底部反馈框统一展示，避免只在右上角弹一次 toast 后丢失。
      const msg =
        err?.response?.data?.message ||
        err?.message ||
        '下单失败，请稍后重试'
      result.value = { status: 'failed', message: msg }
      return result.value
    } finally {
      purchasing.value = false
    }
  }

  async function streamResult(activityId, orderNo) {
    const MAX_POLL = 20        // 20 轮 ≈ 30s，与原 SSE 30s deadline 对齐
    const INTERVAL = 1500      // 1.5s 轮询间隔（比原 SSE 2s DB 兜底更密、更实时）
    pollingActive = true
    try {
      for (let i = 0; i < MAX_POLL; i++) {
        if (!pollingActive) {
          result.value = { status: 'failed', message: '已取消' }
          return result.value
        }
        // 按 order_no 精确查本次受理对应的建单结果（限购>1 也不会误报）。
        const res = await getSeckillResult(activityId, orderNo)
        const payload = res?.data
        if (!payload) {
          result.value = { status: 'failed', message: '响应异常' }
          return result.value
        }
        if (payload.status === 'completed' || payload.status === 'timeout' || payload.status === 'failed') {
          result.value = payload
          return payload
        }
        // processing / none：建单在途或尚未落库，等下一轮
        await new Promise((r) => setTimeout(r, INTERVAL))
      }
      result.value = { status: 'timeout', message: '查询超时，请在订单中心查看结果' }
      return result.value
    } catch {
      // 网络/鉴权失败：降级提示去订单中心查看，不再阻塞
      result.value = { status: 'failed', message: '网络连接失败，请在订单中心查看' }
      return result.value
    } finally {
      pollingActive = false
    }
  }

  function reset() {
    // 终止可能还在进行的短轮询，避免旧请求泄漏到其它详情页。
    pollingActive = false
    currentActivity.value = null
    result.value = null
    currentIdemKey.value = null
    purchasing.value = false
  }

  return {
    activities,
    currentActivity,
    loading,
    purchasing,
    result,
    currentIdemKey,
    fetchActivities,
    fetchDetail,
    purchase,
    streamResult,
    reset,
  }
})
