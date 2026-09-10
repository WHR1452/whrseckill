<template>
  <div class="wallet-page">
    <h1>我的钱包</h1>

    <!-- Balance card -->
    <div class="balance-card">
      <div>
        <p class="balance-label">平台资金余额</p>
        <p class="balance-value">¥{{ balance }}</p>
      </div>
      <el-button type="primary" @click="handleRecharge">充值</el-button>
    </div>

    <!-- Transaction list -->
    <div class="tx-card">
      <h3 class="tx-title">资金流水</h3>
      <el-table :data="transactions" v-loading="loading" style="width: 100%">
        <el-table-column label="类型" width="100">
          <template #default="{ row }">
            <el-tag :type="row.tx_type === 'payment' ? 'danger' : 'success'" size="small">
              {{ row.tx_type_display }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="金额" width="120">
          <template #default="{ row }">
            <span :class="row.amount < 0 ? 'amount-out' : 'amount-in'">
              {{ row.amount < 0 ? '-' : '+' }}¥{{ Math.abs(row.amount) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="变动后余额" width="130">
          <template #default="{ row }">¥{{ row.balance_after }}</template>
        </el-table-column>
        <el-table-column prop="remark" label="备注" min-width="160" />
        <el-table-column prop="created_at" label="时间" width="180" />
      </el-table>
      <el-empty v-if="!loading && !transactions.length" description="暂无资金流水" />
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { recharge, getWalletTransactions } from '@/api/auth'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()
const transactions = ref([])
const loading = ref(false)

const balance = computed(() => userStore.user?.balance ?? 0)

async function fetchTransactions() {
  loading.value = true
  try {
    const res = await getWalletTransactions()
    // 响应统一包裹为 { code, message, data: { results, ... } }，须读 data 内层。
    const txPayload = res.data?.data ?? res.data
    transactions.value = txPayload?.results ?? (Array.isArray(txPayload) ? txPayload : [])
  } finally {
    loading.value = false
  }
}

async function handleRecharge() {
  try {
    const { value } = await ElMessageBox.prompt('请输入充值金额', '账户充值', {
      inputType: 'number',
      inputValue: 100,
      confirmButtonText: '确认充值',
      cancelButtonText: '取消',
      inputValidator: (val) => {
        const n = Number(val)
        return n > 0 ? true : '金额必须大于 0'
      },
    })
    const amount = Number(value)
    const res = await recharge(amount)
    const newBalance = res.data?.balance ?? res.balance
    await userStore.fetchProfile()
    ElMessage.success(`充值成功，当前余额 ¥${newBalance ?? balance.value}`)
    fetchTransactions()
  } catch (err) {
    if (err !== 'cancel' && err?.action !== 'cancel') { /* handled by interceptor */ }
  }
}

onMounted(() => {
  userStore.fetchProfile()
  fetchTransactions()
})
</script>

<style scoped>
.wallet-page h1 {
  font-size: 24px;
  margin-bottom: 20px;
}
.balance-card {
  background: linear-gradient(135deg, #11998e 0%, #38ef7d 100%);
  border-radius: 14px;
  padding: 28px 32px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  color: #fff;
  margin-bottom: 20px;
}
.balance-label {
  font-size: 14px;
  opacity: 0.9;
}
.balance-value {
  font-size: 34px;
  font-weight: 700;
  margin-top: 6px;
}
.tx-card {
  background: #fff;
  border-radius: 12px;
  padding: 24px;
}
.tx-title {
  font-size: 16px;
  margin-bottom: 16px;
}
.amount-in {
  color: #52c41a;
  font-weight: 600;
}
.amount-out {
  color: #f5222d;
  font-weight: 600;
}
</style>
