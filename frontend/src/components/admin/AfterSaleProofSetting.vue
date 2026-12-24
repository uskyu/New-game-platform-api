<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useSiteStore } from '@/stores/site'
import AdminFeatureSwitch from './AdminFeatureSwitch.vue'

const site = useSiteStore()
const required = computed(() => site.settings.after_sale_proof_required !== false)
const ready = ref(false)
const saving = ref(false)
const error = ref('')

async function refresh() {
  if (document.hidden || saving.value) return
  const result = await site.fetchSettings(true)
  ready.value = result.success
  error.value = result.success ? '' : '无法读取售后设置，请重新加载'
}

async function change(enabled) {
  if (saving.value || !ready.value) return
  saving.value = true
  error.value = ''
  const result = await site.updateVisibility('after_sale_proof_required', enabled)
  saving.value = false
  if (!result.success) {
    ready.value = false
    error.value = result.error
  }
}

onMounted(() => {
  refresh()
  document.addEventListener('visibilitychange', refresh)
})
onUnmounted(() => document.removeEventListener('visibilitychange', refresh))
</script>

<template>
  <div class="mt-5 flex items-center justify-between gap-4 rounded-tile border border-line-1 p-4">
    <div>
      <p class="text-sm font-semibold text-ink-1">售后凭证必填</p>
      <p v-if="error" class="mt-1 text-sm text-danger" role="alert">{{ error }}</p>
      <p v-else class="mt-1 text-[13px] leading-5 text-ink-2" aria-live="polite">
        {{ required ? '发起售后须至少上传 1 张图片。' : '发起售后时可不上传图片。' }}切换后立即生效，已提交的申请不受影响。
      </p>
    </div>
    <AdminFeatureSwitch
      v-if="ready" label="售后凭证必填" :enabled="required" :pending="saving" @change="change"
    />
    <button v-else-if="error" type="button" class="btn-ghost shrink-0" @click="refresh">重新加载</button>
    <span v-else class="skeleton h-6 w-11 shrink-0 rounded-full" aria-label="加载售后设置"></span>
  </div>
</template>
