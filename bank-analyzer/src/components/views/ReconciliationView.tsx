import { useEffect, useState } from 'react'
import { fetchReconciliation, ReconciliationStatement } from '../../services/api'
import { useLanguage } from '../../contexts/LanguageContext'

type Status = ReconciliationStatement['status']
const colors: Record<Status, string> = { verified: '#16a34a', review: '#d97706', difference: '#dc2626' }
const money = (value: number | null) => value == null ? '—' :
  new Intl.NumberFormat('es-CO', { style: 'currency', currency: 'COP', maximumFractionDigits: 2 }).format(value)

export function ReconciliationView() {
  const { lang } = useLanguage()
  const es = lang === 'es'
  const [rows, setRows] = useState<ReconciliationStatement[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [filter, setFilter] = useState<Status | 'all'>('all')
  const [expanded, setExpanded] = useState<number | null>(null)
  const [refresh, setRefresh] = useState(0)
  const labels: Record<Status, string> = {
    verified: es ? 'Saldo conciliado' : 'Balance reconciled',
    review: es ? 'Por revisar' : 'Needs review',
    difference: es ? 'Con diferencia' : 'Difference found',
  }
  useEffect(() => {
    let active = true
    setLoading(true)
    setError(false)
    fetchReconciliation().then(data => { if (active) setRows(data) })
      .catch(() => { if (active) setError(true) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [refresh])

  const monthLabel = (row: ReconciliationStatement) =>
    new Intl.DateTimeFormat(es ? 'es-CO' : 'en-US', { month: 'long', year: 'numeric', timeZone: 'UTC' })
      .format(new Date(Date.UTC(row.year, row.month - 1, 1)))

  return <div className="space-y-5">
    <div className="flex items-start justify-between gap-3">
      <div className="cardinal-section-heading">
        <h2>{es ? 'Conciliación' : 'Reconciliation'}</h2>
        <p>{es ? 'Comprueba los saldos y revisa coincidencias en cada extracto.' : 'Check balances and matching transactions for each statement.'}</p>
      </div>
      <button type="button" onClick={() => setRefresh(n => n + 1)} disabled={loading}
        className="rounded-lg px-3 py-2 text-sm" style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border)', color: 'var(--text-primary)' }}>
        {es ? 'Actualizar' : 'Refresh'}
      </button>
    </div>
    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
      {(['verified', 'review', 'difference'] as const).map(status =>
        <button key={status} type="button" aria-pressed={filter === status}
          onClick={() => setFilter(filter === status ? 'all' : status)}
          className="rounded-xl p-4 text-left" style={{ background: 'var(--bg-secondary)', border: '1px solid ' + (filter === status ? colors[status] : 'var(--border)') }}>
          <span className="text-sm" style={{ color: colors[status] }}>{labels[status]}</span>
          <strong className="block text-2xl mt-1" style={{ color: 'var(--text-primary)' }}>{rows.filter(r => r.status === status).length}</strong>
        </button>)}
    </div>
    {filter !== 'all' && <button type="button" onClick={() => setFilter('all')} className="text-sm" style={{ color: 'var(--accent-primary)' }}>
      {es ? 'Mostrar todos' : 'Show all'}
    </button>}
    <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
      {es ? 'Ahorros compara saldo inicial + ingresos − egresos con saldo final. Crédito queda por revisar porque el pago total no equivale a la suma de cuotas.' : 'Savings compares opening balance + income − expenses with closing balance. Credit requires review because total due differs from the sum of installments.'}
    </p>
    {loading ? <p>{es ? 'Cargando…' : 'Loading…'}</p> : error ? <p role="alert">{es ? 'No se pudo cargar la conciliación.' : 'Could not load reconciliation.'}</p>
      : rows.length === 0 ? <p>{es ? 'No hay extractos cargados.' : 'No statements uploaded.'}</p>
      : <div className="space-y-3">
        {rows.filter(row => filter === 'all' || row.status === filter).map(row =>
          <section key={row.id} className="rounded-xl overflow-hidden" style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border)' }}>
            <button type="button" aria-expanded={expanded === row.id} onClick={() => setExpanded(expanded === row.id ? null : row.id)}
              className="w-full flex items-center justify-between gap-3 p-4 text-left">
              <span>
                <strong style={{ color: 'var(--text-primary)' }}>{monthLabel(row)}</strong>
                <span className="block text-xs mt-1" style={{ color: 'var(--text-muted)' }}>
                  {row.statement_type === 'cuenta_ahorro' ? (es ? 'Ahorros' : 'Savings') : (es ? 'Crédito' : 'Credit')} · {row.bank_name ?? '—'} · {row.file_name}
                </span>
              </span>
              <span className="flex items-center gap-2 text-xs" style={{ color: colors[row.status] }}>
                {labels[row.status]} <span aria-hidden="true">{expanded === row.id ? '▴' : '▾'}</span>
              </span>
            </button>
            {expanded === row.id && <div className="px-4 pb-4 space-y-3" style={{ borderTop: '1px solid var(--border)' }}>
              <div className="grid grid-cols-2 md:grid-cols-3 gap-3 pt-3">
                {[
                  [es ? 'Ingresos' : 'Income', row.income],
                  [es ? 'Egresos' : 'Expenses', row.expenses],
                  ...(row.statement_type === 'cuenta_ahorro' ? [
                    [es ? 'Saldo inicial' : 'Opening balance', row.opening],
                    [es ? 'Saldo final bancario' : 'Bank closing balance', row.closing],
                    [es ? 'Diferencia calculada' : 'Calculated difference', row.difference],
                  ] : [[es ? 'Pago total del extracto' : 'Statement total due', row.total_payment]]),
                ].map(([label, value]) => <div key={String(label)}>
                  <div className="text-xs" style={{ color: 'var(--text-muted)' }}>{label}</div>
                  <strong className="font-mono text-sm" style={{ color: 'var(--text-primary)' }}>{money(value as number | null)}</strong>
                </div>)}
              </div>
              {row.difference == null && <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                {es ? 'No hay saldos inicial y final comparables para verificar este extracto.' : 'Comparable opening and closing balances are unavailable.'}
              </p>}
              <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
                {row.movement_count} {es ? 'movimientos' : 'transactions'}
              </p>
              {row.candidates.length > 0 && <div>
                <h3 className="text-sm font-semibold">{es ? 'Coincidencias para revisar' : 'Matching transactions to review'}</h3>
                {row.candidates.map(c => <div key={c.id} className="flex flex-wrap justify-between gap-2 py-2 text-xs" style={{ borderBottom: '1px solid var(--border)' }}>
                  <span>{c.date} · {c.description}</span>
                  <span>{money(c.amount)} · {es ? 'Ref.' : 'Ref.'} {c.bank_reference ?? '—'}</span>
                </div>)}
              </div>}
            </div>}
          </section>)}
      </div>}
  </div>
}
