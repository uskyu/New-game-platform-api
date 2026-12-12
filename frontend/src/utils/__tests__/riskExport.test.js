/**
 * 嫌疑页证据导出（老板 2026-12-12）。
 *
 * 老板要的是：点「导出证据」→ 弹窗选年月日 → 拿到一个能直接喂给 AI 的
 * xlsx。这里钉死交互契约：
 *   1. 弹窗必须有开始/结束两个日期输入 + 快捷区间；
 *   2. 结束早于开始或超过 93 天时按钮禁用并给出原因；
 *   3. 导出请求带 responseType blob，用 a[download] 保存而不是跳页；
 *   4. 导出成功后展示条数，让人知道导了多少。
 */
import { readFileSync } from 'node:fs'

import { describe, expect, it } from 'vitest'

const source = readFileSync(
  new URL('../../components/admin/AdminRiskBoosters.vue', import.meta.url),
  'utf8',
)

describe('嫌疑页导出交互契约', () => {
  it('工具条上有导出证据入口', () => {
    expect(source).toContain('导出证据')
    expect(source).toContain('@click="openExport"')
  })

  it('弹窗提供开始/结束日期输入（原生 date 控件，可选年月日）', () => {
    expect(source).toContain('id="risk-export-start"')
    expect(source).toContain('id="risk-export-end"')
    expect(source).toContain('type="date"')
  })

  it('提供 7/30/90 天快捷区间', () => {
    expect(source).toContain('setExportPreset(7)')
    expect(source).toContain('setExportPreset(30)')
    expect(source).toContain('setExportPreset(90)')
  })

  it('日期非法或超过 93 天时禁用导出按钮并给原因', () => {
    expect(source).toContain('结束日期不能早于起始日期')
    expect(source).toContain('单次最多导出 93 天')
    expect(source).toContain('Boolean(exportRangeInvalid)')
  })

  it('请求 blob 并用 a[download] 保存，避免 token 丢失或跳页', () => {
    expect(source).toContain("responseType: 'blob'")
    expect(source).toContain('URL.createObjectURL')
    expect(source).toContain('link.download')
    expect(source).toContain('URL.revokeObjectURL')
  })

  it('导出后提示导出了多少条，数据来自响应头', () => {
    expect(source).toContain("response.headers?.['x-export-claims']")
    expect(source).toContain("response.headers?.['x-export-boosters']")
    expect(source).toContain('条接单明细')
  })

  it('弹窗说明里交代了老数据没有 IP 和验证码耗时', () => {
    expect(source).toContain('2026-12-12')
    expect(source).toContain('这两列为空')
  })
})
