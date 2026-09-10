import api from './index'

// Auth
export const login = (data) => api.post('/auth/token/', data)
export const register = (data) => api.post('/auth/register/', data)
export const refreshToken = (refresh) => api.post('/auth/token/refresh/', { refresh })
export const getProfile = () => api.get('/auth/profile/')

// Products
export const getProducts = (params) => api.get('/products/public/', { params })
export const getProductDetail = (slug) => api.get(`/products/public/${slug}/`)
export const getCategories = () => api.get('/products/categories/')

// Seckill
export const getSeckillList = (params) => api.get('/seckill/activities/', { params })
export const getSeckillDetail = (id) => api.get(`/seckill/activities/${id}/`)
export const getSeckillSign = (activityId) => api.get(`/seckill/sign/${activityId}/`)
export const seckillPurchase = (data) => api.post('/seckill/purchase/', data, { silent: true })
// 轮询秒杀建单结果。orderNo 为可选：传则按「本次受理唯一 order_no」精确查；不传则退回 activity 聚合。
export const getSeckillResult = (activityId, orderNo) =>
  api.get(`/seckill/result/${activityId}/`, orderNo ? { params: { order_no: orderNo } } : undefined)

// Orders
export const getOrders = (params) => api.get('/orders/', { params })
export const getOrderCounts = () => api.get('/orders/counts/')
export const getOrderDetail = (orderNo) => api.get(`/orders/${orderNo}/`)
export const payOrder = (orderNo, data) => api.post(`/orders/${orderNo}/pay/`, data || {})
export const cancelOrder = (orderNo) => api.post(`/orders/${orderNo}/cancel/`)
// Normal (non-seckill) purchase at the product's original price.
export const createNormalOrder = (data) => api.post('/orders/normal/', data)

// Wallet / payment
export const getPaymentMethods = () => api.get('/users/payment-methods/')
export const recharge = (amount) => api.post('/users/recharge/', { amount })
export const getWalletTransactions = (params) => api.get('/users/transactions/', { params })
