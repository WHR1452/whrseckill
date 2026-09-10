<template>
  <div class="app-layout">
    <!-- Header -->
    <header class="header">
      <div class="header-inner">
        <router-link to="/" class="logo">
          <el-icon><Shop /></el-icon>
          <span>WHR秒杀</span>
        </router-link>

        <nav class="nav">
          <router-link to="/" class="nav-link">首页</router-link>
          <router-link to="/products" class="nav-link">商品</router-link>
          <router-link to="/seckill" class="nav-link">秒杀</router-link>
          <router-link to="/orders" class="nav-link" v-if="userStore.isLoggedIn">我的订单</router-link>
          <router-link to="/wallet" class="nav-link" v-if="userStore.isLoggedIn">我的钱包</router-link>
        </nav>

        <div class="header-right">
          <!-- 购物车入口：匿名/登录均可见，角标显示总件数 -->
          <router-link to="/cart" class="cart-entry" @click.stop>
            <el-badge :value="cartStore.count" :hidden="cartStore.count === 0" :max="99">
              <el-icon :size="20"><ShoppingCart /></el-icon>
            </el-badge>
          </router-link>

          <template v-if="userStore.isLoggedIn">
            <el-dropdown trigger="click">
              <span class="user-info">
                <el-icon><User /></el-icon>
                {{ userStore.user?.username }}
              </span>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item @click="$router.push('/profile')">个人中心</el-dropdown-item>
                  <el-dropdown-item @click="$router.push('/orders')">我的订单</el-dropdown-item>
                  <el-dropdown-item divided @click="handleLogout">退出登录</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </template>
          <template v-else>
            <el-button type="primary" size="small" @click="$router.push('/login')">登录</el-button>
            <el-button size="small" @click="$router.push('/register')">注册</el-button>
          </template>
        </div>
      </div>
    </header>

    <!-- Main Content -->
    <main class="main-content">
      <router-view />
    </main>

    <!-- Footer -->
    <footer class="footer">
      <div class="footer-inner">
        <p>WHR秒杀 - 电商秒杀平台 | Django + Redis + Celery + Vue3</p>
      </div>
    </footer>
  </div>
</template>

<script setup>
import { onMounted } from 'vue'
import { Shop, User, ShoppingCart } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { useCartStore } from '@/stores/cart'
import { useRouter } from 'vue-router'

const userStore = useUserStore()
const cartStore = useCartStore()
const router = useRouter()

// 顶部挂载即拉取购物车，刷新角标（匿名按 X-Guest-Token 定位，登录按用户定位）。
onMounted(() => {
  cartStore.fetchCart()
})

function handleLogout() {
  userStore.logout()
  router.push('/')
}
</script>

<style scoped>
.app-layout {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

.header {
  background: #fff;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.06);
  position: sticky;
  top: 0;
  z-index: 100;
}

.header-inner {
  max-width: 1200px;
  margin: 0 auto;
  padding: 0 20px;
  height: 60px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.logo {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 20px;
  font-weight: 700;
  color: #e6322e;
}

.nav {
  display: flex;
  gap: 32px;
}

.nav-link {
  font-size: 15px;
  color: #666;
  transition: color 0.2s;
  padding: 4px 0;
}

.nav-link:hover,
.nav-link.router-link-active {
  color: #e6322e;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 12px;
}

.cart-entry {
  display: flex;
  align-items: center;
  color: #333;
  padding: 0 4px;
}
.cart-entry:hover {
  color: #e6322e;
}

.user-info {
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  font-size: 14px;
  color: #333;
}

.main-content {
  flex: 1;
  max-width: 1200px;
  margin: 0 auto;
  padding: 20px;
  width: 100%;
}

.footer {
  background: #333;
  color: #999;
  padding: 20px 0;
  text-align: center;
  font-size: 13px;
}
</style>
