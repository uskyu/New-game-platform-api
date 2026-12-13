/**
 * Restore the single order-list search field from the current and legacy URL
 * query keys. Older links stored order content and boss ID in separate keys;
 * the unified search treats every whitespace-delimited term independently.
 */
export function restoreOrderListSearch(query, contentKey, legacyBossKey) {
  const values = [query?.[contentKey], query?.[legacyBossKey]]
  const terms = values
    .flatMap((value) => (Array.isArray(value) ? value : [value]))
    .flatMap((value) => String(value ?? '').trim().split(/\s+/))
    .filter(Boolean)

  return [...new Set(terms)].join(' ')
}
