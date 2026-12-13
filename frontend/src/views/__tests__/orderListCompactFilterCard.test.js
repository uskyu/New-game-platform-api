import { readFileSync } from 'node:fs'
import { compileScript, parse } from '@vue/compiler-sfc'
import { describe, expect, it } from 'vitest'

const source = readFileSync(new URL('../OrderList.vue', import.meta.url), 'utf8')

describe('我的订单紧凑筛选卡', () => {
  it('把接单/派单切换、发布入口和当前筛选合并在同一张卡片', () => {
    const { descriptor, errors } = parse(source, { filename: 'OrderList.vue' })
    expect(errors).toEqual([])
    expect(() => compileScript(descriptor, { id: 'OrderList.vue' })).not.toThrow()

    const start = source.indexOf('<!-- 双 Tab：我的接单 / 我的派单 -->')
    const end = source.indexOf('<!-- 加载失败', start)
    const filterCard = source.slice(start, end)

    expect(filterCard).toContain('class="surface-card p-4 sm:p-5"')
    expect(filterCard).toContain('我的接单')
    expect(filterCard).toContain('我的派单')
    expect(filterCard).toContain('发布订单')
    expect(filterCard).toContain('id="claim-search"')
    expect(filterCard).toContain('id="claim-status"')
    expect(filterCard).toContain('id="order-search"')
    expect(filterCard).toContain('id="order-status"')
    expect(filterCard).toContain('border-t border-line-1 pt-3')
  })

  it('切换接单/派单时保留各自的搜索和状态筛选', () => {
    expect(source).toContain('v-if="activeTab === \'claims\'" class="grid gap-3 lg:grid-cols-[minmax(0,1fr)_220px_auto]')
    expect(source).toContain('v-else class="grid gap-3 lg:grid-cols-[minmax(0,1fr)_240px_auto]')
    expect(source).toContain('v-model="claimSearch"')
    expect(source).toContain('v-model="claimStatus"')
    expect(source).toContain('v-model="publishedSearch"')
    expect(source).toContain('v-model="selectedStatus"')
  })
})
