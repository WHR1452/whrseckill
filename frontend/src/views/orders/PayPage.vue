<template>
  <div class="pay-page" v-loading="loading">
    <el-breadcrumb separator="/">
      <el-breadcrumb-item :to="{ path: '/orders' }">我的订单</el-breadcrumb-item>
      <el-breadcrumb-item>支付</el-breadcrumb-item>
    </el-breadcrumb>

    <el-alert
      v-if="loadError"
      type="error"
      :closable="false"
      show-icon
      :title="loadError"
      class="load-error"
    />

    <div v-if="order" class="pay-card">
      <!-- Order summary -->
      <section class="block">
        <h3 class="block-title">订单信息</h3>
        <div class="product-row">
          <el-image :src="order.product_image || '/placeholder.png'" fit="cover" class="product-img" />
          <div class="product-meta">
            <h4>{{ order.product_name }}</h4>
            <p class="order-activity">{{ order.activity_title || '普通购买' }}</p>
          </div>
          <div class="product-amount">
            <span class="amount">¥{{ order.total_amount }}</span>
            <span class="qty">x{{ order.quantity }}</span>
          </div>
        </div>
        <div class="amount-line">
          <span>应付金额</span>
          <span class="pay-amount">¥{{ order.total_amount }}</span>
        </div>
      </section>

      <!-- Payment methods -->
      <section class="block">
        <h3 class="block-title">支付方式</h3>
        <el-radio-group v-model="selectedMethod" class="method-group">
          <div
            v-for="m in methods"
            :key="m.method"
            class="method-item"
            :class="{ disabled: !m.enabled }"
          >
            <el-radio :value="m.method" :disabled="!m.enabled">
              <span class="method-name">{{ m.name }}</span>
              <span class="method-desc">{{ m.description }}</span>
              <el-tag v-if="!m.enabled" size="small" type="info" effect="plain">暂不支持</el-tag>
            </el-radio>
          </div>
        </el-radio-group>

        <!-- Wallet balance -->
        <div class="balance-line">
          <span>平台资金余额</span>
          <span class="balance" :class="{ insufficient: insufficient }">¥{{ balance }}</span>
        </div>
        <el-alert
          v-if="insufficient"
          type="warning"
          :closable="false"
          show-icon
          class="insufficient-tip"
        >
          账户余额不足，请先
          <router-link to="/wallet" class="recharge-link">充值</router-link>
          后再支付。
        </el-alert>
      </section>

      <!-- Actions -->
      <div class="actions">
        <el-button @click="router.back()">返回</el-button>
        <el-button
          type="danger"
          size="large"
          :loading="paying"
          :disabled="insufficient || !selectedMethod"
          @click="handlePay"
        >
          立即支付 ¥{{ order.total_amount }}
        </el-button>
      </div>
    </div>

    <el-empty v-else-if="!loading && !loadError" description="订单不存在" />
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { getOrderDetail, getPaymentMethods, payOrder } from '@/api/auth'
import { useUserStore } from '@/stores/user'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const order = ref(null)
const methods = ref([])
const selectedMethod = ref('balance')
const loading = ref(false)
const paying = ref(false)
const loadError = ref('')

const balance = computed(() => userStore.user?.balance ?? 0)
const insufficient = computed(
  () => order.value && Number(balance.value) < Number(order.value.total_amount)
)

async function fetchData() {
  loading.value = true
  loadError.value = ''
  try {
    const [orderRes, methodRes] = await Promise.all([
      getOrderDetail(route.params.orderNo),
      getPaymentMethods(),
    ])
    order.value = orderRes.data?.data ?? orderRes.data
    methods.value = methodRes.data || []
    await userStore.fetchProfile()
  } catch (err) {
    // 接口失败时给出明确提示，而不是停留在空白页
    loadError.value = '订单或支付方式加载失败，请返回订单列表重试'
  } finally {
    loading.value = false
  }
}

async function handlePay() {
  if (insufficient.value) {
    ElMessage.warning('账户余额不足，请先充值')
    return
  }
  paying.value = true
  try {
    await payOrder(route.params.orderNo, { method: selectedMethod.value })
    ElMessage.success('支付成功')
    await userStore.fetchProfile()
    router.replace(`/orders/${route.params.orderNo}`)
  } finally {
    paying.value = false
  }
}

onMounted(fetchData)
</script>

<style scoped>
.pay-page {
  padding: 20px 0;
}
.el-breadcrumb {
  margin-bottom: 20px;
}
.load-error {
  max-width: 720px;
  margin: 0 auto 20px;
}
.pay-card {
  background: #fff;
  border-radius: 12px;
  padding: 28px;
  max-width: 720px;
  margin: 0 auto;
}
.block {
  padding-bottom: 20px;
  margin-bottom: 20px;
  border-bottom: 1px solid #f0f0f0;
}
.block-title {
  font-size: 16px;
  margin-bottom: 16px;
}
.product-row {
  display: flex;
  align-items: center;
  gap: 16px;
}
.product-img {
  width: 72px;
  height: 72px;
  border-radius: 8px;
  flex-shrink: 0;
}
.product-meta {
  flex: 1;
}
.product-meta h4 {
  font-size: 15px;
  margin-bottom: 4px;
}
.product-activity {
  font-size: 13px;
  color: #999;
}
.product-amount {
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
.amount-line {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 16px;
  font-size: 14px;
}
.pay-amount {
  font-size: 22px;
  font-weight: 700;
  color: #e6322e;
}
.method-group {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.method-item {
  border: 1px solid #eee;
  border-radius: 8px;
  padding: 12px 16px;
}
.method-item.disabled {
  opacity: 0.6;
  background: #fafafa;
}
.method-name {
  font-weight: 600;
  margin-right: 10px;
}
.method-desc {
  font-size: 13px;
  color: #999;
}
.balance-line {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 16px;
  font-size: 14px;
}
.balance {
  font-size: 16px;
  font-weight: 700;
  color: #52c41a;
}
.balance.insufficient {
  color: #f5222d;
}
.insufficient-tip {
  margin-top: 12px;
}
.recharge-link {
  color: #e6322e;
  font-weight: 600;
}
.actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
}
</style>
