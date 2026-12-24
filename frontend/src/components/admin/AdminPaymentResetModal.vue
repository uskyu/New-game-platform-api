<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import api from '@/utils/api'

const props = defineProps({
  user: { type: Object, required: true },
  enabled: Boolean,
})
const emit = defineEmits(['close', 'reset', 'refresh'])
const reason = ref('')
const identityChecked = ref(false)
const submitting = ref(false)
const error = ref('')
// 只保留在本弹窗，禁止进入列表、全局提示或浏览器持久化存储。
const result = ref(null)
const input = ref(null)
let previousOverflow
let previousFocus

onMounted(() => {
  previousOverflow = document.body.style.overflow
  previousFocus = document.activeElement
  document.body.style.overflow = 'hidden'
  input.value?.focus()
})
onBeforeUnmount(() => {
  document.body.style.overflow = previousOverflow
  previousFocus?.focus()
})

function close() {
  if (!submitting.value) emit('close')
}

async function submit() {
  if (!props.enabled || submitting.value || result.value || !identityChecked.value || !reason.value.trim()) return
  submitting.value = true
  error.value = ''
  try {
    const { data } = await api.post(`/admin/users/${props.user.id}/reset-payment-password`, {
      reason: reason.value.trim(),
    })
    result.value = data
    emit('reset')
  } catch (err) {
    error.value = err.message || '无法重置支付密码，请稍后重试'
    emit('refresh')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <Teleport to="body">
    <div
      class="modal-scrim modal-scrim--sheet"
      @click.self="!result && close()"
      @keydown.esc.prevent="!result && close()"
    >
      <section class="modal-card modal-sheet !max-w-[460px]" role="dialog" aria-modal="true" aria-labelledby="payment-reset-title">
        <h2 id="payment-reset-title" class="text-xl font-semibold text-ink-1">
          {{ result ? '一次性重置码已生成' : '重置支付密码' }}
        </h2>
        <p class="mt-2 break-all text-sm text-ink-2">{{ user.username }} · ID {{ user.id }} · {{ user.email }}</p>
        <div v-if="result" class="mt-5 space-y-4" role="status">
          <div class="rounded-tile bg-surface-2 p-4 text-center">
            <p class="select-all break-all text-2xl font-semibold tabular-nums tracking-widest text-ink-1">{{ result.reset_code }}</p>
            <p class="mt-1 text-xs text-ink-2">生成后 {{ Math.ceil(result.expires_in / 60) }} 分钟内有效，仅展示一次</p>
          </div>
          <p class="text-sm leading-6 text-ink-2">请仅通过安全渠道交给本人。用户可在钱包中使用登录密码和此码重新设置支付密码。</p>
          <button type="button" class="btn-primary min-h-[44px] w-full" @click="close">已记录，关闭</button>
        </div>
        <form v-else class="mt-4 space-y-4" @submit.prevent="submit">
          <p class="message-warning text-sm leading-6">
            {{ user.payment_password_state === 'reset_required' ? '重新发放会使旧重置码立即失效。' : '原支付密码将立即失效。' }}
            用户重新设置前不能提现。登录密码和微信绑定不变。
          </p>
          <div>
            <label for="payment-reset-reason" class="label">重置原因</label>
            <textarea
              id="payment-reset-reason" ref="input" v-model="reason" class="input !h-auto" rows="3"
              placeholder="记录核验情况，请勿填写密码或证件号码" maxlength="200"
              :disabled="submitting || !enabled" required
            ></textarea>
          </div>
          <label class="flex min-h-[44px] items-center gap-2 text-sm text-ink-1">
            <input v-model="identityChecked" type="checkbox" required :disabled="submitting || !enabled" />
            已核实申请人为该账号本人
          </label>
          <p v-if="error || !enabled" class="message-error" role="alert">{{ error || '当前无法重置支付密码，请检查后台开关。' }}</p>
          <div class="flex gap-3">
            <button type="button" class="btn-secondary min-h-[44px] flex-1" :disabled="submitting" @click="close">取消</button>
            <button
              type="submit" class="btn-danger min-h-[44px] flex-1"
              :disabled="!enabled || submitting || !identityChecked || !reason.trim()"
            >{{ submitting ? '处理中…' : '确认重置' }}</button>
          </div>
        </form>
      </section>
    </div>
  </Teleport>
</template>
