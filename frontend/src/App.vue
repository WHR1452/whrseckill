<template>
  <el-config-provider :locale="zhCn">
    <!--
      路由级缓存（双重保障之一）：对高频只读列表组件做 <keep-alive> 缓存，
      组件实例与已拉取数据常驻内存，返回列表页不再重新请求后端，
      与后端视图级缓存（product:list / seckill:list）形成前后端双重保障。
      include 必须与被缓存组件的 defineOptions({ name }) 完全一致。
    -->
    <router-view v-slot="{ Component }">
      <keep-alive :include="['ProductList', 'SeckillList', 'OrderList']">
        <component :is="Component" />
      </keep-alive>
    </router-view>
  </el-config-provider>
</template>

<script setup>
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()

// Try to restore login state on app init
userStore.initAuth()
</script>

<style>
* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}

body {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
  background-color: #f5f5f5;
  color: #333;
}

a {
  text-decoration: none;
  color: inherit;
}
</style>
