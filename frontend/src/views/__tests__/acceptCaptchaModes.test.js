/**
 * 接单验证三档（2026-12-17）前端契约。
 *
 * 口径：后台「无 / 本站图形码 / 第三方人机验证」三选一；
 * 第三方档在点「确认接单」时弹厂商验证框，拿到 ticket 随请求提交；
 * 指定单（order.accept_human_verify_required=false 且 mode=NONE）直接接单；
 * 厂商不可用时服务端熔断降级，前端自动重走图形码流程。
 *
 * 安全底线：app_secret 只允许出现在服务器 .env，任何前端/仓库文件都不能有。
 */
import { readFileSync } from 'node:fs'

import { describe, expect, it } from 'vitest'

const orderDetail = readFileSync(
  new URL('../OrderDetail.vue', import.meta.url),
  'utf8',
)
const adminSettings = readFileSync(
  new URL('../../components/admin/AdminSiteSettings.vue', import.meta.url),
  'utf8',
)
const humanVerifyUtil = readFileSync(
  new URL('../../utils/humanVerify.js', import.meta.url),
  'utf8',
)
const siteSettingSchema = readFileSync(
  new URL(
    '../../../../backend/app/schemas/site_setting.py',
    import.meta.url,
  ),
  'utf8',
)
const orderSchema = readFileSync(
  new URL('../../../../backend/app/schemas/order.py', import.meta.url),
  'utf8',
)
const acceptCaptchaTests = readFileSync(
  new URL('../../../../backend/tests/test_accept_captcha.py', import.meta.url),
  'utf8',
)

describe('接单验证三档契约', () => {
  it('后台提供 无 / 本站图形码 / 第三方人机验证 三个选项', () => {
    expect(adminSettings).toContain("{ value: 'NONE', label: '无' }")
    expect(adminSettings).toContain("{ value: 'SELF_HOSTED', label: '本站图形码' }")
    expect(adminSettings).toContain("{ value: 'THIRD_PARTY', label: '第三方人机验证' }")
    expect(adminSettings).toContain('accept_captcha_mode')
    expect(adminSettings).toContain('human_verify_configured')
  })

  it('详情页按服务端回填的标记决定验证方式', () => {
    expect(orderDetail).toContain('accept_human_verify_required')
    expect(orderDetail).toContain('accept_captcha_required')
    expect(orderDetail).toContain('requestHumanVerifyTicket')
    // 2026-12-18 事故修复：详情页加载后就预加载 hv.js，且脚本加载有超时
    expect(orderDetail).toContain('preloadHumanVerify()')
    expect(humanVerifyUtil).toContain('SCRIPT_LOAD_TIMEOUT_MS')
    expect(humanVerifyUtil).toContain('sdk_timeout')
    // 不自动降级为图形码：后台开着第三方档就必须过第三方验证
    expect(orderDetail).not.toContain("已切换为图形验证码")
    expect(orderDetail).toContain('人机验证服务暂不可用，请稍后重试')
    // 第三方档提交只带 human_ticket，不发图形码字段
    expect(orderDetail).toContain('{ human_ticket: humanTicket }')
    expect(orderDetail).toContain("result.detail?.code === 'human_verify_unavailable'")
    expect(orderDetail).toContain('验证并接单')
  })

  it('前端封装只含公开 appId，绝不含 app_secret', () => {
    expect(humanVerifyUtil).toContain('hv37310283895095bb')
    expect(humanVerifyUtil.toLowerCase()).not.toContain('app_secret')
    expect(humanVerifyUtil.toLowerCase()).not.toContain('siteverify')
    expect(orderDetail.toLowerCase()).not.toContain('app_secret')
    expect(adminSettings.toLowerCase()).not.toContain('app_secret')
  })

  it('后端契约：三档字段 + human_ticket + 指定单豁免', () => {
    expect(siteSettingSchema).toContain('"NONE", "SELF_HOSTED", "THIRD_PARTY"')
    expect(orderSchema).toContain('human_ticket')
    expect(orderSchema).toContain('accept_human_verify_required')
    expect(acceptCaptchaTests).toContain('test_designated_order_skips_accept_captcha')
    expect(acceptCaptchaTests).toContain('test_third_party_unavailable_does_not_fall_back')
  })
})
