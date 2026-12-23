import type { Movement } from '../../services/api'

export type ValueMode = 'purchases' | 'payable'

export function isSpending(movement: Movement): boolean {
  if (movement.type !== 'Egreso' || movement.es_pago_tarjeta) return false
  const description = movement.description.toLowerCase()
  if (['bolsillo', 'traslado rendimientos', 'abono rendimientos netos'].some(word => description.includes(word))) return false
  if (movement.statement_type === 'cuenta_ahorro' &&
    ['falabella', 'cmr', 'pago tarj', 'tarj. credito', 'tarjeta credito'].some(word => description.includes(word))) return false
  return true
}

// The calendar view already groups repeated installment records into purchases.
// Savings movements and card payments have no installment value.
export function movementValue(movement: Movement, mode: ValueMode): number {
  if (mode === 'purchases' || movement.statement_type !== 'tarjeta_credito' || movement.es_pago_tarjeta || movement.type === 'Ingreso') {
    return movement.amount
  }
  return movement.cuota_mes ?? 0
}
