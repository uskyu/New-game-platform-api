import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import api from '@/utils/api'
import { useSiteStore } from '@/stores/site'

vi.mock('@/utils/api', () => ({ default: { get: vi.fn(), patch: vi.fn() } }))
vi.mock('@/utils/sound', () => ({ configureSounds: vi.fn() }))

describe('打手主页与大厅开关', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.resetAllMocks()
  })

  it('仅保存选中项，不发送站点整页表单或覆盖他人修改', async () => {
    const site = useSiteStore()
    site.applyVisibility({ claim_history_enabled: true, leaderboard_enabled: true })
    api.patch.mockResolvedValue({ data: { leaderboard_enabled: false, claim_history_enabled: false } })
    expect(await site.updateVisibility('leaderboard_enabled', false)).toEqual({ success: true })
    expect(api.patch).toHaveBeenCalledWith('/admin/site/visibility', { leaderboard_enabled: false })
    expect(site.settings.claim_history_enabled).toBe(true)
    expect(site.settings.leaderboard_enabled).toBe(false)
  })

  it('保存失败时仍显示上次成功保存的状态', async () => {
    const site = useSiteStore()
    site.applyVisibility({ claim_history_enabled: true })
    api.patch.mockRejectedValue(new Error('网络错误'))
    const response = await site.updateVisibility('claim_history_enabled', false)
    expect(response).toEqual({ success: false, error: '网络错误' })
    expect(site.settings.claim_history_enabled).toBe(true)
  })

  it('默认要求售后凭证，允许单独改为选填并实时恢复', async () => {
    const site = useSiteStore()
    expect(site.settings.after_sale_proof_required).toBe(true)
    api.patch.mockResolvedValue({ data: { after_sale_proof_required: false } })
    await site.updateVisibility('after_sale_proof_required', false)
    expect(api.patch).toHaveBeenCalledWith('/admin/site/visibility', { after_sale_proof_required: false })
    expect(site.settings.after_sale_proof_required).toBe(false)
    site.applyVisibility({ after_sale_proof_required: true })
    expect(site.settings.after_sale_proof_required).toBe(true)
  })

  it('WebSocket 通知优先于旧请求，仅接受指定的布尔开关', async () => {
    const site = useSiteStore()
    api.get.mockResolvedValue({ data: { site_name: '平台', claim_history_enabled: true, leaderboard_enabled: true } })
    const pending = site.fetchSettings(true)
    site.applyVisibility({ site_name: '忽略', claim_history_enabled: false, leaderboard_enabled: 'no' })
    await pending
    expect(site.settings).toMatchObject({ site_name: '平台', claim_history_enabled: false, leaderboard_enabled: true })
    site.applyVisibility({ claim_history_enabled: true })
    expect(site.settings.claim_history_enabled).toBe(true)
  })
})
