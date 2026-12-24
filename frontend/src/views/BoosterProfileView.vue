<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import BoosterClaimHistory from '@/components/BoosterClaimHistory.vue'
import BoosterTagBadge from '@/components/BoosterTagBadge.vue'
import { useAuthStore } from '@/stores/auth'
import { useSiteStore } from '@/stores/site'
import api from '@/utils/api'
import { formatDateTime } from '@/utils/display'

const props = defineProps({ id: { type: [String, Number], required: true } })
const router = useRouter()
const auth = useAuthStore()
const site = useSiteStore()
const booster = ref(null)
const error = ref('')

const LEVEL_LABELS = {
  master: '大师代练', diamond: '钻石代练', gold: '黄金代练',
  silver: '白银代练', bronze: '青铜代练',
}

const level = computed(() => LEVEL_LABELS[booster.value?.credit_level] || LEVEL_LABELS.bronze)

watch(() => props.id, async (id, _, onCleanup) => {
  booster.value = null
  error.value = ''
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  try {
    const response = await api.get(`/users/${id}/profile`, { signal: controller.signal })
    if (!controller.signal.aborted) booster.value = response.data
  } catch (err) {
    if (!controller.signal.aborted) error.value = err.message || '打手资料加载失败'
  }
}, { immediate: true })

function refreshSettings() {
  if (!document.hidden) site.fetchSettings(true)
}

onMounted(() => {
  refreshSettings()
  document.addEventListener('visibilitychange', refreshSettings)
})
onUnmounted(() => document.removeEventListener('visibilitychange', refreshSettings))
</script>

<template>
  <div class="page-shell space-y-5">
    <button class="btn-ghost self-start !px-0 text-sm" @click="router.back()">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="m15 6-6 6 6 6" />
      </svg>
      返回
    </button>
    <div v-if="error" class="message-error" role="alert">{{ error }}</div>
    <div v-else-if="!booster" class="skeleton h-32 !rounded-panel" aria-busy="true"></div>
    <template v-else>
      <section class="hero-panel flex flex-col gap-4 p-4 sm:flex-row sm:items-center sm:justify-between sm:p-6">
        <div class="flex min-w-0 items-center gap-4">
          <div aria-hidden="true" class="flex h-14 w-14 shrink-0 items-center justify-center rounded-tile bg-primary-soft text-2xl font-semibold text-primary sm:h-16 sm:w-16">
            {{ Array.from(booster.username)[0] }}
          </div>
          <div class="min-w-0">
            <h1 class="break-all text-2xl font-semibold text-ink-1">{{ booster.username }}</h1>
            <div class="mt-2 flex flex-wrap items-center gap-2">
              <span class="tag">{{ level }}</span>
              <BoosterTagBadge v-if="booster.booster_tag" :tag="booster.booster_tag" />
              <span class="text-[13px] tabular-nums text-ink-2">信誉分 {{ booster.credit_score }}</span>
              <span v-if="booster.avg_rating > 0" class="text-[13px] tabular-nums text-warning">评分 {{ booster.avg_rating.toFixed(1) }}</span>
              <span v-for="tag in booster.badge_tags" :key="tag" class="tag">{{ tag }}</span>
            </div>
          </div>
        </div>
        <div class="min-w-0 text-[13px] text-ink-2 sm:text-right">
          <p v-if="booster.bio" class="mb-1 max-w-md break-all">{{ booster.bio }}</p>
          <p class="tabular-nums">注册于 {{ formatDateTime(booster.created_at) }}</p>
        </div>
      </section>

      <!-- 账号或目标打手改变时销毁原列表，防止旧响应跨账号展示。 -->
      <BoosterClaimHistory
        v-if="auth.isAuthenticated && site.settings.claim_history_enabled"
        :key="`${auth.sessionGeneration}:${booster.id}`"
        :booster-id="booster.id"
      />
    </template>
  </div>
</template>
