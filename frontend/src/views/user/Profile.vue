<template>
  <div class="profile-page">
    <h1>个人中心</h1>

    <el-row :gutter="24">
      <!-- User Info Card -->
      <el-col :span="10" :offset="7">
        <div class="user-card">
          <el-avatar :size="80" :src="userStore.user?.avatar">
            {{ userStore.user?.username?.charAt(0)?.toUpperCase() }}
          </el-avatar>
          <h2>{{ userStore.user?.username }}</h2>
          <p class="email">{{ userStore.user?.email || '未设置邮箱' }}</p>
          <div class="stats">
            <div class="stat-item">
              <span class="stat-value">¥{{ userStore.user?.balance || 0 }}</span>
              <span class="stat-label">账户余额</span>
            </div>
            <div class="stat-item">
              <span class="stat-value">{{ userStore.user?.seckill_count || 0 }}</span>
              <span class="stat-label">秒杀成功</span>
            </div>
            <div class="stat-item">
              <span class="stat-value">{{ formatDate(userStore.user?.date_joined) }}</span>
              <span class="stat-label">注册时间</span>
            </div>
          </div>
        </div>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { useUserStore } from '@/stores/user'
import dayjs from 'dayjs'

const userStore = useUserStore()

function formatDate(d) {
  return d ? dayjs(d).format('YYYY-MM-DD') : '-'
}
</script>

<style scoped>
.profile-page h1 {
  font-size: 24px;
  margin-bottom: 24px;
}

.user-card {
  background: #fff;
  border-radius: 12px;
  padding: 32px;
  text-align: center;
}

.user-card h2 {
  margin-top: 16px;
  font-size: 20px;
}

.email {
  color: #999;
  font-size: 14px;
  margin-top: 4px;
}

.stats {
  display: flex;
  justify-content: center;
  gap: 32px;
  margin-top: 24px;
  padding-top: 24px;
  border-top: 1px solid #f0f0f0;
}

.stat-item {
  text-align: center;
}

.stat-value {
  display: block;
  font-size: 24px;
  font-weight: 700;
  color: #e6322e;
}

.stat-label {
  font-size: 13px;
  color: #999;
}
</style>
