import api from './index'

// 购物车接口（支持匿名：匿名请求后端依据 X-Guest-Token 头定位匿名购物车）
export const getCart = () => api.get('/cart/')
export const addCartItem = (productId, quantity = 1) =>
  api.post('/cart/items/', { product_id: productId, quantity })
export const updateCartItem = (id, quantity) =>
  api.patch(`/cart/items/${id}/`, { quantity })
export const removeCartItem = (id) => api.delete(`/cart/items/${id}/`)
// 清空购物车（DELETE /cart/）
export const clearCart = () => api.delete('/cart/')
// 登录后合并：把访客令牌对应的匿名购物车并入当前账号
export const mergeGuestCart = (guestToken) =>
  api.post('/cart/merge/', { guest_token: guestToken })
