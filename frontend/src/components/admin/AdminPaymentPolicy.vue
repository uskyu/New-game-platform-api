<script setup>
import AdminFeatureSwitch from './AdminFeatureSwitch.vue'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import api from '@/utils/api'

const props = defineProps({ resetOnly: Boolean })
const emit = defineEmits(['availability'])
const endpoint = '/admin/withdrawal-rule/payment-policy'
const mainKey = 'payment_password_enabled'
const rows = props.resetOnly ? [
  { key: 'admin_payment_reset_enabled', title: '管理员重置支付密码', detail: '在用户操作中提供重置入口，须先核验本人身份。' },
] : [
  { key: mainKey, title: '提现支付密码', detail: '每次提现验证 6 位支付密码。关闭后暂停新提现，已提交的申请照常处理。' },
  { key: 'wechat_payment_change_enabled', title: '微信扫码修改支付密码', detail: '修改时须用已绑定的微信扫码。单独关闭仅暂停自助修改。' },
]

const policy = ref(null)
const saving = ref('')
const confirming = ref(false)
const error = ref('')
const paused = computed(() => policy.value?.[mainKey] === false)
const mayReset = computed(() => !!(policy.value?.[mainKey] && policy.value?.admin_payment_reset_enabled))
watch(mayReset, value => emit('availability', value), { immediate: true })

let revision = 0
async function load() {
  if (document.hidden || saving.value) return
  const request = ++revision
  try {
    const { data } = await api.get(endpoint)
    if (request !== revision) return
    policy.value = data
    error.value = ''
    if (paused.value) confirming.value = false
  } catch (err) {
    if (request !== revision) return
    policy.value = null
    error.value = err.message || '支付保护设置加载失败'
  }
}

async function save(key, enabled) {
  if (saving.value || !policy.value) return
  if (key === mainKey && !enabled && !confirming.value) {
    confirming.value = true
    return
  }
  confirming.value = false
  saving.value = key
  revision++
  error.value = ''
  try {
    const { data } = await api.patch(endpoint, { key, enabled })
    policy.value = data
  } catch (err) {
    error.value = err.message || '保存失败，请重新加载'
    policy.value = null
  } finally {
    saving.value = ''
  }
}

onMounted(() => {
  load()
  document.addEventListener('visibilitychange', load)
  window.addEventListener('payment-policy-changed', load)
})
onUnmounted(() => {
  revision++
  document.removeEventListener('visibilitychange', load)
  window.removeEventListener('payment-policy-changed', load)
})
</script>

<template>
  <div class="rounded-tile border border-line-1 px-4" :aria-busy="!!saving">
    <div v-if="error" class="flex items-center justify-between gap-2 py-2" role="alert">
      <span class="text-sm text-danger">{{ error }}</span>
      <button type="button" class="btn-ghost shrink-0" @click="load">重新加载</button>
    </div>
    <div v-else-if="!policy" class="skeleton my-3 h-12" aria-label="加载支付保护设置"></div>
    <template v-else>
      <div v-for="row in rows" :key="row.key" class="border-b border-line-1 py-3 last:border-0">
        <div class="flex items-center justify-between gap-3">
          <div class="min-w-0">
            <p class="text-sm font-semibold text-ink-1">{{ row.title }}</p>
            <p class="mt-1 text-xs leading-5 text-ink-2">{{ row.detail }}</p>
          </div>
          <AdminFeatureSwitch
            :label="row.title" :enabled="policy[row.key]" :pending="saving === row.key"
            :disabled="!!saving || confirming" @change="save(row.key, $event)"
          />
        </div>
        <div v-if="row.key === mainKey && confirming" class="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-tile bg-surface-2 p-3">
          <p class="text-sm text-warning" role="alert">将暂停所有新提现、设置、改密及重置操作。确认关闭？</p>
          <div class="flex gap-2">
            <button type="button" class="btn-secondary" @click="confirming = false">取消</button>
            <button type="button" class="btn-danger" @click="save(mainKey, false)">确认暂停</button>
          </div>
        </div>
      </div>
      <p v-if="paused" class="py-3 text-sm text-warning" role="status">
        提现维护中。恢复提现支付密码后，其他设置将按当前选择生效。
      </p>
    </template>
  </div>
</template>
