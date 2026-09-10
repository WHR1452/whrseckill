<template>
  <div class="order-list-page">
    <h1>我的订单</h1>

    <!-- Status Filter -->
    <el-tabs v-model="statusFilter" @tab-change="fetchOrders">
      <el-tab-pane name="">
        <template #label>全部 ({{ counts.all }})</template>
      </el-tab-pane>
      <el-tab-pane name="pending">
        <template #label>待支付 ({{ counts.pending }})</template>
      </el-tab-pane>
      <el-tab-pane name="paid">
        <template #label>已支付 ({{ counts.paid }})</template>
      </el-tab-pane>
      <el-tab-pane name="cancelled">
        <template #label>已取消 ({{ counts.cancelled }})</template>
      </el-tab-pane>
    </el-tabs>

    <!-- Order List -->
    <div class="order-list">
      <div class="order-item" v-for="order in orders" :key="order.id">
        <div class="order-header">
          <span class="order-no">订单号: {{ order.order_no }}</span>
          <el-tag :type="order.order_type === 'seckill' ? 'danger' : 'info'" size="small" effect="plain">
            {{ order.order_type_display }}
          </el-tag>
          <span class="order-time">{{ order.created_at }}</span>
          <el-tag :type="statusTagType(order.status)" size="small">
            {{ statusText(order.status) }}
          </el-tag>
        </div>

        <div class="order-body" @click="$router.push(`/orders/${order.order_no}`)">
          <el-image :src="order.product_image || '/placeholder.png'" fit="cover" class="order-img" />
          <div class="order-info">
            <h3>{{ order.product_name }}</h3>
            <p class="order-activity">{{ order.activity_title }}</p>
          </div>
          <div class="order-price">
            <span class="amount">¥{{ order.total_amount }}</span>
            <span class="qty">x{{ order.quantity }}</span>
          </div>
        </div>

        <div class="order-actions">
          <el-button
            v-if="order.status === 'pending'"
            type="danger"
            size="small"
            @click.stop="handlePay(order.order_no)"
          >
            立即支付
          </el-button>
          <el-button
            v-if="order.status === 'pending'"
            size="small"
            @click.stop="handleCancel(order.order_no)"
          >
            取消订单
          </el-button>
          <el-button
            size="small"
            @click="$router.push(`/orders/${order.order_no}`)"
          >
            查看详情
          </el-button>
        </div>
      </div>
    </div>

    <el-empty v-if="!orders.length && !loading" description="暂无订单" />
  </div>
</template>

<script setup>
import { ref, onMounted, onActivated } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getOrders, cancelOrder, getOrderCounts } from '@/api/auth'

// 组件名，供 App.vue 的 <keep-alive :include="['OrderList']"> 命中缓存
defineOptions({ name: 'OrderList' })

const router = useRouter()

const orders = ref([])
const statusFilter = ref('')
const loading = ref(false)
// 各状态订单总数（用于 tab 徽标），键与 tab 的 name 一致。
const counts = ref({ all: 0, pending: 0, paid: 0, cancelled: 0 })

function statusText(status) {
  const map = {
    pending: '待支付',
    paid: '已支付',
    cancelled_timeout: '超时取消',
    cancelled_user: '用户取消',
    refunded: '已退款',
  }
  return map[status] || status
}

function statusTagType(status) {
  const map = {
    pending: 'warning',
    paid: 'success',
    cancelled_timeout: 'info',
    cancelled_user: 'info',
    refunded: 'danger',
  }
  return map[status] || 'info'
}

async function fetchOrders() {
  loading.value = true
  try {
    const params = {}
    if (statusFilter.value) params.status = statusFilter.value
    const res = await getOrders(params)
    // 响应统一包裹为 { code, message, data: { results, ... } }，须读 data 内层。
    const orderPayload = res.data?.data ?? res.data
    orders.value = orderPayload?.results ?? (Array.isArray(orderPayload) ? orderPayload : [])
  } finally {
    loading.value = false
  }
  // 列表刷新后同步刷新各 tab 总数（非阻塞，失败不影响列表展示）。
  fetchCounts()
}

async function fetchCounts() {
  try {
    const res = await getOrderCounts()
    if (res.data) counts.value = res.data
  } catch (e) {
    /* 计数失败不影响列表展示 */
  }
}

async function handlePay(orderNo) {
  router.push(`/pay/${orderNo}`)
}

async function handleCancel(orderNo) {
  try {
    await ElMessageBox.confirm('确认取消此订单？', '取消确认', { type: 'warning' })
    await cancelOrder(orderNo)
    ElMessage.success('订单已取消')
    fetchOrders()
  } catch (err) {
    if (err !== 'cancel') { /* handled by interceptor */ }
  }
}

onMounted(fetchOrders)
// 订单列表被 <keep-alive> 缓存：从支付页返回时需重新拉取，保证总数与列表最新。
onActivated(fetchOrders)
</script>

<style scoped>
.order-list-page h1 {
  font-size: 24px;
  margin-bottom: 20px;
}

.order-item {
  background: #fff;
  border-radius: 12px;
  padding: 16px;
  margin-bottom: 12px;
}

.order-header {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-bottom: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid #f0f0f0;
}

.order-no {
  font-size: 13px;
  color: #999;
  font-family: monospace;
}

.order-time {
  font-size: 13px;
  color: #999;
  margin-right: auto;
}

.order-body {
  display: flex;
  align-items: center;
  gap: 16px;
  cursor: pointer;
  padding: 8px 0;
}

.order-body:hover {
  background: #fafafa;
}

.order-img {
  width: 80px;
  height: 80px;
  border-radius: 8px;
  flex-shrink: 0;
}

.order-info {
  flex: 1;
}

.order-info h3 {
  font-size: 15px;
  margin-bottom: 4px;
}

.order-activity {
  font-size: 13px;
  color: #999;
}

.order-price {
  text-align: right;
}

.amount {
  font-size: 18px;
  font-weight: 700;
  color: #e6322e;
  display: block;
}

.qty {
  font-size: 13px;
  color: #999;
}

.order-actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid #f0f0f0;
}
</style>
