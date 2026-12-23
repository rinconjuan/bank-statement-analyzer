import { useEffect, useState } from 'react'
import { Category, fetchBudget, saveBudget } from '../../services/api'
import { useLanguage } from '../../contexts/LanguageContext'
import { useDialogs } from '../../contexts/DialogContext'
import { translateCategoryName } from '../../i18n/categories'

const money = (n: number) => new Intl.NumberFormat('es-CO', { style: 'currency', currency: 'COP', maximumFractionDigits: 2 }).format(n)
const periodNow = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}
const previousPeriod = (period: string) => {
  const [y, m] = period.split('-').map(Number)
  const d = new Date(Date.UTC(y, m - 2, 1))
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, '0')}`
}
function eligible(name: string) {
  const words: string[] = name.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').match(/[a-z]+/g) ?? []
  return !words.some(w => ['salario', 'sueldo', 'nomina', 'ingreso', 'ingresos'].includes(w)) &&
    !(words.includes('tarjeta') && words.some(w => ['pago', 'abono', 'pagos', 'abonos'].includes(w)))
}
function displayAmount(raw: string) {
  if (!raw) return ''
  const [whole, fraction] = raw.split('.')
  return (whole || '0').replace(/\B(?=(\d{3})+(?!\d))/g, '.') + (fraction === undefined ? '' : ',' + fraction)
}
function MoneyInput({ value, onChange, disabled, placeholder, label }: {
  value: string; onChange: (v: string) => void; disabled: boolean; placeholder: string; label: string
}) {
  return <div className="flex items-center rounded-lg px-2 gap-1" style={{ background: 'var(--bg-tertiary)', border: '1px solid var(--border)' }}>
    <span className="text-sm" style={{ color: 'var(--text-muted)' }}>$</span>
    <input type="text" inputMode="decimal" aria-label={label} disabled={disabled} placeholder={placeholder}
      value={displayAmount(value)} onChange={e => {
        const raw = e.target.value.replace(/\./g, '').replace(',', '.')
        if (/^\d*(\.\d{0,2})?$/.test(raw)) onChange(raw)
      }}
      className="min-w-0 w-full py-2 text-right font-mono text-sm outline-none"
      style={{ background: 'transparent', color: 'var(--text-primary)' }} />
  </div>
}

export function BudgetView({ categories, initialPeriod }: { categories: Category[]; initialPeriod?: string }) {
  const { lang } = useLanguage()
  const { confirm } = useDialogs()
  const es = lang === 'es'
  const [period, setPeriod] = useState(initialPeriod || periodNow())
  const [salary, setSalary] = useState('')
  const [cardLimit, setCardLimit] = useState('')
  const [limits, setLimits] = useState<Record<number, string>>({})
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [loadFailed, setLoadFailed] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [year, month] = period.split('-').map(Number)
  const years = [...new Set([...Array.from({ length: 11 }, (_, i) => new Date().getFullYear() - 5 + i), year])].sort((a, b) => b - a)
  const months = Array.from({ length: 12 }, (_, i) =>
    new Intl.DateTimeFormat(es ? 'es-CO' : 'en-US', { month: 'long', timeZone: 'UTC' }).format(new Date(Date.UTC(2026, i, 1))))

  useEffect(() => {
    let active = true
    setLoading(true); setError(''); setLoadFailed(false); setMessage(''); setDirty(false)
    fetchBudget(period).then(b => {
      if (!active) return
      setSalary(b.salary == null ? '' : String(b.salary))
      setCardLimit(b.card_limit == null ? '' : String(b.card_limit))
      setLimits(Object.fromEntries(Object.entries(b.limits).map(([id, value]) => [id, String(value)])))
    }).catch(() => {
      if (active) { setLoadFailed(true); setError(es ? 'No se pudo cargar el presupuesto.' : 'Could not load budget.') }
    }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [period, es])

  const allocated = Math.round(Object.values(limits).reduce((sum, v) => sum + (Number(v) || 0), 0) * 100) / 100
  const cap = cardLimit === '' ? null : Number(cardLimit)
  const over = cap != null && allocated > cap
  const valid = [salary, cardLimit, ...Object.values(limits)].every(v => v === '' || (Number.isFinite(Number(v)) && Number(v) >= 0))
  const change = (setter: (v: string) => void) => (v: string) => { setter(v); setDirty(true); setMessage(''); setError('') }
  const changePeriod = async (next: string) => {
    if (next === period) return
    if (!dirty || await confirm({ title: es ? 'Cambiar mes' : 'Change month', message: es ? '¿Descartar los cambios sin guardar?' : 'Discard unsaved changes?' })) setPeriod(next)
  }
  const save = async () => {
    if (!valid || over || (allocated > 0 && cap == null)) return
    setSaving(true); setError(''); setMessage('')
    try {
      const values = Object.fromEntries(Object.entries(limits).filter(([, v]) => v !== '').map(([id, v]) => [id, Number(v)]))
      await saveBudget({ period, salary: salary === '' ? null : Number(salary), card_limit: cap, limits: values })
      setDirty(false); setMessage(es ? 'Presupuesto guardado.' : 'Budget saved.')
    } catch { setError(es ? 'No se pudo guardar el presupuesto.' : 'Could not save budget.') }
    finally { setSaving(false) }
  }
  const copyPrevious = async () => {
    if (dirty && !await confirm({ title: es ? 'Copiar presupuesto' : 'Copy budget', message: es ? '¿Reemplazar los cambios actuales?' : 'Replace current changes?' })) return
    setSaving(true); setError(''); setMessage('')
    try {
      const b = await fetchBudget(previousPeriod(period))
      if (b.salary == null && b.card_limit == null && !Object.keys(b.limits).length) {
        setMessage(es ? 'El mes anterior no tiene presupuesto.' : 'The previous month has no budget.')
      } else {
        setSalary(b.salary == null ? '' : String(b.salary))
        setCardLimit(b.card_limit == null ? '' : String(b.card_limit))
        setLimits(Object.fromEntries(Object.entries(b.limits).map(([id, value]) => [id, String(value)])))
        setDirty(true); setMessage(es ? 'Copiado. Guarda para aplicar los cambios.' : 'Copied. Save to apply changes.')
      }
    } catch { setError(es ? 'No se pudo copiar el mes anterior.' : 'Could not copy previous month.') }
    finally { setSaving(false) }
  }
  const inputStyle = { background: 'var(--bg-tertiary)', color: 'var(--text-primary)', border: '1px solid var(--border)' }
  const panelStyle = { background: 'var(--bg-secondary)', border: '1px solid var(--border)' }
  const disabled = saving || loading || loadFailed
  return <div className="space-y-4">
    <div className="cardinal-section-heading">
      <h2>{es ? 'Presupuesto mensual' : 'Monthly budget'}</h2>
      <p>{es ? 'Distribuye el límite de compras con tarjeta entre tus categorías.' : 'Allocate the card spending limit across categories.'}</p>
    </div>
    <section className="rounded-xl p-4 space-y-4" style={panelStyle}>
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <div className="text-xs mb-1" style={{ color: 'var(--text-secondary)' }}>{es ? 'Periodo' : 'Period'}</div>
          <div className="flex gap-1">
            <select aria-label={es ? 'Mes' : 'Month'} value={month} disabled={saving}
              onChange={e => void changePeriod(`${year}-${String(e.target.value).padStart(2, '0')}`)}
              className="rounded-lg px-3 py-2 text-sm capitalize" style={inputStyle}>
              {months.map((name, i) => <option key={name} value={i + 1}>{name}</option>)}
            </select>
            <select aria-label={es ? 'Año' : 'Year'} value={year} disabled={saving}
              onChange={e => void changePeriod(`${e.target.value}-${String(month).padStart(2, '0')}`)}
              className="rounded-lg px-3 py-2 text-sm" style={inputStyle}>
              {years.map(y => <option key={y} value={y}>{y}</option>)}
            </select>
          </div>
        </div>
        <button type="button" disabled={disabled} onClick={() => void copyPrevious()}
          className="rounded-lg px-3 py-2 text-sm" style={inputStyle}>{es ? 'Copiar mes anterior' : 'Copy previous month'}</button>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 max-w-2xl">
        <label className="text-sm" style={{ color: 'var(--text-secondary)' }}>
          <span className="block mb-1">{es ? 'Salario mensual' : 'Monthly salary'}</span>
          <MoneyInput value={salary} onChange={change(setSalary)} disabled={disabled} placeholder="0" label={es ? 'Salario mensual' : 'Monthly salary'} />
        </label>
        <label className="text-sm" style={{ color: 'var(--text-secondary)' }}>
          <span className="block mb-1">{es ? 'Límite mensual de compras con tarjeta' : 'Monthly card spending limit'}</span>
          <MoneyInput value={cardLimit} onChange={change(setCardLimit)} disabled={disabled} placeholder="0" label={es ? 'Límite de tarjeta' : 'Card limit'} />
        </label>
      </div>
      <div className="flex flex-wrap gap-x-5 gap-y-2 text-sm">
        <span>{es ? 'Asignado a categorías' : 'Allocated to categories'} <strong>{money(allocated)}</strong></span>
        {cap != null && <span style={{ color: over ? '#dc2626' : 'var(--accent-green)' }}>
          {es ? 'Disponible en tarjeta' : 'Card remaining'} <strong>{money(cap - allocated)}</strong>
        </span>}
        {salary !== '' && cap != null && <span style={{ color: 'var(--text-secondary)' }}>
          {es ? 'Salario fuera del límite' : 'Salary outside card limit'} <strong>{money(Number(salary) - cap)}</strong>
        </span>}
      </div>
      <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
        {es ? 'Las categorías forman parte del límite de tarjeta. El pago de la tarjeta no se suma otra vez.' : 'Category limits are included in the card limit. Card repayments are excluded from allocations.'}
      </p>
    </section>
    {loading ? <p>{es ? 'Cargando…' : 'Loading…'}</p> : <section className="rounded-xl p-4" style={panelStyle}>
      <h3 className="font-semibold mb-1">{es ? 'Límites por categoría' : 'Category limits'}</h3>
      <p className="text-xs mb-3" style={{ color: 'var(--text-muted)' }}>
        {es ? 'Vacío significa sin asignar. Cero indica un límite de cero.' : 'Blank means unallocated. Zero sets a zero limit.'}
      </p>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-2 max-w-2xl">
        {categories.filter(c => eligible(c.name)).sort((a, b) => a.name.localeCompare(b.name)).map(cat => {
          const name = translateCategoryName(cat.name, lang)
          return <div key={cat.id} className="grid grid-cols-[minmax(0,1fr)_minmax(100px,136px)] items-center gap-2 rounded-lg p-2"
            style={{ background: 'var(--bg-primary)' }}>
            <span className="text-sm truncate" title={name} style={{ color: 'var(--text-secondary)' }}>{cat.icon} {name}</span>
            <MoneyInput value={limits[cat.id] ?? ''} disabled={disabled} placeholder={es ? 'Sin asignar' : 'Unallocated'}
              label={name} onChange={v => { setLimits(prev => ({ ...prev, [cat.id]: v })); setDirty(true); setMessage(''); setError('') }} />
          </div>
        })}
      </div>
    </section>}
    {(over || (allocated > 0 && cap == null)) && <p role="alert" className="text-sm" style={{ color: '#dc2626' }}>
      {over ? (es ? 'Las categorías superan el límite de tarjeta.' : 'Categories exceed the card limit.')
        : (es ? 'Define el límite de tarjeta para guardar las categorías.' : 'Set a card limit to save category allocations.')}
    </p>}
    {cap != null && salary !== '' && cap > Number(salary) && <p className="text-sm" style={{ color: '#d97706' }}>
      {es ? 'El límite de tarjeta supera el salario indicado.' : 'The card limit exceeds the salary entered.'}
    </p>}
    {error && <p role="alert" style={{ color: '#dc2626' }}>{error}</p>}
    {message && <p role="status" style={{ color: 'var(--accent-green)' }}>{message}</p>}
    <button type="button" disabled={disabled || !dirty || !valid || over || (allocated > 0 && cap == null)}
      onClick={() => void save()} className="rounded-lg px-5 py-2.5 font-semibold disabled:opacity-50"
      style={{ background: 'var(--accent-primary)', color: '#fff' }}>
      {saving ? (es ? 'Procesando…' : 'Processing…') : (es ? 'Guardar presupuesto' : 'Save budget')}
    </button>
  </div>
}
