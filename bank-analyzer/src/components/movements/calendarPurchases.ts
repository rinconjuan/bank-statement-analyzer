import type { Movement } from '../../services/api'

// A credit purchase can appear again in a later statement as an installment.
// Match across statements only. Preserve repeated rows within each statement.
export function calendarPurchases(movements: Movement[]): { movement: Movement; records: number; members: Movement[] }[] {
  const groups: { movement: Movement; records: number; members: Movement[]; statements: Set<number> }[] = []
  const byKey = new Map<string, typeof groups>()
  for (const movement of movements) {
    if (movement.statement_type !== 'tarjeta_credito' || movement.es_pago_tarjeta || (movement.num_cuotas_total ?? 0) <= 1) {
      groups.push({ movement, records: 1, members: [movement], statements: new Set([movement.month_id]) })
      continue
    }
    const name = movement.description.normalize('NFC').toLowerCase().trim().replace(/\s+/g, ' ')
    const key = JSON.stringify([movement.date, name, movement.amount, movement.type, movement.num_cuotas_total])
    const candidates = byKey.get(key) ?? []
    const group = candidates.find(item => !item.statements.has(movement.month_id) &&
      (!movement.bank_reference || !item.movement.bank_reference || movement.bank_reference === item.movement.bank_reference))
    if (group) {
      group.records++
      group.members.push(movement)
      group.statements.add(movement.month_id)
      const score = (m: Movement) => (m.cuota_mes > 0 ? 2 : 0) + (!m.es_diferido_anterior ? 1 : 0)
      if (score(movement) > score(group.movement)) group.movement = movement
    } else {
      const entry = { movement, records: 1, members: [movement], statements: new Set([movement.month_id]) }
      groups.push(entry)
      candidates.push(entry)
      byKey.set(key, candidates)
    }
  }
  return groups
}
