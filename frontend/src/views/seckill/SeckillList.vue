<template>
  <div class="seckill-list-page">
    <h1>秒杀活动</h1>

    <!-- Filter Tabs -->
    <el-tabs v-model="filter" @tab-change="fetchActivities">
      <el-tab-pane label="进行中" name="ongoing" />
      <el-tab-pane label="即将开始" name="upcoming" />
    </el-tabs>

    <!-- Activity List -->
    <el-row :gutter="16">
      <el-col :span="6" v-for="item in activities" :key="item.id">
        <div class="activity-card" @click="$router.push(`/seckill/${item.id}`)">
          <div class="card-img">
            <el-image :src="item.product_image || '/placeholder.png'" fit="cover" />
            <div class="status-tag" :class="statusClass(item)">
              {{ statusText(item) }}
            </div>
          </div>
          <div class="card-info">
            <h3>{{ item.title }}</h3>
            <div class="price-row">
              <span class="seckill-price">¥{{ item.seckill_price }}</span>
              <span class="original-price">¥{{ item.original_price }}</span>
              <el-tag type="danger" size="small">{{ item.discount }}% OFF</el-tag>
            </div>
            <div class="time-row">
              <el-icon><Clock /></el-icon>
              {{ formatTime(item.start_time) }} - {{ formatTime(item.end_time) }}
            </div>
            <div class="stock-bar">
              <el-progress
                :percentage="stockPercentage(item)"
                :stroke-width="8"
                :color="stockColor(item)"
              />
              <span class="stock-text">
                剩余 {{ item.available_stock }} / {{ item.total_stock }}
              </span>
            </div>
          </div>
        </div>
      </el-col>
    </el-row>

    <el-empty v-if="!activities.length && !loading" description="暂无秒杀活动" />
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { Clock } from '@element-plus/icons-vue'
import { getSeckillList } from '@/api/auth'
import dayjs from 'dayjs'

// 组件名，供 App.vue 的 <keep-alive :include="['SeckillList']"> 命中缓存
defineOptions({ name: 'SeckillList' })

const activities = ref([])
const filter = ref('ongoing')
const loading = ref(false)

function formatTime(t) {
  return dayjs(t).format('MM/DD HH:mm')
}

function stockPercentage(item) {
  if (!item.total_stock) return 0
  return Math.round(((item.total_stock - item.available_stock) / item.total_stock) * 100)
}

function stockColor(item) {
  const pct = stockPercentage(item)
  if (pct > 80) return '#f5222d'
  if (pct > 50) return '#fa8c16'
  return '#52c41a'
}

// 状态标签：以后端返回的 status 字段为准（IN_PROGRESS=进行中，PUBLISHED=已发布）。
// 仅 PUBLISHED 且已到开始时间（Beat 尚未切 IN_PROGRESS 的过渡窗口，或本地未跑 Beat）
// 也视为可抢购，避免进行中活动被误标为「即将开始」。
function statusText(item) {
  if (item.status === 'in_progress') return '抢购中'
  if (item.status === 'ended') return '已结束'
  const now = Date.now()
  const start = new Date(item.start_time).getTime()
  return now < start ? '即将开始' : '抢购中'
}

function statusClass(item) {
  const text = statusText(item)
  if (text === '抢购中') return 'active'
  if (text === '已结束') return 'ended'
  return 'upcoming'
}

async function fetchActivities() {
  loading.value = true
  try {
    const params = { filter: filter.value }
    const res = await getSeckillList(params)
    // 响应统一包裹为 { code, message, data: { results, ... } }，须读 data 内层。
    const slPayload = res.data?.data ?? res.data
    activities.value = slPayload?.results ?? (Array.isArray(slPayload) ? slPayload : [])
  } finally {
    loading.value = false
  }
}

onMounted(fetchActivities)
</script>

<style scoped>
.seckill-list-page h1 {
  font-size: 24px;
  margin-bottom: 20px;
}

.activity-card {
  background: #fff;
  border-radius: 12px;
  overflow: hidden;
  cursor: pointer;
  transition: transform 0.2s, box-shadow 0.2s;
  margin-bottom: 16px;
}

.activity-card:hover {
  transform: translateY(-4px);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.12);
}

.card-img {
  position: relative;
  height: 200px;
}

.card-img .el-image {
  width: 100%;
  height: 100%;
}

.status-tag {
  position: absolute;
  top: 8px;
  left: 8px;
  padding: 4px 12px;
  border-radius: 20px;
  font-size: 12px;
  font-weight: 700;
  color: #fff;
}

.status-tag.active {
  background: linear-gradient(135deg, #e6322e, #ff6b35);
}

.status-tag.upcoming {
  background: linear-gradient(135deg, #1890ff, #69c0ff);
}

.status-tag.ended {
  background: linear-gradient(135deg, #bfbfbf, #d9d9d9);
}

.card-info {
  padding: 12px;
}

.card-info h3 {
  font-size: 15px;
  margin-bottom: 8px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.price-row {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 8px;
}

.seckill-price {
  font-size: 22px;
  font-weight: 700;
  color: #e6322e;
}

.original-price {
  font-size: 13px;
  color: #999;
  text-decoration: line-through;
}

.time-row {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: #999;
  margin-bottom: 8px;
}

.stock-bar {
  margin-top: 4px;
}

.stock-text {
  font-size: 12px;
  color: #999;
  display: block;
  margin-top: 4px;
}
</style>
