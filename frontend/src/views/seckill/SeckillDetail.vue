<template>
  <div class="seckill-detail-page" v-loading="loading">
    <el-breadcrumb separator="/">
      <el-breadcrumb-item :to="{ path: '/seckill' }">秒杀活动</el-breadcrumb-item>
      <el-breadcrumb-item>{{ activity?.title }}</el-breadcrumb-item>
    </el-breadcrumb>

    <div class="detail-content" v-if="activity">
      <!-- Left: Product Info -->
      <div class="detail-left">
        <div class="detail-img">
          <el-image :src="activity.product_image || '/placeholder.png'" fit="cover" />
        </div>
      </div>

      <!-- Right: Seckill Info -->
      <div class="detail-right">
        <h1>{{ activity.title }}</h1>

        <!-- Price -->
        <div class="price-area">
          <div class="price-row">
            <span class="label">秒杀价</span>
            <span class="seckill-price">¥{{ activity.seckill_price }}</span>
            <span class="original-price">¥{{ activity.original_price }}</span>
            <el-tag type="danger" size="large">省 ¥{{ savedAmount }}</el-tag>
          </div>
        </div>

        <!-- Countdown -->
        <div class="countdown-area">
          <CountdownTimer
            v-if="!isEnded"
            :target-time="isStarted ? activity.end_time : activity.start_time"
            :label="isStarted ? '距结束' : '距开始'"
            @finish="onCountdownFinish"
          />
          <el-tag v-else type="info" size="large">活动已结束</el-tag>
        </div>

        <!-- Stock Info -->
        <div class="stock-area">
          <div class="stock-info">
            <span>库存: {{ activity.available_stock }} / {{ activity.total_stock }}</span>
            <span>已售: {{ activity.sold_count || 0 }} 件</span>
            <span>限购: {{ activity.limit_per_user }} 件/人</span>
          </div>
          <el-progress
            :percentage="stockPercentage"
            :stroke-width="12"
            :color="stockColor"
            style="margin-top: 8px"
          />
        </div>

        <!-- Purchase Button -->
        <div class="action-area">
          <el-button
            type="danger"
            size="large"
            :disabled="!canPurchase"
            :loading="seckillStore.purchasing"
            class="buy-btn"
            @click="handlePurchase"
          >
            {{ buyButtonText }}
          </el-button>
        </div>

        <!-- Description -->
        <div class="desc-area" v-if="activity.description || activity.product_description">
          <h3>活动详情</h3>
          <p>{{ activity.description || activity.product_description }}</p>
        </div>
      </div>
    </div>

    <!-- 反馈框：下单成功 / 服务器错误 / 查询超时 等统一展示在页面底部。
         成功反馈不展示订单号（避免「第二次点击误显首单号」），用户去订单中心查看。 -->
    <div
      v-if="seckillStore.result"
      class="feedback-box"
      :class="feedbackType"
    >
      <div class="fb-title">{{ feedbackTitle }}</div>
      <div class="fb-msg">{{ feedbackMsg }}</div>
      <div class="fb-actions" v-if="feedbackType === 'success'">
        <el-button type="primary" @click="$router.push('/orders')">
          去订单中心查看订单
        </el-button>
      </div>
      <el-button text class="fb-close" @click="seckillStore.reset()">关闭</el-button>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useSeckillStore } from '@/stores/seckill'
import { useUserStore } from '@/stores/user'
import { now as timeNow } from '@/utils/time'
import CountdownTimer from '@/components/common/CountdownTimer.vue'
import dayjs from 'dayjs'

const route = useRoute()
const router = useRouter()
const seckillStore = useSeckillStore()
const userStore = useUserStore()

const activity = computed(() => seckillStore.currentActivity)
const loading = computed(() => seckillStore.loading)

const now = ref(timeNow())
let clockTimer = null

const isStarted = computed(() => now.value.isAfter(dayjs(activity.value?.start_time)))
const isEnded = computed(() => now.value.isAfter(dayjs(activity.value?.end_time)))

const canPurchase = computed(() => {
  if (!activity.value) return false
  return isStarted.value && !isEnded.value && activity.value.available_stock > 0
})

const buyButtonText = computed(() => {
  if (!isStarted.value) return '活动未开始'
  if (isEnded.value) return '活动已结束'
  if (activity.value?.available_stock <= 0) return '已抢光'
  if (seckillStore.purchasing) return '抢购中...'
  return '立即抢购'
})

const savedAmount = computed(() => {
  if (!activity.value) return '0'
  return (activity.value.original_price - activity.value.seckill_price).toFixed(2)
})

const stockPercentage = computed(() => {
  if (!activity.value?.total_stock) return 0
  return Math.round(((activity.value.total_stock - activity.value.available_stock) / activity.value.total_stock) * 100)
})

const stockColor = computed(() => {
  const pct = stockPercentage.value
  if (pct > 80) return '#f5222d'
  if (pct > 50) return '#fa8c16'
  return '#52c41a'
})

// 反馈框类型（决定配色）：成功 / 失败（服务器错误、限购达上限等）/ 超时 / 处理中。
const feedbackType = computed(() => {
  const status = seckillStore.result?.status
  if (status === 'completed') return 'success'
  if (status === 'failed') return 'error'
  if (status === 'timeout') return 'warning'
  if (status === 'processing') return 'info'
  return ''
})

const feedbackTitle = computed(() => {
  const status = seckillStore.result?.status
  if (status === 'completed') return '抢购成功！'
  if (status === 'failed') return '下单失败'
  if (status === 'timeout') return '查询超时'
  if (status === 'processing') return '订单创建中'
  return ''
})

// 成功反馈统一文案：不在此展示订单号（避免「第二次点击误显示首单号」的困扰），
// 用户到订单中心自行查看。
const feedbackMsg = computed(() => {
  const r = seckillStore.result
  if (!r) return ''
  if (r.status === 'completed') {
    return '订单已创建，请到订单中心查看'
  }
  return r.message || ''
})

function onCountdownFinish() {
  // Refresh activity data when countdown finishes
  seckillStore.fetchDetail(route.params.id)
}

async function handlePurchase() {
  if (!userStore.isLoggedIn) {
    ElMessage.warning('请先登录')
    router.push({ name: 'Login', query: { redirect: route.fullPath } })
    return
  }

  try {
    await ElMessageBox.confirm(
      `确认以 ¥${activity.value.seckill_price} 的价格抢购？`,
      '确认购买',
      { type: 'warning' }
    )

    // 下单结果（成功/失败/超时）统一由底部反馈框展示，这里不再单独弹 toast。
    await seckillStore.purchase(Number(route.params.id))
  } catch (err) {
    if (err !== 'cancel') {
      // 错误已由 store 写入 result 并在底部反馈框展示
    }
  }
}

onMounted(() => {
  seckillStore.fetchDetail(route.params.id)
  clockTimer = setInterval(() => {
    now.value = timeNow()
  }, 1000)
})

onUnmounted(() => {
  if (clockTimer) clearInterval(clockTimer)
  seckillStore.reset()
})
</script>

<style scoped>
.seckill-detail-page {
  padding: 20px 0;
}

.el-breadcrumb {
  margin-bottom: 20px;
}

.detail-content {
  display: flex;
  gap: 32px;
  background: #fff;
  border-radius: 12px;
  padding: 24px;
}

.detail-left {
  width: 400px;
  flex-shrink: 0;
}

.detail-img .el-image {
  width: 100%;
  border-radius: 8px;
}

.detail-right {
  flex: 1;
}

.detail-right h1 {
  font-size: 24px;
  margin-bottom: 16px;
}

.price-area {
  background: linear-gradient(135deg, #fff5f5, #fff0eb);
  padding: 20px;
  border-radius: 8px;
  margin-bottom: 20px;
}

.price-row {
  display: flex;
  align-items: baseline;
  gap: 12px;
}

.price-row .label {
  font-size: 14px;
  color: #999;
}

.seckill-price {
  font-size: 36px;
  font-weight: 700;
  color: #e6322e;
}

.original-price {
  font-size: 16px;
  color: #999;
  text-decoration: line-through;
}

.countdown-area {
  margin-bottom: 20px;
}

.stock-area {
  margin-bottom: 20px;
  padding: 16px;
  background: #fafafa;
  border-radius: 8px;
}

.stock-info {
  display: flex;
  gap: 24px;
  font-size: 14px;
  color: #666;
}

.action-area {
  margin-bottom: 24px;
}

.buy-btn {
  width: 100%;
  height: 56px;
  font-size: 20px;
  font-weight: 700;
  border-radius: 12px;
}

.desc-area {
  margin-top: 24px;
  padding-top: 24px;
  border-top: 1px solid #eee;
}

/* 反馈框：页面底部统一展示下单结果（成功 / 失败 / 超时 / 处理中） */
.feedback-box {
  margin-top: 20px;
  padding: 16px 20px;
  border-radius: 8px;
  border-left: 4px solid #999;
  background: #fafafa;
  display: flex;
  flex-direction: column;
  gap: 6px;
  position: relative;
}
.feedback-box.success {
  border-left-color: #52c41a;
  background: #f6ffed;
}
.feedback-box.error {
  border-left-color: #f5222d;
  background: #fff1f0;
}
.feedback-box.warning {
  border-left-color: #fa8c16;
  background: #fff7e6;
}
.feedback-box.info {
  border-left-color: #1890ff;
  background: #e6f7ff;
}
.fb-title {
  font-size: 16px;
  font-weight: 700;
}
.feedback-box.success .fb-title {
  color: #389e0d;
}
.feedback-box.error .fb-title {
  color: #cf1322;
}
.feedback-box.warning .fb-title {
  color: #d46b08;
}
.feedback-box.info .fb-title {
  color: #096dd9;
}
.fb-msg {
  font-size: 14px;
  color: #555;
}
.fb-actions {
  margin-top: 4px;
}
.fb-close {
  position: absolute;
  top: 10px;
  right: 10px;
}

.desc-area h3 {
  font-size: 16px;
  margin-bottom: 12px;
}

.desc-area p {
  color: #666;
  line-height: 1.8;
}
</style>
