import { useState, useMemo } from 'react'
import { Movement, Category, MonthlyBudget } from '../../services/api'
import { MovementRow } from './MovementRow'
import { calendarPurchases } from './calendarPurchases'
import { isSpending, movementValue, ValueMode } from './movementValues'
import { useLanguage } from '../../contexts/LanguageContext'
import { translateCategoryName } from '../../i18n/categories'

interface MovementsTableProps {
  movements: Movement[]
  categories: Category[]
  onFiltersChange: (f: { category_id?: number; type?: string; search?: string }) => void
  onRefresh: () => void
  loading: boolean
  statementType?: string
  statementLabels?: Record<number, string>
  budget?: MonthlyBudget | null
  movementWarnings?: Record<number, string>
}

function formatAmount(n: number): string {
  return new Intl.NumberFormat('es-CO', { style: 'currency', currency: 'COP', maximumFractionDigits: 0 }).format(n)
}

export function MovementsTable({ movements, categories, onFiltersChange, onRefresh, loading, statementLabels = {}, budget, movementWarnings = {}, statementType = 'cuenta_ahorro' }: MovementsTableProps) {
  const { lang, t } = useLanguage()
  const [search, setSearch] = useState('')
  const [catFilters, setCatFilters] = useState<number[]>([])
  const [catOpen, setCatOpen] = useState(false)
  const [amountSort, setAmountSort] = useState<'asc' | 'desc' | null>(null)
  const [valueMode, setValueMode] = useState<ValueMode>('purchases')

  const isCreditCard = statementType === 'tarjeta_credito'

  const handleSearch = (v: string) => { setSearch(v); onFiltersChange({ search: v || undefined }) }
  const toggleCat = (id: number) => {
    setCatFilters(prev => prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id])
  }
  const clearCats = () => setCatFilters([])

  const purchases = useMemo(() => calendarPurchases(movements), [movements])
  const calendarMovements = useMemo(() => purchases.map(p => p.movement), [purchases])
  const purchaseMembers = useMemo(() => new Map(purchases.map(p => [p.movement.id, p.members])), [purchases])
  const visibleMovements = useMemo(() => {
    if (catFilters.length === 0) return calendarMovements
    return calendarMovements.filter(m => catFilters.includes(m.category_id ?? -1))
  }, [calendarMovements, catFilters])

  const sortedMovements = useMemo(() => {
    if (!amountSort) return visibleMovements
    return [...visibleMovements].sort((a, b) =>
      amountSort === 'desc' ? b.amount - a.amount : a.amount - b.amount)
  }, [visibleMovements, amountSort])

  /** Keep category totals available while filtering the table. */
  const categoryTotals = useMemo(() => {
    const map = new Map<number, { id: number; name: string; icon: string; color: string; income: number; expense: number; count: number; expenseCount: number }>()
    for (const m of calendarMovements) {
      if (m.type === 'Egreso' && !isSpending(m)) continue
      if (m.type === 'Ingreso' && m.statement_type === 'tarjeta_credito') continue
      const id = m.category_id ?? -1
      const key = m.category ? translateCategoryName(m.category.name, lang) : t('movements.uncategorized')
      const existing = map.get(id)
      if (existing) {
        if (m.type === 'Ingreso') existing.income += movementValue(m, valueMode)
        else {
          existing.expense += movementValue(m, valueMode)
          existing.expenseCount += 1
        }
        existing.count += 1
      } else {
        map.set(id, {
          id,
          name: key,
          icon: m.category?.icon ?? '📦',
          color: m.category?.color ?? '#94a3b8',
          income: m.type === 'Ingreso' ? movementValue(m, valueMode) : 0,
          expense: m.type === 'Egreso' ? movementValue(m, valueMode) : 0,
          count: 1,
          expenseCount: m.type === 'Egreso' ? 1 : 0,
        })
      }
    }
    for (const cat of categories) {
      if (budget?.limits[cat.id] != null && !map.has(cat.id)) {
        map.set(cat.id, { id: cat.id, name: translateCategoryName(cat.name, lang), icon: cat.icon,
          color: cat.color, income: 0, expense: 0, count: 0, expenseCount: 0 })
      }
    }
    return Array.from(map.values()).sort((a, b) => (b.income + b.expense) - (a.income + a.expense))
  }, [calendarMovements, lang, t, valueMode, categories, budget])

  const grandIncome = useMemo(() => visibleMovements.filter(m => m.type === 'Ingreso' && m.statement_type !== 'tarjeta_credito').reduce((s, m) => s + movementValue(m, valueMode), 0), [visibleMovements, valueMode])
  const grandExpense = useMemo(() => visibleMovements.filter(isSpending).reduce((s, m) => s + movementValue(m, valueMode), 0), [visibleMovements, valueMode])

  return (
    <div className="flex gap-4 items-start">
      {/* ── Main table column ── */}
      <div className="flex flex-col gap-3 flex-1 min-w-0">


        {/* ── Filtros: búsqueda + categorías desplegables ── */}
        {(() => {
          const activeCats = categories.filter(c => catFilters.includes(c.id))
          return (
            <div
              className="rounded-xl overflow-hidden"
              style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border)' }}
            >
              {/* Barra principal */}
              <div className="flex items-center gap-2 px-3 py-2.5">
                <input
                  value={search}
                  onChange={(e) => handleSearch(e.target.value)}
                  placeholder={t('movements.search')}
                  className="text-sm rounded-lg px-3 py-1.5 flex-1"
                  style={{ background: 'var(--bg-tertiary)', color: 'var(--text-primary)', border: '1px solid var(--border)', outline: 'none' }}
                />

                {/* Badges de categorías activas */}
                {activeCats.map(c => (
                  <span
                    key={c.id}
                    className="text-xs px-2.5 py-1 rounded-full font-medium flex items-center gap-1.5 flex-shrink-0"
                    style={{ background: `${c.color}20`, color: c.color, border: `1px solid ${c.color}50` }}
                  >
                    {c.icon}
                    <button
                      onClick={() => toggleCat(c.id)}
                      className="leading-none hover:opacity-60 transition-opacity"
                      style={{ fontSize: 14 }}
                    >×</button>
                  </span>
                ))}

                {/* Botón desplegable */}
                <button
                  onClick={() => setCatOpen(v => !v)}
                  className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg transition-all flex-shrink-0"
                  style={{
                    background: catOpen || catFilters.length > 0 ? 'var(--accent-primary)' : 'var(--bg-tertiary)',
                    color: catOpen || catFilters.length > 0 ? '#fff' : 'var(--text-muted)',
                    border: `1px solid ${catOpen || catFilters.length > 0 ? 'var(--accent-primary)' : 'var(--border)'}`,
                  }}
                >
                  <span>{t('movements.category')}{catFilters.length > 0 ? ` · ${catFilters.length}` : ''}</span>
                  <svg
                    width="10" height="10" viewBox="0 0 10 10" fill="none"
                    style={{ transform: catOpen ? 'rotate(180deg)' : 'none', transition: 'transform 0.15s' }}
                  >
                    <path d="M2 3.5l3 3 3-3" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                </button>
              </div>

              {/* Panel desplegable */}
              {catOpen && (
                <div
                  className="px-3 pb-3"
                  style={{ borderTop: '1px solid var(--border)', paddingTop: '0.625rem' }}
                >
                  <div className="flex flex-wrap gap-1.5">
                    {/* Limpiar todo */}
                    {catFilters.length > 0 && (
                      <button
                        onClick={clearCats}
                        className="text-xs px-3 py-1 rounded-full transition-all"
                        style={{
                          background: 'transparent',
                          color: 'var(--accent-red)',
                          border: '1px solid var(--accent-red)',
                        }}
                      >{t('movements.clear')}</button>
                    )}
                    {categories.map((c) => {
                      const active = catFilters.includes(c.id)
                      return (
                        <button
                          key={c.id}
                          onClick={() => toggleCat(c.id)}
                          className="text-xs px-3 py-1 rounded-full transition-all flex items-center gap-1.5"
                          style={{
                            background: active ? `${c.color}20` : 'transparent',
                            color: active ? c.color : 'var(--text-muted)',
                            border: `1px solid ${active ? `${c.color}60` : 'var(--border)'}`,
                          }}
                        >
                          {active && (
                            <svg width="9" height="9" viewBox="0 0 9 9" fill="none" style={{ flexShrink: 0 }}>
                              <path d="M1.5 4.5l2 2 4-4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
                            </svg>
                          )}
                          {c.icon} {translateCategoryName(c.name, lang)}
                        </button>
                      )
                    })}
                  </div>
                </div>
              )}
            </div>
          )
        })()}

        {/* Table */}
        <div
          className="rounded-xl overflow-hidden"
          style={{ border: '1px solid var(--border)' }}
        >
          {loading ? (
            <div className="flex items-center justify-center py-12" style={{ color: 'var(--text-muted)' }}>
              {t('movements.loading')}
            </div>
          ) : visibleMovements.length === 0 ? (
            <div className="flex items-center justify-center py-12" style={{ color: 'var(--text-muted)' }}>
              {t('movements.empty')}
            </div>
          ) : (
            <div className="overflow-auto max-h-[560px]">
              <table className="w-full text-left">
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border)' }}>
                    <th className="px-4 py-2.5 text-xs font-medium sticky top-0 z-10" style={{ color: 'var(--text-muted)', background: 'var(--bg-tertiary)' }}>{t('mesAMes.colDate')}</th>
                    <th className="px-4 py-2.5 text-xs font-medium sticky top-0 z-10" style={{ color: 'var(--text-muted)', background: 'var(--bg-tertiary)' }}>{t('mesAMes.colDesc')}</th>
                    <th aria-sort={amountSort === 'asc' ? 'ascending' : amountSort === 'desc' ? 'descending' : 'none'} className="px-4 py-2.5 text-xs font-medium text-right sticky top-0 z-10" style={{ color: 'var(--text-muted)', background: 'var(--bg-tertiary)' }}>
                      <button type="button" onClick={() => setAmountSort(v => v === 'desc' ? 'asc' : 'desc')}
                        title={t('movements.sortAmount')} className="inline-flex items-center gap-1 hover:opacity-75">
                        {t('mesAMes.colAmount')} <span aria-hidden="true">{amountSort === 'asc' ? '\u2191' : amountSort === 'desc' ? '\u2193' : '\u2195'}</span>
                      </button>
                    </th>
                    <th className="px-4 py-2.5 text-xs font-medium sticky top-0 z-10" style={{ color: 'var(--text-muted)', background: 'var(--bg-tertiary)' }}>{t('mesAMes.colType')}</th>
                    {isCreditCard && (
                      <th className="px-4 py-2.5 text-xs font-medium text-right sticky top-0 z-10" style={{ color: 'var(--text-muted)', background: 'var(--bg-tertiary)' }}>{t('mesAMes.colInstallment')}</th>
                    )}
                    <th className="px-4 py-2.5 text-xs font-medium sticky top-0 z-10" style={{ color: 'var(--text-muted)', background: 'var(--bg-tertiary)' }}>{t('mesAMes.colCategory')}</th>
                  </tr>
                </thead>
                <tbody>
                  {sortedMovements.map((m) => (
                    <MovementRow key={m.id} movement={m} categories={categories} onUpdated={onRefresh} showCuota={isCreditCard}
                      members={purchaseMembers.get(m.id)} statementLabels={statementLabels}
                      warning={(purchaseMembers.get(m.id) ?? [m]).map(v => movementWarnings[v.id]).find(Boolean)} />
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
        <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
          {visibleMovements.length !== calendarMovements.length
            ? t('movements.countOf', { n: String(visibleMovements.length), total: String(calendarMovements.length) })
            : t('movements.count', { n: String(visibleMovements.length) })}
        </div>
      </div>

      {/* ── Category totals side panel ── */}
      {!loading && movements.length > 0 && (
        <div
          className="rounded-xl p-4 flex-shrink-0"
          style={{
            width: 240,
            background: 'var(--bg-secondary)',
            border: '1px solid var(--border)',
            position: 'sticky',
            top: 0,
          }}
        >
          <div className="text-xs font-semibold mb-3" style={{ color: 'var(--text-secondary)' }}>
            {t('movements.totalsByCat')}
          </div>
          <div className="cardinal-value-tabs" role="group" aria-label={lang === 'es' ? 'Criterio de totales' : 'Totals basis'}>
            <button type="button" aria-pressed={valueMode === 'purchases'} onClick={() => setValueMode('purchases')}>
              {lang === 'es' ? 'Compras mes' : 'Monthly purchases'}
            </button>
            <button type="button" aria-pressed={valueMode === 'payable'} onClick={() => setValueMode('payable')}>
              {lang === 'es' ? 'Cuotas registradas' : 'Recorded installments'}
            </button>
          </div>
          <p className="cardinal-value-hint">
            {valueMode === 'purchases'
              ? (lang === 'es' ? 'Compras por fecha. Los pagos de tarjeta se excluyen del gasto para evitar duplicados.' : 'Purchases by date. Card repayments are excluded from spending to avoid double counting.')
              : (lang === 'es' ? 'Cuota registrada de estas compras. El pago total se consulta en el extracto de crédito.' : 'Recorded installment for these purchases. See the credit statement for the total payment.')}
          </p>
          {budget?.salary != null && <p className="text-xs mb-2" style={{ color: 'var(--text-secondary)' }}>
            {lang === 'es' ? 'Salario mensual' : 'Monthly salary'} · {formatAmount(budget.salary)}
          </p>}
          {budget && Object.keys(budget.limits).length > 0 && <p className="text-xs mb-2" style={{ color: 'var(--text-muted)' }}>
            {lang === 'es' ? 'Las barras comparan todas las compras del mes con el límite.' : 'Bars compare all monthly purchases with the limit.'}
          </p>}
          <div className="flex flex-col gap-2 overflow-y-auto" style={{ maxHeight: 420 }}>
            {categoryTotals.map((cat) => (
              <button type="button" key={cat.id}
                aria-pressed={catFilters.length === 1 && catFilters[0] === cat.id}
                onClick={() => setCatFilters(prev => prev.length === 1 && prev[0] === cat.id ? [] : [cat.id])}
                className="min-w-0 text-left rounded-lg px-1.5 py-1 transition-colors hover:bg-white/5"
                style={{ background: catFilters.includes(cat.id) ? 'var(--bg-tertiary)' : 'transparent',
                  border: `1px solid ${catFilters.includes(cat.id) ? cat.color : 'transparent'}` }}>
                <div className="flex items-center gap-1.5 mb-0.5">
                  <span className="flex-shrink-0 rounded-full" style={{ width: 7, height: 7, background: cat.color }} />
                  <span className="text-xs truncate flex-1" style={{ color: 'var(--text-secondary)' }} title={cat.name}>
                    {cat.icon} {cat.name}
                  </span>
                </div>
                <div className="flex gap-2 pl-3.5">
                  {cat.income > 0 && (
                    <span className="text-xs font-medium" style={{ color: 'var(--accent-green)' }}>
                      +{formatAmount(cat.income)}
                    </span>
                  )}
                  {cat.expenseCount > 0 && (
                    <span className="text-xs font-medium" style={{ color: 'var(--accent-red)' }}>
                      -{formatAmount(cat.expense)}
                    </span>
                  )}
                </div>
                {budget?.limits[cat.id] != null && (() => {
                  const limit = budget.limits[cat.id]
                  const spent = budget.spent?.[cat.id] ?? 0
                  const ratio = limit > 0 ? spent / limit : spent > 0 ? 1 : 0
                  const over = spent > limit
                  const color = over ? '#dc2626' : ratio >= 0.8 ? '#d97706' : 'var(--accent-primary)'
                  return <div className="pl-3.5 mt-1.5">
                    <div className="h-1.5 rounded-full overflow-hidden" style={{ background: 'var(--bg-tertiary)' }}
                      role="progressbar" aria-label={lang === 'es' ? 'Uso del presupuesto' : 'Budget usage'}
                      aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.min(100, Math.round(ratio * 100))}>
                      <div className="h-full rounded-full" style={{ width: `${Math.min(100, ratio * 100)}%`, background: color }} />
                    </div>
                    <div className="text-xs mt-1" style={{ color: over ? '#dc2626' : 'var(--text-muted)' }}>
                      {formatAmount(spent)} / {formatAmount(limit)}
                      {over && ` · +${formatAmount(spent - limit)}`}
                    </div>
                  </div>
                })()}
              </button>
            ))}
          </div>
          {/* Totals divider */}
          {catFilters.length > 0 && (
            <button type="button" onClick={clearCats} className="mt-2 text-xs" style={{ color: 'var(--accent-primary)' }}>
              {t('movements.clear')}
            </button>
          )}
          <div className="mt-3 pt-3 flex flex-col gap-1" style={{ borderTop: '1px solid var(--border)' }}>
            {grandIncome > 0 && (
              <div className="flex items-center justify-between">
                <span className="text-xs" style={{ color: 'var(--text-muted)' }}>{t('movements.incomeLabel')}</span>
                <span className="text-xs font-semibold" style={{ color: 'var(--accent-green)' }}>
                  {formatAmount(grandIncome)}
                </span>
              </div>
            )}
            {grandExpense > 0 && (
              <div className="flex items-center justify-between">
                <span className="text-xs" style={{ color: 'var(--text-muted)' }}>{t('movements.expensesLabel')}</span>
                <span className="text-xs font-semibold" style={{ color: 'var(--accent-red)' }}>
                  {formatAmount(grandExpense)}
                </span>
              </div>
            )}
            <div className="flex items-center justify-between mt-0.5">
              <span className="text-xs font-semibold" style={{ color: 'var(--text-secondary)' }}>{t('movements.balanceLabel')}</span>
              <span
                className="text-xs font-bold"
                style={{ color: grandIncome - grandExpense >= 0 ? 'var(--accent-green)' : 'var(--accent-red)' }}
              >
                {formatAmount(grandIncome - grandExpense)}
              </span>
            </div>
          </div>
          <div className="mt-1 text-xs text-right" style={{ color: 'var(--text-muted)' }}>
            {visibleMovements.length} {lang === 'es' ? 'movimientos visibles' : 'visible movements'}
          </div>
        </div>
      )}
    </div>
  )
}
