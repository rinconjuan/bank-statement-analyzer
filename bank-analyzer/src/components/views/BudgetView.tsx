import { useEffect, useState } from 'react'
import { Category, fetchBudget, saveBudget } from '../../services/api'
import { useLanguage } from '../../contexts/LanguageContext'
import { translateCategoryName } from '../../i18n/categories'
import { useDialogs } from '../../contexts/DialogContext'

const format = (n: number) => new Intl.NumberFormat('es-CO', { style: 'currency', currency: 'COP', maximumFractionDigits: 0 }).format(n)
const currentPeriod = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}
const previousPeriod = (period: string) => {
  const [year, month] = period.split('-').map(Number)
  const d = new Date(Date.UTC(year, month - 2, 1))
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, '0')}`
}

export function BudgetView({ categories, initialPeriod }: { categories: Category[]; initialPeriod?: string }) {
  const { lang } = useLanguage()
  const { confirm } = useDialogs()
  const es = lang === 'es'
  const [period, setPeriod] = useState(initialPeriod || currentPeriod())
  const [salary, setSalary] = useState('')
  const [limits, setLimits] = useState<Record<number, string>>({})
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [loadFailed, setLoadFailed] = useState(false)

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')
    setLoadFailed(false)
    setMessage('')
    setDirty(false)
    fetchBudget(period).then(b => {
      if (!active) return
      setSalary(b.salary == null ? '' : String(b.salary))
      setLimits(Object.fromEntries(Object.entries(b.limits).map(([id, value]) => [id, String(value)])))
    }).catch(() => { if (active) { setLoadFailed(true); setError(es ? 'No se pudo cargar el presupuesto.' : 'Could not load budget.') } })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [period, es])

  const allocated = Object.values(limits).reduce((sum, v) => sum + (Number(v) || 0), 0)
  const valid = [salary, ...Object.values(limits)].every(v => v === '' || (Number.isFinite(Number(v)) && Number(v) >= 0))
  const save = async () => {
    if (!valid) return
    setSaving(true)
    setError('')
    setMessage('')
    try {
      const values = Object.fromEntries(Object.entries(limits).filter(([, v]) => v !== '').map(([id, v]) => [id, Number(v)]))
      await saveBudget({ period, salary: salary === '' ? null : Number(salary), limits: values })
      setDirty(false)
      setMessage(es ? 'Presupuesto guardado.' : 'Budget saved.')
    } catch { setError(es ? 'No se pudo guardar el presupuesto.' : 'Could not save budget.') }
    finally { setSaving(false) }
  }
  const copyPrevious = async () => {
    setSaving(true)
    setError('')
    setMessage('')
    try {
      const b = await fetchBudget(previousPeriod(period))
      if (b.salary == null && !Object.keys(b.limits).length) {
        setMessage(es ? 'El mes anterior no tiene presupuesto.' : 'The previous month has no budget.')
        return
      }
      setSalary(b.salary == null ? '' : String(b.salary))
      setLimits(Object.fromEntries(Object.entries(b.limits).map(([id, value]) => [id, String(value)])))
      setDirty(true)
      setMessage(es ? 'Copiado. Guarda para aplicar los cambios.' : 'Copied. Save to apply changes.')
    } catch { setError(es ? 'No se pudo copiar el mes anterior.' : 'Could not copy previous month.') }
    finally { setSaving(false) }
  }
  const inputStyle = { background: 'var(--bg-tertiary)', color: 'var(--text-primary)', border: '1px solid var(--border)' }
  return <div className="space-y-5">
    <div className="cardinal-section-heading">
      <h2>{es ? 'Presupuesto mensual' : 'Monthly budget'}</h2>
      <p>{es ? 'Define tu salario y el límite de gasto para cada categoría.' : 'Set your salary and spending limits for each category.'}</p>
    </div>
    <section className="rounded-xl p-4 space-y-4" style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border)' }}>
      <div className="flex flex-wrap items-end gap-4">
        <label className="text-sm" style={{ color: 'var(--text-secondary)' }}>
          {es ? 'Mes' : 'Month'}
          <input type="month" value={period} disabled={saving} onChange={async e => {
            const next = e.target.value
            if (next && (!dirty || await confirm({ title: es ? 'Cambiar mes' : 'Change month', message: es ? '¿Descartar los cambios sin guardar?' : 'Discard unsaved changes?' }))) setPeriod(next)
          }} className="block rounded-lg px-3 py-2 mt-1" style={inputStyle} />
        </label>
        <label className="text-sm" style={{ color: 'var(--text-secondary)' }}>
          {es ? 'Salario mensual (COP)' : 'Monthly salary (COP)'}
          <input type="number" min="0" step="0.01" disabled={saving || loading || loadFailed} value={salary} onChange={e => { setSalary(e.target.value); setDirty(true); setMessage('') }}
            placeholder="0" className="block rounded-lg px-3 py-2 mt-1" style={inputStyle} />
        </label>
        <button type="button" disabled={loading || saving || loadFailed} onClick={async () => {
          if (!dirty || await confirm({ title: es ? 'Copiar presupuesto' : 'Copy budget', message: es ? '¿Reemplazar los cambios actuales con el mes anterior?' : 'Replace current changes with the previous month?' })) void copyPrevious()
        }} className="rounded-lg px-3 py-2 text-sm" style={inputStyle}>{es ? 'Copiar mes anterior' : 'Copy previous month'}</button>
      </div>
      <div className="flex flex-wrap gap-5 text-sm">
        <span>{es ? 'Límites asignados' : 'Allocated limits'} <strong>{format(allocated)}</strong></span>
        {salary !== '' && <span style={{ color: Number(salary) - allocated < 0 ? '#dc2626' : 'var(--accent-green)' }}>
          {es ? 'Sin asignar' : 'Unallocated'} <strong>{format(Number(salary) - allocated)}</strong>
        </span>}
      </div>
    </section>
    {loading ? <p>{es ? 'Cargando…' : 'Loading…'}</p> : <section className="rounded-xl p-4" style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border)' }}>
      <h3 className="font-semibold mb-3">{es ? 'Límites por categoría' : 'Category limits'}</h3>
      <p className="text-xs mb-3" style={{ color: 'var(--text-muted)' }}>
        {es ? 'Deja vacío para no establecer límite. Cero indica que no quieres gastar en esa categoría.' : 'Leave blank for no limit. Zero means no spending in that category.'}
      </p>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {[...categories].sort((a, b) => a.name.localeCompare(b.name)).map(cat => <label key={cat.id}
          className="flex items-center justify-between gap-2 rounded-lg p-2" style={{ background: 'var(--bg-primary)' }}>
          <span className="text-sm" style={{ color: 'var(--text-secondary)' }}>{cat.icon} {translateCategoryName(cat.name, lang)}</span>
          <input type="number" min="0" step="0.01" disabled={saving || loadFailed} placeholder={es ? 'Sin límite' : 'No limit'} value={limits[cat.id] ?? ''}
            onChange={e => { setLimits(prev => ({ ...prev, [cat.id]: e.target.value })); setDirty(true); setMessage('') }}
            className="w-32 rounded-lg px-2 py-1.5 text-sm" style={inputStyle} />
        </label>)}
      </div>
    </section>}
    {error && <p role="alert" style={{ color: '#dc2626' }}>{error}</p>}
    {message && <p role="status" style={{ color: 'var(--accent-green)' }}>{message}</p>}
    <button type="button" disabled={loading || saving || loadFailed || !dirty || !valid} onClick={() => void save()}
      className="rounded-lg px-5 py-2.5 font-semibold disabled:opacity-50" style={{ background: 'var(--accent-primary)', color: '#fff' }}>
      {saving ? (es ? 'Procesando…' : 'Processing…') : (es ? 'Guardar presupuesto' : 'Save budget')}
    </button>
  </div>
}
