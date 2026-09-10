import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { ElMessage } from 'element-plus'

import {
  getCart,
  addCartItem,
  updateCartItem,
  removeCartItem,
  clearCart,
  mergeGuestCart as mergeGuestCartApi,
} from '@/api/cart'
import { getGuestToken, hasGuestToken } from '@/utils/guest'

/**
 * 购物车全局状态。
 *
 * 关键能力：
 * - 匿名可加购：addItem 前确保 localStorage 有 guest_token，请求拦截器会自动带上
 *   ``X-Guest-Token``，后端据此写入匿名购物车。
 * - 登录自动合并：mergeGuestCart 在登录成功后调用，把匿名购物车并入账号。
 * - count：头部角标用的购物车商品总件数。
 */
export const useCartStore = defineStore('cart', () => {
  const items = ref([])
  const totalQuantity = ref(0)
  const totalAmount = ref('0.00')
  const loaded = ref(false)
  const loading = ref(false)

  // 头部角标：购物车总件数
  const count = computed(() => totalQuantity.value)

  function applyPayload(payload) {
    items.value = payload?.items ?? []
    totalQuantity.value = payload?.total_quantity ?? 0
    totalAmount.value = payload?.total_amount ?? '0.00'
  }

  async function fetchCart() {
    loading.value = true
    try {
      const res = await getCart()
      applyPayload(res.data)
      loaded.value = true
    } finally {
      loading.value = false
    }
  }

  async function addItem(productId, quantity = 1) {
    // 确保匿名身份令牌存在（拦截器随之带上 X-Guest-Token）；已登录则走用户购物车。
    getGuestToken()
    const res = await addCartItem(productId, quantity)
    // 后端返回合并后的购物车快照，直接刷新角标与列表。
    applyPayload(res.data)
    ElMessage.success('已加入购物车')
    return res.data
  }

  async function updateItem(id, quantity) {
    const res = await updateCartItem(id, quantity)
    applyPayload(res.data)
  }

  async function removeItem(id) {
    const res = await removeCartItem(id)
    applyPayload(res.data)
  }

  async function clear() {
    await clearCart()
    items.value = []
    totalQuantity.value = 0
    totalAmount.value = '0.00'
  }

  /**
   * 登录后调用：把匿名购物车合并进当前账号。
   * 幂等：无令牌 / 合并接口失败都不影响登录主流程。
   * 注意：本地 action 名与导入的 API 函数同名会被遮蔽，故内部调用改名后的
   * ``mergeGuestCartApi``，否则会无限递归（RangeError 被 catch 静默吞掉）。
   */
  async function mergeGuestCart() {
    if (!hasGuestToken()) return
    const token = getGuestToken()
    try {
      const res = await mergeGuestCartApi(token)
      applyPayload(res.data)
    } catch {
      // 合并失败不阻断登录（下次进入购物车页仍会按身份拉取）
    }
  }

  return {
    items,
    totalQuantity,
    totalAmount,
    count,
    loaded,
    loading,
    fetchCart,
    addItem,
    updateItem,
    removeItem,
    clear,
    mergeGuestCart,
  }
})
