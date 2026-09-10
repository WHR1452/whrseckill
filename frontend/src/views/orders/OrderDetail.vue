<template>
  <div class="order-detail-page" v-loading="loading">
    <el-breadcrumb separator="/">
      <el-breadcrumb-item :to="{ path: '/orders' }">我的订单</el-breadcrumb-item>
      <el-breadcrumb-item>{{ order?.order_no }}</el-breadcrumb-item>
    </el-breadcrumb>

    <div class="detail-card" v-if="order">
      <!-- Status -->
      <div class="status-section">
        <el-icon :size="48" :color="statusColor">
          <component :is="statusIcon" />
        </el-icon>
        <div>
          <h2>{{ statusText(order.status) }}</h2>
          <p class="order-no">{{ order.order_no }}</p>
        </div>
      </div>

      <!-- Order Info -->
      <el-descriptions :column="2" border>
        <el-descriptions-item label="订单类型">
          <el-tag :type="order.order_type === 'seckill' ? 'danger' : 'info'" size="small">
            {{ order.order_type_display }}
          </el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="商品名称">{{ order.product_name }}</el-descriptions-item>
        <el-descriptions-item label="秒杀活动">{{ order.activity_title || '—' }}</el-descriptions-item>
        <el-descriptions-item label="成交单价">¥{{ order.unit_price }}</el-descriptions-item>
        <el-descriptions-item label="数量">{{ order.quantity }}</el-descriptions-item>
        <el-descriptions-item label="订单金额">
          <span style="color: #e6322e; font-weight: 700; font-size: 18px">¥{{ order.total_amount }}</span>
        </el-descriptions-item>
        <el-descriptions-item label="订单状态">
          <el-tag :type="statusTagType(order.status)">{{ statusText(order.status) }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="创建时间">{{ order.created_at }}</el-descriptions-item>
        <el-descriptions-item label="支付时间">{{ order.paid_at || '未支付' }}</el-descriptions-item>
      </el-descriptions>

      <!-- Actions -->
      <div class="actions" v-if="order.status === 'pending'">
        <el-button type="danger" size="large" @click="handlePay">立即支付</el-button>
        <el-button size="large" @click="handleCancel">取消订单</el-button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Clock, CircleCheck, CircleClose, RefreshLeft, InfoFilled } from '@element-plus/icons-vue'
import { getOrderDetail, cancelOrder } from '@/api/auth'

const route = useRoute()
const router = useRouter()
const order = ref(null)
const loading = ref(false)

const statusColor = computed(() => {
  const map = { pending: '#faad14', paid: '#52c41a', cancelled_timeout: '#999', cancelled_user: '#999', refunded: '#f5222d' }
  return map[order.value?.status] || '#999'
})

const statusIcon = computed(() => {
  const map = { pending: Clock, paid: CircleCheck, cancelled_timeout: CircleClose, cancelled_user: CircleClose, refunded: RefreshLeft }
  return map[order.value?.status] || InfoFilled
})

function statusText(status) {
  const map = { pending: '待支付', paid: '已支付', cancelled_timeout: '超时取消', cancelled_user: '用户取消', refunded: '已退款' }
  return map[status] || status
}

function statusTagType(status) {
  const map = { pending: 'warning', paid: 'success', cancelled_timeout: 'info', cancelled_user: 'info', refunded: 'danger' }
  return map[status] || 'info'
}

async function fetchOrder() {
  loading.value = true
  try {
    const res = await getOrderDetail(route.params.orderNo)
    // Tolerant of both wrapped ({code,message,data}) and bare object responses.
    order.value = res.data?.data ?? res.data
  } finally {
    loading.value = false
  }
}

async function handlePay() {
  router.push(`/pay/${route.params.orderNo}`)
}

async function handleCancel() {
  try {
    await ElMessageBox.confirm('确认取消此订单？', { type: 'warning' })
    await cancelOrder(route.params.orderNo)
    ElMessage.success('订单已取消')
    fetchOrder()
  } catch (err) {
    if (err !== 'cancel') { /* handled */ }
  }
}

onMounted(fetchOrder)
</script>

<style scoped>
.order-detail-page {
  padding: 20px 0;
}

.el-breadcrumb {
  margin-bottom: 20px;
}

.detail-card {
  background: #fff;
  border-radius: 12px;
  padding: 32px;
}

.status-section {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-bottom: 24px;
  padding-bottom: 24px;
  border-bottom: 1px solid #f0f0f0;
}

.status-section h2 {
  font-size: 20px;
  margin-bottom: 4px;
}

.order-no {
  font-size: 13px;
  color: #999;
  font-family: monospace;
}

.actions {
  display: flex;
  gap: 12px;
  justify-content: center;
  margin-top: 32px;
  padding-top: 24px;
  border-top: 1px solid #f0f0f0;
}
</style>
