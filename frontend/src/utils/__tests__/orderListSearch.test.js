import { describe, expect, it } from 'vitest'

import { restoreOrderListSearch } from '../orderListSearch'

describe('unified order-list search query restore', () => {
  it('merges legacy order-content and boss-ID query keys into one visible search', () => {
    expect(restoreOrderListSearch(
      { game: '订单 #42', boss: 'Boss-Alpha' },
      'game',
      'boss',
    )).toBe('订单 #42 Boss-Alpha')

    expect(restoreOrderListSearch(
      { claim_q: '王者荣耀', claim_boss: 'BOSS-021' },
      'claim_q',
      'claim_boss',
    )).toBe('王者荣耀 BOSS-021')
  })

  it('keeps a canonical single-key query and deduplicates repeated legacy terms', () => {
    expect(restoreOrderListSearch(
      { game: '  Boss-Alpha ', boss: ['Boss-Alpha', ''] },
      'game',
      'boss',
    )).toBe('Boss-Alpha')
  })
})
