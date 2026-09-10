<template>
  <div class="cart-page">
    <h1>我的购物车</h1>

    <!-- 空购物车 -->
    <el-empty v-if="!loading && items.length === 0" description="购物车还是空的">
      <el-button type="primary" @click="$router.push('/products')">去逛逛</el-button>
    </el-empty>

    <div v-else class="cart-body" v-loading="loading">
      <!-- 明细列表 -->
      <div class="cart-items">
        <div class="cart-item" v-for="item in items" :key="item.id">
          <el-checkbox
            :model-value="selectedIds.has(item.id)"
            @change="(val) => toggleSelect(item.id, val)"
            class="item-check"
          />
          <el-image :src="item.product?.image || '/placeholder.png'" fit="cover" class="item-img" />
          <div class="item-main">
            <router-link :to="`/products/${item.product?.slug}`" class="item-name">
              {{ item.product?.name }}
            </router-link>
            <div class="item-price">¥{{ item.product?.original_price }}</div>
          </div>
          <el-input-number
            :model-value="item.quantity"
            :min="1"
            :max="Math.min(item.product?.stock || 99, 99)"
            size="small"
            @change="(val) => onQtyChange(item, val)"
          />
          <div class="item-subtotal">¥{{ item.subtotal }}</div>
          <el-button text type="danger" size="small" @click="onRemove(item.id)">删除</el-button>
        </div>
      </div>

      <!-- 底部结算栏 -->
      <div class="cart-footer">
        <el-checkbox
          :model-value="allSelected"
          :indeterminate="someSelected && !allSelected"
          @change="toggleAll"
        >
          全选
        </el-checkbox>
        <el-button text type="info" @click="onClear">清空购物车</el-button>
        <div class="cart-summary">
          <span>已选 <b>{{ selectedCount }}</b> 件</span>
          <span class="cart-total">合计：<b>¥{{ selectedAmount }}</b></span>
        </div>
        <el-button type="danger" size="large" :loading="checkingOut" @click="checkout">
          去结算
        </el-button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'

import { useCartStore } from '@/stores/cart'
import { useUserStore } from '@/stores/user'
import { createNormalOrder } from '@/api/auth'

const router = useRouter()
const cartStore = useCartStore()
const userStore = useUserStore()

const loading = computed(() => cartStore.loading)
const items = computed(() => cartStore.items)
const checkingOut = ref(false)

// 本地勾选集合（初始化为全部选中）
const selectedIds = ref(new Set())

function syncSelection() {
  selectedIds.value = new Set(items.value.map((i) => i.id))
}
watch(items, syncSelection, { immediate: true })

const selectedSet = computed(() => selectedIds.value)
const selectedItems = computed(() => items.value.filter((i) => selectedSet.value.has(i.id)))
const selectedCount = computed(() => selectedItems.value.reduce((s, i) => s + i.quantity, 0))
const selectedAmount = computed(() =>
  selectedItems.value.reduce((s, i) => s + Number(i.subtotal || 0), 0).toFixed(2)
)
const allSelected = computed(
  () => items.value.length > 0 && selectedIds.value.size === items.value.length
)
const someSelected = computed(() => selectedIds.value.size > 0)

function toggleSelect(id, val) {
  const next = new Set(selectedIds.value)
  if (val) next.add(id)
  else next.delete(id)
  selectedIds.value = next
}
function toggleAll(val) {
  selectedIds.value = val ? new Set(items.value.map((i) => i.id)) : new Set()
}

async function onQtyChange(item, val) {
  const qty = Number(val) || 1
  try {
    await cartStore.updateItem(item.id, qty)
  } catch {
    // 错误提示由拦截器处理，刷新列表以回退 UI
    await cartStore.fetchCart()
  }
}

async function onRemove(id) {
  await cartStore.removeItem(id)
  ElMessage.success('已移除')
}

async function onClear() {
  try {
    await ElMessageBox.confirm('确定清空购物车？', '提示', { type: 'warning' })
  } catch {
    return
  }
  await cartStore.clear()
  ElMessage.success('购物车已清空')
}

// 生成单次结算的幂等键（每个商品一个，避免重试重复下单）
function genIdemKey() {
  if (typeof crypto !== 'undefined' && crypto.randomUUID) return crypto.randomUUID()
  return `c_${Date.now()}_${Math.random().toString(16).slice(2)}`
}

async function checkout() {
  if (selectedItems.value.length === 0) {
    ElMessage.warning('请选择要结算的商品')
    return
  }
  // 未登录：跳转登录，登录成功会自动合并购物车，回来继续结算。
  if (!userStore.isLoggedIn) {
    router.push({ name: 'Login', query: { redirect: '/cart' } })
    return
  }
  checkingOut.value = true
  try {
    let ok = 0
    for (const item of selectedItems.value) {
      await createNormalOrder({
        product_id: item.product.id,
        quantity: item.quantity,
        idempotency_key: genIdemKey(),
      })
      ok += 1
    }
    // 结算成功的商品从购物车移除（按选中项）
    for (const item of selectedItems.value) {
      await cartStore.removeItem(item.id).catch(() => {})
    }
    ElMessage.success(`已提交 ${ok} 笔订单`)
    router.push('/orders')
  } catch {
    // 拦截器已提示；部分成功也刷新购物车
    await cartStore.fetchCart()
  } finally {
    checkingOut.value = false
  }
}

onMounted(() => {
  cartStore.fetchCart()
})
</script>

<style scoped>
.cart-page h1 {
  font-size: 24px;
  margin-bottom: 20px;
}

.cart-body {
  background: #fff;
  border-radius: 12px;
  padding: 16px 20px;
}

.cart-item {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 16px 0;
  border-bottom: 1px solid #f0f0f0;
}

.item-check {
  flex-shrink: 0;
}

.item-img {
  width: 80px;
  height: 80px;
  border-radius: 8px;
  flex-shrink: 0;
}

.item-main {
  flex: 1;
  min-width: 0;
}

.item-name {
  font-size: 15px;
  color: #333;
  text-decoration: none;
}
.item-name:hover {
  color: #e6322e;
}

.item-price {
  margin-top: 6px;
  color: #e6322e;
  font-weight: 700;
}

.item-subtotal {
  width: 90px;
  text-align: right;
  font-weight: 700;
  color: #e6322e;
}

.cart-footer {
  display: flex;
  align-items: center;
  gap: 20px;
  padding: 16px 0 4px;
}

.cart-summary {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 16px;
  font-size: 14px;
  color: #666;
}

.cart-total {
  font-size: 15px;
}
.cart-total b {
  font-size: 20px;
  color: #e6322e;
}
</style>
