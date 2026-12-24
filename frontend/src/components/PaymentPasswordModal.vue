<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import WechatQrModal from '@/components/WechatQrModal.vue'
import api from '@/utils/api'
import { paymentInputError, paymentMode } from '@/utils/paymentPassword'
import { shouldRedirectWechatOnMobile } from '@/utils/wechat'

const props = defineProps({
  status: { type: Object, default: null },
  initialError: { type: String, default: '' },
  continueWithdrawal: Boolean,
})
const emit = defineEmits(['close', 'refresh', 'saved'])

const modes = {
  error: ['支付密码', '无法获取支付密码状态，请检查网络后重试。'],
  maintenance: ['提现维护中', '暂时无法申请提现或设置支付密码。已提交的申请会继续处理。'],
  setup: ['设置支付密码', '首次设置请验证登录密码，无需绑定微信。以后每次提现都要输入支付密码。'],
  recover: ['重新设置支付密码', '请向管理员核实身份并获取一次性重置码。如已过期，请联系管理员重新发放。'],
  blocked: ['需要人工核验', '原微信绑定已解除，请联系管理员核验身份后重置支付密码。'],
  paused: ['暂时无法修改', '平台已暂停自助修改支付密码。仍可使用原支付密码提现。'],
  unavailable: ['微信验证暂不可用', '请稍后再试，或联系管理员核验身份后重置。原支付密码依然有效。'],
  bind: ['先绑定微信', '修改支付密码前，请在个人中心绑定本人微信，再回到钱包扫码确认。'],
  authorize: ['修改支付密码', '请用已绑定的微信扫码确认本人身份，再设置新密码。若无法使用原微信，请联系管理员。'],
  change: ['设置新支付密码', '微信身份验证通过。保存后请使用新密码提现。'],
}
const mode = computed(() => paymentMode(props.status))
const content = computed(() => modes[mode.value])
const editing = computed(() => ['setup', 'recover', 'change'].includes(mode.value))
const loginPassword = ref('')
const pin = ref('')
const confirmation = ref('')
const resetCode = ref('')
const busy = ref(false)
const error = ref(props.initialError)
const qrConfig = ref(null)
const dialog = ref(null)
let previousOverflow
let previousFocus

function clearInputs() {
  loginPassword.value = ''
  pin.value = ''
  confirmation.value = ''
  resetCode.value = ''
}

function focusDialog() {
  nextTick(() => {
    const target = dialog.value?.querySelector('input, a, button[type="submit"]') || dialog.value
    target?.focus()
  })
}

watch(mode, () => {
  qrConfig.value = null
  error.value = ''
  clearInputs()
  focusDialog()
})
onMounted(() => {
  previousOverflow = document.body.style.overflow
  previousFocus = document.activeElement
  document.body.style.overflow = 'hidden'
  focusDialog()
})
onBeforeUnmount(() => {
  document.body.style.overflow = previousOverflow
  previousFocus?.focus()
})

function close() {
  if (!busy.value) {
    clearInputs()
    emit('close')
  }
}

async function authorize() {
  if (busy.value || mode.value !== 'authorize') return
  error.value = ''
  busy.value = true
  try {
    const { data } = await api.post('/auth/wechat/payment-password/authorize', undefined, { withCredentials: true })
    if (!data?.authorize_url) throw new Error('微信授权暂不可用，请稍后重试')
    if (mode.value !== 'authorize') return
    if (shouldRedirectWechatOnMobile()) window.location.href = data.authorize_url
    else qrConfig.value = data
  } catch (err) {
    error.value = err.message || '获取微信授权失败'
    emit('refresh')
  } finally {
    busy.value = false
  }
}

async function save() {
  if (busy.value || !editing.value) return
  error.value = paymentInputError(pin.value)
  if (!error.value && pin.value !== confirmation.value) error.value = '两次输入的支付密码不一致'
  if (mode.value === 'recover' && !/^\d{12}$/.test(resetCode.value)) error.value = '请输入 12 位数字重置码'
  if (error.value) return

  const changing = mode.value === 'change'
  const payload = { payment_password: pin.value }
  if (!changing) payload.current_password = loginPassword.value
  if (mode.value === 'recover') payload.reset_code = resetCode.value
  busy.value = true
  try {
    const action = changing ? 'change' : 'setup'
    await api.post(`/wallet/payment-password/${action}`, payload, { withCredentials: true })
    clearInputs()
    emit('saved', changing ? '支付密码已修改' : '支付密码已设置')
  } catch (err) {
    error.value = err.message || '保存失败，请稍后重试'
    clearInputs()
    emit('refresh')
    focusDialog()
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Teleport to="body">
    <div
      v-if="!qrConfig"
      class="modal-scrim modal-scrim--sheet"
      @click.self="close"
      @keydown.esc.prevent="close"
    >
      <section
        ref="dialog" role="dialog" aria-modal="true" tabindex="-1"
        aria-labelledby="payment-password-title" aria-describedby="payment-password-description"
        class="modal-card modal-sheet !max-w-[440px]"
      >
        <div class="flex items-center justify-between gap-3">
          <h2 id="payment-password-title" class="text-xl font-semibold text-ink-1">{{ content[0] }}</h2>
          <button type="button" class="btn-ghost !min-h-[44px]" :disabled="busy" @click="close">关闭</button>
        </div>
        <p id="payment-password-description" class="mt-1 text-sm leading-6 text-ink-2">{{ content[1] }}</p>
        <p v-if="error" class="message-error mt-3" role="alert">{{ error }}</p>
        <form v-if="editing" class="mt-4 space-y-4" @submit.prevent="save">
          <div v-if="mode !== 'change'">
            <label class="label" for="payment-login-password">当前登录密码</label>
            <input
              id="payment-login-password" v-model="loginPassword" class="input min-h-[44px]"
              type="password" autocomplete="current-password" required :disabled="busy"
            />
          </div>
          <div v-if="mode === 'recover'">
            <label class="label" for="payment-reset-code">一次性重置码</label>
            <input
              id="payment-reset-code" v-model="resetCode" type="password" inputmode="numeric"
              autocomplete="one-time-code" maxlength="12" class="input min-h-[44px]"
              placeholder="管理员提供的 12 位数字" required :disabled="busy"
            />
          </div>
          <div>
            <label class="label" for="payment-new-password">新支付密码</label>
            <input
              id="payment-new-password" v-model="pin" type="password" inputmode="numeric"
              autocomplete="new-password" maxlength="6" class="input min-h-[44px]"
              placeholder="6 位数字" required :disabled="busy"
            />
          </div>
          <div>
            <label class="label" for="payment-confirm-password">确认支付密码</label>
            <input
              id="payment-confirm-password" v-model="confirmation" type="password" inputmode="numeric"
              autocomplete="new-password" maxlength="6" class="input min-h-[44px]"
              placeholder="再次输入新支付密码" required :disabled="busy"
            />
          </div>
          <div>
            <button type="submit" class="btn-primary min-h-[44px] w-full" :disabled="busy">
              {{ busy ? '保存中…' : continueWithdrawal ? '保存并继续提现' : '保存支付密码' }}
            </button>
          </div>
        </form>
        <button
          v-else-if="mode === 'authorize'" type="button" class="btn-primary mt-5 min-h-[44px] w-full"
          :disabled="busy" @click="authorize"
        >{{ busy ? '准备授权中…' : '微信扫码确认' }}</button>
        <router-link
          v-else-if="mode === 'bind'" class="btn-primary mt-5 min-h-[44px] w-full"
          :to="{ name: 'profile', query: { wechat: 'bind' } }"
        >去绑定微信</router-link>
        <button v-else-if="mode === 'error'" type="button" class="btn-secondary mt-5 min-h-[44px] w-full" @click="emit('refresh')">
          重试
        </button>
      </section>
    </div>
  </Teleport>
  <WechatQrModal
    :visible="Boolean(qrConfig)" :config="qrConfig" title="验证已绑定的微信"
    @close="close"
  />
</template>
