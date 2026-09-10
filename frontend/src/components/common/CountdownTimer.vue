<template>
  <div class="countdown" :class="{ 'is-started': isStarted }">
    <div class="countdown-label">{{ label }}</div>
    <div class="countdown-time">
      <span class="time-block">{{ timeParts.days }}天</span>
      <span class="time-sep">:</span>
      <span class="time-block">{{ timeParts.hours }}</span>
      <span class="time-sep">:</span>
      <span class="time-block">{{ timeParts.minutes }}</span>
      <span class="time-sep">:</span>
      <span class="time-block">{{ timeParts.seconds }}</span>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import dayjs from 'dayjs'
import { now as timeNow } from '@/utils/time'

const props = defineProps({
  targetTime: { type: [String, Date], required: true },
  label: { type: String, default: '距开始' },
})

const emit = defineEmits(['finish'])

const now = ref(timeNow())
let timer = null

const isStarted = computed(() => {
  return now.value.isAfter(dayjs(props.targetTime))
})

const diff = computed(() => {
  const target = dayjs(props.targetTime)
  const diffMs = isStarted.value
    ? now.value.diff(target)
    : target.diff(now.value)
  return Math.max(0, diffMs)
})

const timeParts = computed(() => {
  const totalSeconds = Math.floor(diff.value / 1000)
  return {
    days: Math.floor(totalSeconds / 86400),
    hours: String(Math.floor((totalSeconds % 86400) / 3600)).padStart(2, '0'),
    minutes: String(Math.floor((totalSeconds % 3600) / 60)).padStart(2, '0'),
    seconds: String(totalSeconds % 60).padStart(2, '0'),
  }
})

onMounted(() => {
  timer = setInterval(() => {
    now.value = timeNow()
    if (diff.value <= 0) {
      clearInterval(timer)
      emit('finish')
    }
  }, 1000)
})

onUnmounted(() => {
  if (timer) clearInterval(timer)
})
</script>

<style scoped>
.countdown {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 16px;
  background: linear-gradient(135deg, #ff4d4f, #ff7a45);
  border-radius: 8px;
  color: #fff;
}

.countdown.is-started {
  background: linear-gradient(135deg, #52c41a, #73d13d);
}

.countdown-label {
  font-size: 13px;
  opacity: 0.9;
}

.countdown-time {
  display: flex;
  align-items: center;
  gap: 2px;
  font-weight: 700;
  font-size: 16px;
}

.time-block {
  background: rgba(0, 0, 0, 0.2);
  padding: 2px 6px;
  border-radius: 4px;
  min-width: 28px;
  text-align: center;
}

.time-sep {
  font-weight: 700;
}
</style>
