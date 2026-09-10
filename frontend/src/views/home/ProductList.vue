<template>
  <div class="product-list-page">
    <h1>全部商品</h1>

    <!-- Filters -->
    <div class="filters">
      <el-input
        v-model="search"
        placeholder="搜索商品..."
        prefix-icon="Search"
        clearable
        style="width: 300px"
        @input="debouncedFetch"
      />
      <el-select v-model="category" placeholder="选择分类" clearable @change="fetchProducts">
        <el-option
          v-for="cat in categories"
          :key="cat.id"
          :label="cat.name"
          :value="cat.slug"
        />
      </el-select>
      <el-input-number
        v-model="minPrice"
        :min="0"
        :controls="false"
        placeholder="最低价"
        style="width: 120px"
        @change="debouncedFetch"
      />
      <span class="price-sep">—</span>
      <el-input-number
        v-model="maxPrice"
        :min="0"
        :controls="false"
        placeholder="最高价"
        style="width: 120px"
        @change="debouncedFetch"
      />
      <el-select
        v-model="priceTier"
        placeholder="价格档位"
        clearable
        style="width: 130px"
        @change="onPriceTierChange"
      >
        <el-option label="不限" value="" />
        <el-option label="1元及以下" value="1" />
        <el-option label="10元及以下" value="10" />
        <el-option label="100元及以下" value="100" />
        <el-option label="1000元及以下" value="1000" />
      </el-select>
    </div>

    <!-- Product Grid -->
    <el-row :gutter="16">
      <el-col :span="6" v-for="product in products" :key="product.id">
        <div class="product-card" @click="$router.push(`/products/${product.slug}`)">
          <el-image :src="product.image || '/placeholder.png'" fit="cover" class="product-img" />
          <div class="product-info">
            <h3>{{ product.name }}</h3>
            <div class="product-meta">
              <span class="price">¥{{ product.original_price }}</span>
              <span class="sales">已售 {{ product.sales_count }}</span>
            </div>
            <div class="product-actions">
              <el-button
                type="primary"
                size="small"
                class="buy-btn"
                @click.stop="$router.push(`/products/${product.slug}`)"
              >
                立即购买
              </el-button>
              <el-button
                type="default"
                size="small"
                class="cart-btn"
                @click.stop="addToCart(product)"
              >
                加入购物车
              </el-button>
              <el-button
                v-if="product.seckill_activity_id"
                type="danger"
                size="small"
                class="seckill-btn"
                @click.stop="$router.push(`/seckill/${product.seckill_activity_id}`)"
              >
                去秒杀 ¥{{ product.seckill_price }}
              </el-button>
            </div>
          </div>
        </div>
      </el-col>
    </el-row>

    <el-empty v-if="!products.length && !loading" description="暂无商品" />

    <!-- Pagination -->
    <div class="pagination" v-if="total > pageSize">
      <el-pagination
        v-model:current-page="page"
        :page-size="pageSize"
        :total="total"
        layout="prev, pager, next"
        @current-change="fetchProducts"
      />
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { getProducts, getCategories } from '@/api/auth'
import { useCartStore } from '@/stores/cart'

// 组件名，供 App.vue 的 <keep-alive :include="['ProductList']"> 命中缓存
defineOptions({ name: 'ProductList' })

const products = ref([])
const categories = ref([])
const cartStore = useCartStore()
const search = ref('')
const category = ref('')
const minPrice = ref(null)
const maxPrice = ref(null)
const priceTier = ref('')
const page = ref(1)
const pageSize = 20
const total = ref(0)
const loading = ref(false)

let debounceTimer = null
function debouncedFetch() {
  clearTimeout(debounceTimer)
  debounceTimer = setTimeout(() => {
    page.value = 1
    fetchProducts()
  }, 300)
}

// 快捷档位下拉：选中 1/10/100/1000 即以该值作为最高价上限（X 元及以下）；
// 选「不限」或清空则移除上限。与手动输入的最低/最高价共存，手动改价后下拉不再强制同步。
function onPriceTierChange(val) {
  maxPrice.value = val ? Number(val) : null
  debouncedFetch()
}

async function fetchProducts() {
  // 价格范围校验：不能为负；最低价 ≤ 最高价
  const min = minPrice.value
  const max = maxPrice.value
  if ((min != null && min < 0) || (max != null && max < 0)) {
    ElMessage.warning('价格不能为负数')
    return
  }
  if (min != null && max != null && min > max) {
    ElMessage.warning('最低价不能大于最高价')
    return
  }
  loading.value = true
  try {
    const params = { page: page.value, page_size: pageSize }
    if (search.value) params.search = search.value
    if (category.value) params.category = category.value
    if (min != null) params.min_price = min
    if (max != null) params.max_price = max
    const res = await getProducts(params)
    // 后端统一包裹为 { code, message, data: { results, pagination } }，
    // 必须读 data 内层；裸数组兜底以兼容非分页返回。
    const payload = res.data?.data ?? res.data
    if (payload?.results) {
      products.value = payload.results
      total.value = payload.pagination?.total ?? payload.results.length
    } else if (Array.isArray(payload)) {
      products.value = payload
      total.value = payload.length
    } else {
      products.value = []
      total.value = 0
    }
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  await fetchProducts()
  try {
    const res = await getCategories()
    // 与商品列表一致：后端统一包裹为 { code, message, data:{ results } }，
    // 必须读 data 内层；裸数组兜底兼容非分页返回。
    const payload = res.data?.data ?? res.data
    categories.value = payload?.results ?? (Array.isArray(payload) ? payload : [])
  } catch { /* ignore */ }
})

// 加入购物车：匿名也可（cart store 会确保访客令牌并随请求带上 X-Guest-Token）
async function addToCart(product) {
  try {
    await cartStore.addItem(product.id, 1)
  } catch {
    // 错误提示由拦截器统一处理
  }
}
</script>

<style scoped>
.product-list-page h1 {
  font-size: 24px;
  margin-bottom: 20px;
}

.filters {
  display: flex;
  gap: 16px;
  align-items: center;
  margin-bottom: 20px;
}

.price-sep {
  color: #999;
}

.product-card {
  background: #fff;
  border-radius: 12px;
  overflow: hidden;
  cursor: pointer;
  transition: transform 0.2s, box-shadow 0.2s;
  margin-bottom: 16px;
}

.product-card:hover {
  transform: translateY(-4px);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.1);
}

.product-img {
  width: 100%;
  height: 200px;
}

.product-info {
  padding: 12px;
}

.product-info h3 {
  font-size: 14px;
  margin-bottom: 8px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.product-meta {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.price {
  font-size: 18px;
  font-weight: 700;
  color: #e6322e;
}

.sales {
  font-size: 12px;
  color: #999;
}

.product-actions {
  display: flex;
  gap: 8px;
  margin-top: 8px;
}

.buy-btn {
  flex: 1;
  font-weight: 700;
}

.cart-btn {
  flex: 1;
  font-weight: 700;
}

.seckill-btn {
  flex: 1;
  font-weight: 700;
}

.pagination {
  display: flex;
  justify-content: center;
  margin-top: 24px;
}
</style>
