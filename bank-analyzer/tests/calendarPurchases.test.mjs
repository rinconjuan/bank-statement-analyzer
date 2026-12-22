import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from 'typescript'

const source = readFileSync(new URL('../src/components/movements/calendarPurchases.ts', import.meta.url), 'utf8')
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText
const { calendarPurchases } = await import('data:text/javascript;base64,' + Buffer.from(compiled).toString('base64'))
const purchase = (id, month_id, cuota_mes, extra = {}) => ({
  id, month_id, date: '06/11/2026', description: 'Blizzard Entertainment',
  amount: 169422, type: 'Egreso', statement_type: 'tarjeta_credito',
  num_cuotas_total: 36, cuota_mes, es_pago_tarjeta: false,
  es_diferido_anterior: cuota_mes === 0, ...extra,
})

test('counts an installment purchase once across statements and prefers the billed row', () => {
  const result = calendarPurchases([purchase(2, 18, 0), purchase(1, 17, 4706)])
  assert.equal(result.length, 1)
  assert.equal(result[0].movement.id, 1)
  assert.equal(result[0].records, 2)
  assert.equal(result[0].movement.amount, 169422)
})

test('preserves separate rows in the same statement and ordinary purchases', () => {
  assert.equal(calendarPurchases([purchase(1, 17, 4706), purchase(2, 17, 4706), purchase(3, 18, 0)]).length, 2)
  assert.equal(calendarPurchases([purchase(1, 17, 10, { num_cuotas_total: 1 }), purchase(2, 18, 10, { num_cuotas_total: 1 })]).length, 2)
})
