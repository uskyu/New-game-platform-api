import { createSSRApp, h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { describe, expect, it, vi } from 'vitest'
import { canWithdraw, paymentInputError, paymentMode } from '@/utils/paymentPassword'
import PaymentPasswordModal from '../PaymentPasswordModal.vue'
import AdminPaymentResetModal from '../admin/AdminPaymentResetModal.vue'

vi.mock('@/utils/api', () => ({ default: {} }))

const active = {
  enabled: true, state: 'set', wechat_change_enabled: true, wechat_available: true,
  wechat_bound: true, change_verified: false, change_blocked: false,
}

async function renderModal(component, props) {
  const app = createSSRApp(component, props)
  app.component('RouterLink', { setup: (_, { slots }) => () => h('a', slots.default()) })
  const context = {}
  await renderToString(app, context)
  return context.teleports.body
}

describe('提现与支付密码', () => {
  it('支付密码严格使用六位数字并保留前导零', () => {
    expect(paymentInputError('001239')).toBe('')
    for (const value of ['', ' 12345', '12345', '1234567', 'A12345']) expect(paymentInputError(value)).toBeTruthy()
  })

  it('配置未加载、维护中、初次设置与待恢复时均禁止新提现', () => {
    for (const patch of [null, {}, { enabled: true }, { ...active, enabled: false }, { ...active, state: 'unset' }, { ...active, state: 'reset_required' }]) {
      expect(canWithdraw(patch)).toBe(false)
    }
  })

  it.each([
    [{ change_blocked: true }, 'blocked', '人工核验'],
    [{ wechat_change_enabled: false }, 'paused', '已暂停自助修改'],
    [{ wechat_available: false }, 'unavailable', '微信验证暂不可用'],
    [{ wechat_bound: false }, 'bind', '去绑定微信'],
    [{ change_verified: false }, 'authorize', '微信扫码确认'],
  ])('不能改密时仍可凭原密码提现 %o', async (patch, mode, label) => {
    const status = { ...active, change_verified: true, ...patch }
    expect(canWithdraw(status)).toBe(true)
    expect(paymentMode(status)).toBe(mode)
    const html = await renderModal(PaymentPasswordModal, { status })
    expect(html).toContain(label)
    expect(html).not.toContain('id="payment-new-password"')
  })

  it('首次设置仅验证登录密码，无需微信和重置码，支持继续提现', async () => {
    const html = await renderModal(PaymentPasswordModal, {
      status: { state: 'unset', enabled: true }, continueWithdrawal: true,
    })
    expect(html).toContain('id="payment-login-password"')
    expect(html).not.toContain('id="payment-reset-code"')
    expect(html).toContain('保存并继续提现')
    expect(html).toContain('id="payment-new-password"')
    expect(html).toContain('id="payment-confirm-password"')
  })

  it('管理员发起重置后要求登录密码和重置码，不沿用旧微信确认', async () => {
    const status = { ...active, state: 'reset_required', change_verified: true }
    const html = await renderModal(PaymentPasswordModal, { status })
    expect(html).toContain('id="payment-login-password"')
    expect(html).toContain('id="payment-reset-code"')
    expect(html).toContain('maxlength="12"')
  })

  it('用户扫码并通过服务端核验后才显示改密表单，维护时隐藏', async () => {
    const status = { ...active, change_verified: true }
    const html = await renderModal(PaymentPasswordModal, { status })
    expect(html).not.toContain('id="payment-login-password"')
    expect(html).toContain('id="payment-new-password"')
    const paused = await renderModal(PaymentPasswordModal, { status: { ...status, enabled: false } })
    expect(paused).toContain('提现维护中')
    expect(paused).not.toContain('<form')
  })

  it('管理员须确认用户及原因，默认不可提交，不显示支付密码', async () => {
    const html = await renderModal(AdminPaymentResetModal, {
      enabled: true,
      user: { id: 42, username: '测试用户', payment_password_state: 'set' },
    })
    expect(html).toContain('测试用户 · ID 42')
    expect(html).toContain('id="payment-reset-reason"')
    expect(html).toContain('已核实申请人为该账号本人')
    expect(html).toMatch(/type="submit"[^>]*disabled/)
    expect(html).not.toContain('type="password"')
  })
})
