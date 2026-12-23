import { useEffect, useMemo, useRef, useState } from 'react'
import { CategoryTrend, CategoryTrendMovement, fetchCategoryTrendDetail } from '../../services/api'
import { useLanguage } from '../../contexts/LanguageContext'
import { translateCategoryName } from '../../i18n/categories'

function amount(value: number) {
  return new Intl.NumberFormat('es-CO', { style: 'currency', currency: 'COP', maximumFractionDigits: 0 }).format(value)
}

export function CategoryComparisonModal({ category, onClose }: { category: CategoryTrend; onClose: () => void }) {
  const { lang } = useLanguage()
  const dialog = useRef<HTMLDialogElement>(null)
  const [rows, setRows] = useState<CategoryTrendMovement[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [end, setEnd] = useState(category.points.length)
  const [range, setRange] = useState<3 | 6 | 12>(3)

  useEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => { if (element?.open) element.close() }
  }, [])

  useEffect(() => {
    let active = true
    setLoading(true)
    setError(false)
    fetchCategoryTrendDetail(category.category_id)
      .then(data => { if (active) setRows(data) })
      .catch(() => { if (active) setError(true) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [category.category_id])

  const grouped = useMemo(() => {
    const result = new Map<string, CategoryTrendMovement[]>()
    for (const row of rows) result.set(row.month, [...(result.get(row.month) ?? []), row])
    return result
  }, [rows])
  const start = Math.max(0, end - range)
  const points = category.points.slice(start, end)

  return <dialog ref={dialog} className="cardinal-comparison"
    aria-labelledby="category-comparison-title"
    onCancel={event => { event.preventDefault(); onClose() }}
    onClick={event => { if (event.target === event.currentTarget) onClose() }}>
    <div className="cardinal-comparison-content">
      <header className="cardinal-comparison-header">
        <div>
          <div className="cardinal-comparison-eyebrow">{lang === 'es' ? 'Comparación mensual' : 'Monthly comparison'}</div>
          <h2 id="category-comparison-title">{category.category_icon} {translateCategoryName(category.category_name, lang)}</h2>
        </div>
        <button type="button" className="cardinal-comparison-close" onClick={onClose}
          aria-label={lang === 'es' ? 'Cerrar' : 'Close'}>×</button>
      </header>
      <div className="cardinal-comparison-toolbar">
        <span>{lang === 'es' ? 'Meses por página' : 'Months per page'}</span>
        <div className="cardinal-comparison-controls">
          {([3, 6, 12] as const).map(n => <button key={n} type="button" aria-pressed={range === n}
            onClick={() => { setRange(n); setEnd(category.points.length) }}>{n}</button>)}
          <button type="button" disabled={start === 0} onClick={() => setEnd(Math.max(1, start))}
            aria-label={lang === 'es' ? 'Meses anteriores' : 'Earlier months'}>‹</button>
          <button type="button" disabled={end >= category.points.length}
            onClick={() => setEnd(Math.min(category.points.length, end + range))}
            aria-label={lang === 'es' ? 'Meses siguientes' : 'Later months'}>›</button>
        </div>
      </div>
      <p className="cardinal-comparison-note">
        {lang === 'es' ? 'Mes de compra. Se suma el valor completo de cada compra una sola vez, sin pagos de tarjeta ni traslados internos.'
          : 'Purchase month. Each purchase is counted once, excluding card repayments and internal transfers.'}
      </p>
      {loading ? <p>{lang === 'es' ? 'Cargando movimientos…' : 'Loading movements…'}</p>
        : error ? <p role="alert">{lang === 'es' ? 'No se pudieron cargar los movimientos.' : 'Could not load movements.'}</p>
        : <div className="cardinal-comparison-grid" style={{ gridTemplateColumns: `repeat(${Math.min(points.length, range) || 1}, minmax(220px, 1fr))` }}>
          {points.map((point, index) => {
            const previous = category.points[start + index - 1]?.total
            const change = previous != null && previous > 0 ? (point.total - previous) / previous * 100 : null
            const movements = grouped.get(point.month) ?? []
            return <section className="cardinal-comparison-month" key={point.month}>
              <h3>{point.label}</h3>
              <div className="cardinal-comparison-total">{amount(point.total)}</div>
              {change != null && <div className="cardinal-comparison-change"
                style={{ color: change > 0 ? 'var(--accent-red)' : 'var(--accent-green)' }}>
                {change > 0 ? '+' : ''}{change.toFixed(1)}% {lang === 'es' ? 'vs. mes anterior' : 'vs. previous month'}
              </div>}
              <div className="cardinal-comparison-list">
                {movements.length === 0 ? <p>{lang === 'es' ? 'Sin movimientos' : 'No movements'}</p> :
                  movements.map(m => <div className="cardinal-comparison-item" key={m.id}>
                    <span>{m.description}</span>
                    <small>{m.date}</small>
                    <strong>{amount(m.amount)}</strong>
                    {m.statement_type === 'tarjeta_credito' && m.cuota_mes > 0 && m.cuota_mes !== m.amount &&
                      <small>{lang === 'es' ? 'Cuota' : 'Installment'} {amount(m.cuota_mes)}</small>}
                  </div>)}
              </div>
            </section>
          })}
        </div>}
    </div>
  </dialog>
}
