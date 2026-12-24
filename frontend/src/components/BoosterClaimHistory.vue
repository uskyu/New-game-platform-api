<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useSiteStore } from '@/stores/site'
import api from '@/utils/api'
import { formatDateTime, formatPrice } from '@/utils/display'

const props = defineProps({ boosterId: { type: Number, required: true } })
const site = useSiteStore()
const STATUS = {
  CLAIMED: { label: '进行中', tone: 'bg-primary-soft text-primary' },
  DELIVERED: { label: '待审核', tone: 'bg-warning-soft text-warning' },
  APPROVED: { label: '待结算', tone: 'bg-info-soft text-info' },
  SETTLED: { label: '已结算', tone: 'bg-success-soft text-success' },
  CANCELLED: { label: '已取消', tone: 'bg-surface-3 text-ink-2' },
  DISPUTED: { label: '争议中', tone: 'bg-danger-soft text-danger' },
}
const history = ref(null)
const loading = ref(false)
const error = ref('')
const requestedPage = ref(1)
const pages = computed(() => history.value ? Math.ceil(history.value.total / history.value.page_size) : 0)
const controller = new AbortController()

async function load(page) {
  if (loading.value) return
  loading.value = true
  requestedPage.value = page
  error.value = ''
  try {
    const { data } = await api.get(`/users/${props.boosterId}/claim-history`, {
      params: { page, page_size: 10 },
      signal: controller.signal,
    })
    history.value = data
  } catch (err) {
    if (controller.signal.aborted) return
    if (err?.original?.response?.data?.detail?.code === 'claim_history_disabled') {
      site.applyVisibility({ claim_history_enabled: false })
      return
    }
    error.value = err.message || '往来记录加载失败，请重试'
  } finally {
    loading.value = false
  }
}

onMounted(() => load(1))
onUnmounted(() => controller.abort())
</script>

<template>
  <section class="surface-card overflow-hidden" aria-labelledby="claim-history-title" :aria-busy="loading">
    <header class="flex flex-wrap items-center justify-between gap-3 px-4 py-5 sm:px-6">
      <div>
        <h2 id="claim-history-title" class="text-xl font-semibold text-ink-1">往来接单记录</h2>
        <p class="mt-1 text-[13px] text-ink-2">仅显示你发出、对方接过的订单</p>
      </div>
      <p v-if="history?.total" class="text-sm tabular-nums text-ink-2">
        共 <strong class="font-semibold text-ink-1">{{ history.total }}</strong> 单
        <span class="mx-2 text-ink-3" aria-hidden="true">·</span>
        已结算 <strong class="font-semibold text-ink-1">{{ history.settled }}</strong> 单
      </p>
    </header>

    <div v-if="error" class="mx-4 mb-5 flex flex-wrap items-center justify-between gap-2 sm:mx-6" role="alert">
      <span class="text-sm text-danger">{{ error }}</span>
      <button class="btn-secondary" @click="load(requestedPage)">重试</button>
    </div>
    <div v-if="!history && loading" class="space-y-3 px-4 pb-5 sm:px-6" aria-label="正在加载往来记录">
      <div v-for="i in 3" :key="i" class="skeleton h-14 !rounded-tile"></div>
    </div>
    <div v-else-if="history?.total === 0" class="flex flex-col items-center border-t border-line-1 px-4 py-10 text-center">
      <svg class="text-ink-3" width="48" height="48" viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <rect x="9" y="6" width="30" height="36" rx="6" />
        <path d="M17 16h14M17 24h14M17 32h7" />
      </svg>
      <p class="mt-3 text-[17px] font-medium text-ink-1">暂无往来订单</p>
      <p class="mt-1 text-[13px] text-ink-2">对方接下你发布的订单后，记录会显示在这里。</p>
    </div>
    <template v-else-if="history">
      <div class="hidden grid-cols-[1fr_10rem_9rem_6rem_1rem] gap-4 bg-surface-2 px-6 py-3 text-[13px] text-ink-2 md:grid" aria-hidden="true">
        <span>订单</span>
        <span>接单时间</span>
        <span class="text-right">订单单价</span>
        <span class="text-center">接单状态</span>
      </div>
      <ul class="divide-y divide-line-1 border-t border-line-1">
        <li v-for="item in history.items" :key="item.order_id">
          <router-link
            :to="{ name: 'order-detail', params: { id: item.order_id } }"
            class="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-2 px-4 py-4 transition-colors hover:bg-surface-2 md:grid-cols-[minmax(0,1fr)_10rem_9rem_6rem_1rem] md:gap-4 md:px-6"
          >
            <div class="min-w-0">
              <div class="truncate font-medium text-ink-1" :title="item.title">{{ item.title }}</div>
              <span class="mt-1 hidden text-[13px] tabular-nums text-ink-2 md:block">#{{ item.order_id }}</span>
            </div>
            <span class="col-start-1 row-start-2 text-[13px] tabular-nums text-ink-2 md:col-auto md:row-auto">
              <span class="md:hidden">#{{ item.order_id }} · </span>{{ formatDateTime(item.claimed_at) }}
            </span>
            <span class="col-start-2 row-start-1 text-right font-semibold tabular-nums text-price md:col-auto md:row-auto">{{ formatPrice(item.price) }}</span>
            <span class="justify-self-end rounded-full px-2.5 py-1 text-xs font-medium md:justify-self-center" :class="STATUS[item.status]?.tone">
              {{ STATUS[item.status]?.label || '未记录' }}
            </span>
            <svg class="hidden text-ink-3 md:block" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="m9 6 6 6-6 6"/>
            </svg>
          </router-link>
        </li>
      </ul>
      <nav v-if="pages > 1" class="flex items-center justify-between gap-2 border-t border-line-1 p-4 sm:px-6" aria-label="往来记录翻页">
        <button class="btn-secondary" :disabled="loading || history.page === 1" @click="load(history.page - 1)">上一页</button>
        <span class="text-sm tabular-nums text-ink-2" aria-live="polite">{{ loading ? '加载中…' : `${history.page} / ${pages}` }}</span>
        <button class="btn-secondary" :disabled="loading || history.page === pages" @click="load(history.page + 1)">下一页</button>
      </nav>
    </template>
  </section>
</template>
