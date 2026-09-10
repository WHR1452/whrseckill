import { createRouter, createWebHistory } from 'vue-router'
import { useUserStore } from '@/stores/user'

const routes = [
  {
    path: '/',
    component: () => import('@/components/layout/AppLayout.vue'),
    children: [
      {
        path: '',
        name: 'Home',
        component: () => import('@/views/home/HomePage.vue'),
      },
      {
        path: 'products',
        name: 'Products',
        component: () => import('@/views/home/ProductList.vue'),
      },
      {
        path: 'products/:slug',
        name: 'ProductDetail',
        component: () => import('@/views/home/ProductDetail.vue'),
      },
      {
        path: 'cart',
        name: 'Cart',
        component: () => import('@/views/cart/CartView.vue'),
      },
      {
        path: 'seckill',
        name: 'SeckillList',
        component: () => import('@/views/seckill/SeckillList.vue'),
      },
      {
        path: 'seckill/:id',
        name: 'SeckillDetail',
        component: () => import('@/views/seckill/SeckillDetail.vue'),
      },
      {
        path: 'orders',
        name: 'OrderList',
        component: () => import('@/views/orders/OrderList.vue'),
        meta: { requiresAuth: true },
      },
      {
        path: 'orders/:orderNo',
        name: 'OrderDetail',
        component: () => import('@/views/orders/OrderDetail.vue'),
        meta: { requiresAuth: true },
      },
      {
        path: 'pay/:orderNo',
        name: 'Pay',
        component: () => import('@/views/orders/PayPage.vue'),
        meta: { requiresAuth: true },
      },
      {
        path: 'wallet',
        name: 'Wallet',
        component: () => import('@/views/user/WalletPage.vue'),
        meta: { requiresAuth: true },
      },
      {
        path: 'profile',
        name: 'Profile',
        component: () => import('@/views/user/Profile.vue'),
        meta: { requiresAuth: true },
      },
    ],
  },
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/user/Login.vue'),
  },
  {
    path: '/register',
    name: 'Register',
    component: () => import('@/views/user/Register.vue'),
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

// Navigation guard for auth.
// 必须 await 应用初始化（initAuth 用 sessionStorage 的 token 异步恢复登录态），
// 否则刷新受保护页面时内存中的 user 尚未恢复，会被误判为未登录而踢去登录页。
router.beforeEach(async (to, from, next) => {
  const userStore = useUserStore()
  await userStore.initAuth()
  if (to.meta.requiresAuth && !userStore.isLoggedIn) {
    next({ name: 'Login', query: { redirect: to.fullPath } })
  } else {
    next()
  }
})

export default router
