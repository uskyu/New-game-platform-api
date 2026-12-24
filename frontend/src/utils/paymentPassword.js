// 这里只决定客户端展示。所有支付操作仍由后端按当前开关、用户和会话校验。
export function paymentMode(status) {
  if (!status || !['unset', 'set', 'reset_required'].includes(status.state)) return 'error'
  if (status.enabled !== true) return 'maintenance'
  if (status.state === 'unset') return 'setup'
  if (status.state === 'reset_required') return 'recover'
  if (status.change_blocked) return 'blocked'
  if (!status.wechat_change_enabled) return 'paused'
  if (!status.wechat_available) return 'unavailable'
  if (!status.wechat_bound) return 'bind'
  return status.change_verified === true ? 'change' : 'authorize'
}

export function canWithdraw(status) {
  return status?.enabled === true && status.state === 'set'
}

export function paymentInputError(value) {
  return /^\d{6}$/.test(value) ? '' : '请输入 6 位数字支付密码'
}
