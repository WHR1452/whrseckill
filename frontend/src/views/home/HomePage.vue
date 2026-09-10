<template>
  <div class="home-page">
    <!-- Hot Seckill Activities -->
    <section class="section">
      <div class="section-header">
        <h2>热门秒杀</h2>
        <router-link to="/seckill" class="view-all">查看全部 →</router-link>
      </div>
      <el-row :gutter="16">
        <el-col :span="6" v-for="item in hotActivities" :key="item.id">
          <div class="activity-card" @click="$router.push(`/seckill/${item.id}`)">
            <div class="card-img">
              <el-image :src="item.product_image || '/placeholder.png'" fit="cover" />
              <div class="discount-tag" v-if="item.discount">{{ item.discount }}% OFF</div>
            </div>
            <div class="card-info">
              <h3 class="card-title">{{ item.product_name }}</h3>
              <div class="card-price">
                <span class="seckill-price">¥{{ item.seckill_price }}</span>
                <span class="original-price">¥{{ item.original_price }}</span>
              </div>
              <div class="card-stock">
                <el-progress
                  :percentage="stockPercentage(item)"
                  :stroke-width="6"
                  :color="stockColor(item)"
                />
                <span class="stock-text">
                  已抢 {{ item.total_stock - item.available_stock }} 件
                </span>
              </div>
            </div>
          </div>
        </el-col>
      </el-row>
      <el-empty v-if="!hotActivities.length && !loading" description="暂无秒杀活动" />
    </section>

    <!-- Latest Products -->
    <section class="section">
      <div class="section-header">
        <h2>精选商品</h2>
        <router-link to="/products" class="view-all">查看全部 →</router-link>
      </div>
      <el-row :gutter="16">
        <el-col :span="6" v-for="product in products" :key="product.id">
          <div class="product-card" @click="$router.push(`/products/${product.slug}`)">
            <el-image :src="product.image || '/placeholder.png'" fit="cover" class="product-img" />
            <div class="product-info">
              <h3>{{ product.name }}</h3>
              <span class="price">¥{{ product.original_price }}</span>
            </div>
          </div>
        </el-col>
      </el-row>
      <el-empty v-if="!products.length && !loadingProducts" description="暂无商品" />
    </section>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { getSeckillList, getProducts } from '@/api/auth'

const hotActivities = ref([])
const products = ref([])
const loading = ref(false)
const loadingProducts = ref(false)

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

onMounted(async () => {
  loading.value = true
  try {
    const res = await getSeckillList({ filter: 'ongoing', page_size: 4 })
    const seckillPayload = res.data?.data ?? res.data
    hotActivities.value = seckillPayload?.results ?? (Array.isArray(seckillPayload) ? seckillPayload : [])
  } finally {
    loading.value = false
  }

  loadingProducts.value = true
  try {
    const res = await getProducts({ page_size: 8 })
    const productPayload = res.data?.data ?? res.data
    products.value = productPayload?.results ?? (Array.isArray(productPayload) ? productPayload : [])
  } finally {
    loadingProducts.value = false
  }
})
</script>

<style scoped>
.section {
  margin-bottom: 32px;
}

.section-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}

.section-header h2 {
  font-size: 22px;
  font-weight: 700;
}

.view-all {
  color: #e6322e;
  font-size: 14px;
}

.activity-card,
.product-card {
  background: #fff;
  border-radius: 12px;
  overflow: hidden;
  cursor: pointer;
  transition: transform 0.2s, box-shadow 0.2s;
  margin-bottom: 16px;
}

.activity-card:hover,
.product-card:hover {
  transform: translateY(-4px);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.1);
}

.card-img {
  position: relative;
  height: 200px;
}

.card-img .el-image {
  width: 100%;
  height: 100%;
}

.discount-tag {
  position: absolute;
  top: 8px;
  right: 8px;
  background: #e6322e;
  color: #fff;
  padding: 4px 8px;
  border-radius: 4px;
  font-size: 12px;
  font-weight: 700;
}

.card-info,
.product-info {
  padding: 12px;
}

.card-title {
  font-size: 14px;
  margin-bottom: 8px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.card-price {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 8px;
}

.seckill-price {
  font-size: 20px;
  font-weight: 700;
  color: #e6322e;
}

.original-price {
  font-size: 13px;
  color: #999;
  text-decoration: line-through;
}

.card-stock {
  margin-top: 4px;
}

.stock-text {
  font-size: 12px;
  color: #999;
  margin-top: 4px;
}

.product-img {
  width: 100%;
  height: 200px;
}

.product-info h3 {
  font-size: 14px;
  margin-bottom: 8px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.product-info .price {
  font-size: 18px;
  font-weight: 700;
  color: #e6322e;
}
</style>
