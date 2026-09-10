<template>
  <div class="product-detail-page" v-loading="loading">
    <el-breadcrumb separator="/">
      <el-breadcrumb-item :to="{ path: '/products' }">商品列表</el-breadcrumb-item>
      <el-breadcrumb-item>{{ product?.name }}</el-breadcrumb-item>
    </el-breadcrumb>

    <div class="detail-content" v-if="product">
      <div class="detail-img">
        <el-image :src="product.image || '/placeholder.png'" fit="cover" />
      </div>

      <div class="detail-info">
        <h1>{{ product.name }}</h1>

        <!-- Price area: normal price, or seckill discount price when active -->
        <div class="price-area">
          <template v-if="activeSeckill">
            <span class="price seckill">{{ activeSeckill.seckill_price }}</span>
            <span class="price-origin">¥{{ product.original_price }}</span>
            <el-tag type="danger" size="small" effect="dark">秒杀价</el-tag>
          </template>
          <template v-else>
            <span class="price">¥{{ product.original_price }}</span>
          </template>
        </div>

        <el-descriptions :column="1" border>
          <el-descriptions-item label="分类">{{ product.category_name || '未分类' }}</el-descriptions-item>
          <el-descriptions-item label="库存">{{ product.stock }} 件</el-descriptions-item>
          <el-descriptions-item label="销量">{{ product.sales_count }}</el-descriptions-item>
          <el-descriptions-item label="上架时间">{{ product.created_at }}</el-descriptions-item>
        </el-descriptions>

        <div class="description">
          <h3>商品描述</h3>
          <p>{{ product.description || '暂无描述' }}</p>
        </div>

        <!-- Normal purchase: available at any time, at original price -->
        <div class="buy-bar">
          <span class="buy-label">购买数量</span>
          <el-input-number v-model="quantity" :min="1" :max="Math.max(product.stock, 1)" :disabled="product.stock <= 0" size="small" />
          <el-button
            type="primary"
            size="large"
            :disabled="product.stock <= 0"
            :loading="buying"
            @click="buyNormal"
          >
            {{ product.stock > 0 ? '立即购买' : '已售罄' }}
          </el-button>
          <el-button
            type="default"
            size="large"
            :disabled="product.stock <= 0"
            @click="addToCart"
          >
            加入购物车
          </el-button>
          <span class="buy-hint" v-if="activeSeckill">秒杀进行中，可点击下方活动以折扣价抢购</span>
        </div>

        <!-- Seckill purchase entry (discount state) -->
        <div class="seckill-entry">
          <h3>秒杀活动</h3>
          <template v-if="seckillActivities.length">
            <div v-for="a in seckillActivities" :key="a.id" class="seckill-card">
              <div class="seckill-info">
                <span class="seckill-price">¥{{ a.seckill_price }}</span>
                <span class="seckill-time">{{ formatTime(a.start_time) }} - {{ formatTime(a.end_time) }}</span>
                <el-tag :type="a.status === 'in_progress' ? 'danger' : 'warning'" size="small">
                  {{ a.status === 'in_progress' ? '抢购中' : '即将开始' }}
                </el-tag>
                <span class="seckill-stock">剩余 {{ a.available_stock }} 件 / 限购 {{ a.limit_per_user }} 件</span>
              </div>
              <el-button type="danger" size="large" :disabled="a.status !== 'in_progress'" @click="goSeckill(a.id)">
                {{ a.status === 'in_progress' ? '立即秒杀' : '未开始' }}
              </el-button>
            </div>
          </template>
          <el-empty v-else description="该商品暂无秒杀活动，可按原价直接购买" :image-size="60" />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { getProductDetail, createNormalOrder } from '@/api/auth'
import { useCartStore } from '@/stores/cart'
import dayjs from 'dayjs'

const route = useRoute()
const router = useRouter()
const cartStore = useCartStore()
const product = ref(null)
const loading = ref(false)
const buying = ref(false)
const quantity = ref(1)

// 幂等键：对整个商品详情页实例稳定生成一次，buyNormal 多次点击（含卡顿重试）
// 复用同一 key，后端据此保证「一次购买意图 -> 至多一个订单」。离开页面再回来会生成新 key。
function genIdemKey() {
  if (typeof crypto !== 'undefined' && crypto.randomUUID) return crypto.randomUUID()
  return `o_${Date.now()}_${Math.random().toString(16).slice(2)}`
}
const idemKey = ref(genIdemKey())

const seckillActivities = computed(() => product.value?.seckill_activities || [])
// The currently running seckill (if any) -> discount price shown as the main price.
const activeSeckill = computed(
  () => seckillActivities.value.find((a) => a.status === 'in_progress') || null
)

function formatTime(t) {
  return dayjs(t).format('MM-DD HH:mm')
}

function goSeckill(id) {
  router.push(`/seckill/${id}`)
}

async function buyNormal() {
  if (!product.value) return
  if (product.value.stock <= 0) {
    ElMessage.warning('商品已售罄')
    return
  }
  if (quantity.value > product.value.stock) {
    ElMessage.warning('购买数量超过库存')
    return
  }
  buying.value = true
  try {
    const res = await createNormalOrder({
      product_id: product.value.id,
      quantity: quantity.value,
      idempotency_key: idemKey.value, // 幂等键：重试复用同一值（与后端统一字段名）
    })
    ElMessage.success('下单成功，请完成支付')
    router.push(`/orders/${res.data.order_no}`)
  } catch {
    // error toast handled by interceptor
  } finally {
    buying.value = false
  }
}

onMounted(async () => {
  loading.value = true
  try {
    const res = await getProductDetail(route.params.slug)
    product.value = res.data
  } finally {
    loading.value = false
  }
})

// 加入购物车：匿名也可（cart store 会确保访客令牌并随请求带上 X-Guest-Token）
async function addToCart() {
  if (!product.value || product.value.stock <= 0) return
  try {
    await cartStore.addItem(product.value.id, quantity.value)
  } catch {
    // 错误提示由拦截器统一处理
  }
}
</script>

<style scoped>
.product-detail-page {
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

.detail-img {
  width: 400px;
  flex-shrink: 0;
}

.detail-img .el-image {
  width: 100%;
  border-radius: 8px;
}

.detail-info {
  flex: 1;
}

.detail-info h1 {
  font-size: 24px;
  margin-bottom: 16px;
}

.price-area {
  margin-bottom: 20px;
  padding: 16px;
  background: #fff5f5;
  border-radius: 8px;
  display: flex;
  align-items: baseline;
  gap: 12px;
}

.price {
  font-size: 32px;
  font-weight: 700;
  color: #e6322e;
}

.price.seckill {
  color: #e6322e;
}

.price-origin {
  font-size: 16px;
  color: #999;
  text-decoration: line-through;
}

.description {
  margin-top: 24px;
}

.description h3 {
  font-size: 16px;
  margin-bottom: 12px;
}

.description p {
  color: #666;
  line-height: 1.8;
}

.buy-bar {
  margin-top: 24px;
  padding: 16px;
  background: #f7f9fc;
  border-radius: 8px;
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.buy-label {
  font-size: 14px;
  color: #333;
}

.buy-hint {
  font-size: 12px;
  color: #999;
}

.seckill-entry {
  margin-top: 24px;
  padding-top: 24px;
  border-top: 1px solid #eee;
}

.seckill-entry h3 {
  font-size: 16px;
  margin-bottom: 16px;
}

.seckill-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px;
  background: linear-gradient(135deg, #fff5f5, #fff0eb);
  border-radius: 8px;
  margin-bottom: 12px;
}

.seckill-info {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.seckill-price {
  font-size: 24px;
  font-weight: 700;
  color: #e6322e;
}

.seckill-time {
  font-size: 13px;
  color: #999;
}

.seckill-stock {
  font-size: 13px;
  color: #666;
}
</style>
