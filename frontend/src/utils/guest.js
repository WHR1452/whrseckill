/**
 * 访客（未登录）身份令牌。
 *
 * 未登录用户加购时，前端生成一个 UUID 存于 localStorage，并在每个请求带上
 * ``X-Guest-Token`` 头；后端据此定位「匿名购物车」。登录后该令牌对应的购物车
 * 会被合并进账号（见 CartMergeView），令牌本身保留无妨（已登录后加购走用户购物车）。
 */
const GUEST_TOKEN_KEY = 'guest_token'

export function getGuestToken() {
  let token = localStorage.getItem(GUEST_TOKEN_KEY)
  if (!token) {
    token =
      (typeof crypto !== 'undefined' && crypto.randomUUID)
        ? crypto.randomUUID()
        : `g_${Date.now()}_${Math.random().toString(16).slice(2)}`
    localStorage.setItem(GUEST_TOKEN_KEY, token)
  }
  return token
}

export function hasGuestToken() {
  return !!localStorage.getItem(GUEST_TOKEN_KEY)
}

export function clearGuestToken() {
  localStorage.removeItem(GUEST_TOKEN_KEY)
}
