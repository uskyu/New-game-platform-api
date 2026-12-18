import { readFileSync } from 'node:fs'
import { compileScript, parse } from '@vue/compiler-sfc'
import { describe, expect, it } from 'vitest'

const walletSource = readFileSync(new URL('../WalletView.vue', import.meta.url), 'utf8')

function compileView(source, id) {
  const { descriptor, errors } = parse(source, { filename: id })
  expect(errors).toEqual([])
  expect(() => compileScript(descriptor, { id })).not.toThrow()
}

describe('钱包页紧凑记录区', () => {
  it('使用一行筛选栏懒加载三类记录，并用短加载条替代多张骨架卡', () => {
    compileView(walletSource, 'WalletView.vue')
    expect(walletSource).toContain("const activeHistoryFilter = ref('transactions')")
    // 2026-12-18：账户记录与交付结算合并为一张卡，下拉筛选改为卡内四页签
    expect(walletSource).toContain('账户与订单')
    expect(walletSource).toContain('WALLET_PANEL_TAB_DEFS')
    expect(walletSource).toContain('@click="switchWalletPanel(tab.id)"')
    for (const label of ['交易中订单', '资金流水', '充值记录', '提现记录']) {
      expect(walletSource).toContain(label)
    }
    expect(walletSource).toContain("walletPanelTab === 'claims'")
    expect(walletSource).toContain('async function loadHistory(')
    expect(walletSource).toContain('const WALLET_HISTORY_PAGE_SIZE = 6')
    expect(walletSource).toContain('wallet-history-progress')
    expect(walletSource).not.toContain('wallet-history-tab-')
    expect(walletSource).toContain("v-if=\"activeHistoryFilter === 'transactions'\"")
    expect(walletSource).toContain("v-else-if=\"activeHistoryFilter === 'recharges'\"")
    expect(walletSource).toContain('v-else>')
    const mounted = walletSource.slice(walletSource.indexOf('onMounted(() =>'), walletSource.indexOf('onUnmounted(() =>'))
    expect(mounted).toContain("loadHistory('transactions', 1)")
    expect(mounted).not.toContain("fetchMyWithdrawals({ page: 1 })")
    expect(mounted).not.toContain("fetchMyRecharges({ page: 1 })")
  })

  it('保留历史记录的状态、详情与分页入口', () => {
    expect(walletSource).toContain('getRechargeStatusMeta(item.status).label')
    expect(walletSource).toContain('item.trade_no ||')
    expect(walletSource).toContain('到账于 {{ formatDateTime(item.paid_at) }}')
    expect(walletSource).toContain('getWithdrawalStatusLabel(item.status)')
    expect(walletSource).toContain('驳回原因：{{ item.reject_reason }}')
    expect(walletSource).toContain('打款流水号：{{ item.payment_reference }}')
    expect(walletSource).toContain('handleTransactionsPage(')
    expect(walletSource).toContain('handleRechargesPage(')
    expect(walletSource).toContain('handleWithdrawalsPage(')
  })

  it('提现表单控件符合移动端最小触控高度，提现表单通过弹层呈现', () => {
    for (const id of [
      'withdraw-amount',
      'withdraw-channel',
      'withdraw-account-name',
      'withdraw-account-no',
    ]) {
      const field = walletSource.slice(walletSource.indexOf(`id="${id}"`) - 40)
      expect(field.slice(0, 280)).toContain('min-h-[44px]')
    }

    expect(walletSource).toContain('v-if="showWithdrawalModal"')
    expect(walletSource).toContain('aria-modal="true" aria-labelledby="withdrawal-modal-title"')
    expect(walletSource).toContain('function openWithdrawal()')
    expect(walletSource).toContain('function closeWithdrawal()')
    expect(walletSource).toContain('watch(showWithdrawalModal')
    expect(walletSource).toContain('ref="withdrawAmountInput"')
    expect(walletSource).toContain('class="surface-card p-4 sm:p-5"')
    // 保证金卡改为顶部中等密度卡（2026-12-18），类名随实现更新
    expect(walletSource).toContain('surface-card border-primary/30 p-3 sm:p-4')
  })

  it('充值、结算与保证金功能仍保留', () => {
    expect(walletSource).toContain('提交申请')
    expect(walletSource).toContain('交付结算中的订单')
    // 保证金管理：顶部摘要卡 + 弹层（转入/转回仍在）
    expect(walletSource).toContain('保证金管理')
    expect(walletSource).toContain('openDepositModal')
    expect(walletSource).toContain('ref="depositModalTrigger"')
    expect(walletSource).toContain('权益 →')
    expect(walletSource).toContain('submitDepositTransfer')
    expect(walletSource).toContain('submitDepositReturn')
  })
})
