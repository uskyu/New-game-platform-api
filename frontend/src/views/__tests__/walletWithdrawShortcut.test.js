import { readFileSync } from 'node:fs'
import { compileScript, parse } from '@vue/compiler-sfc'
import { describe, expect, it } from 'vitest'

const walletSource = readFileSync(new URL('../WalletView.vue', import.meta.url), 'utf8')

function compileView(source, id) {
  const { descriptor, errors } = parse(source, { filename: id })
  expect(errors).toEqual([])
  expect(() => compileScript(descriptor, { id })).not.toThrow()
}

describe('钱包页申请提现弹层入口', () => {
  it('compiles WalletView', () => {
    compileView(walletSource, 'WalletView.vue')
  })

  it('hero 区域用高对比按钮打开申请提现弹层', () => {
    expect(walletSource).toContain('@click="openWithdrawal"')
    const buttonIndex = walletSource.indexOf('@click="openWithdrawal"')
    const button = walletSource.slice(buttonIndex - 400, buttonIndex + 160)
    expect(button).toContain('btn-primary')
    expect(button).toContain('申请提现')
    expect(walletSource).toContain('class="modal-card modal-sheet !max-w-[560px]"')
    expect(walletSource).toContain('@click.self="closeWithdrawal"')
  })

  it('弹层保留原始验证、额度提示与二维码控件', () => {
    expect(walletSource).toContain('validateWithdrawForm()')
    expect(walletSource).toContain('withdrawQuotaNotice.blocked')
    expect(walletSource).toContain('afterSaleWithdrawBlocked')
    expect(walletSource).toContain('handleQrcodeChange')
    expect(walletSource.match(/{{ withdrawQuotaNotice.text }}/g)).toHaveLength(1)
    expect(walletSource).not.toContain('describeRefreshRule(walletStore.quota)')
  })
})
