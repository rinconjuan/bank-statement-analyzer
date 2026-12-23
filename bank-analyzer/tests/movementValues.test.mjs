import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from 'typescript'

const source = readFileSync(new URL('../src/components/movements/movementValues.ts', import.meta.url), 'utf8')
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText
const { movementValue } = await import('data:text/javascript;base64,' + Buffer.from(compiled).toString('base64'))

test('uses the recorded payable amount for credit, including zero', () => {
  const credit = { statement_type: 'tarjeta_credito', type: 'Egreso', amount: 8167, cuota_mes: 8166 }
  assert.equal(movementValue(credit, 'purchases'), 8167)
  assert.equal(movementValue(credit, 'payable'), 8166)
  assert.equal(movementValue({ ...credit, cuota_mes: 0 }, 'payable'), 0)
})

test('keeps savings amounts and card payments in both modes', () => {
  const savings = { statement_type: 'cuenta_ahorro', type: 'Egreso', amount: 100, cuota_mes: 0 }
  const payment = { statement_type: 'tarjeta_credito', type: 'Ingreso', es_pago_tarjeta: true, amount: 200, cuota_mes: 0 }
  assert.equal(movementValue(savings, 'payable'), 100)
  assert.equal(movementValue(payment, 'payable'), 200)
})
