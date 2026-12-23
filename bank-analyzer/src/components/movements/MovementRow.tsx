import { useState } from 'react'
import { Movement, Category, updateMovement, createCategory, deleteMovement } from '../../services/api'
import { useLanguage } from '../../contexts/LanguageContext'
import { translateCategoryName } from '../../i18n/categories'
import { useThemeColors, hexAlpha } from '../../hooks/useThemeColors'
import { CategoryIconPicker } from '../settings/CategoryIconPicker'
import { useDialogs } from '../../contexts/DialogContext'

interface MovementRowProps {
  movement: Movement
  categories: Category[]
  onUpdated: () => void
  showCuota?: boolean
  members?: Movement[]
  statementLabels?: Record<number, string>
  warning?: string
}

function formatAmount(n: number): string {
  return new Intl.NumberFormat('es-CO', { style: 'currency', currency: 'COP', maximumFractionDigits: 0 }).format(n)
}

export function MovementRow({ movement, categories, onUpdated, showCuota = false, members = [movement], statementLabels = {}, warning }: MovementRowProps) {
  const { lang, t } = useLanguage()
  const { confirm, choose } = useDialogs()
  const [editing, setEditing] = useState(false)
  const [selectedCat, setSelectedCat] = useState<number | null>(movement.category_id)
  const [note, setNote] = useState(movement.note ?? '')
  const [saving, setSaving] = useState(false)
  const [applyMatching, setApplyMatching] = useState(true)
  const [creating, setCreating] = useState(false)
  const [newName, setNewName] = useState('')
  const [newIcon, setNewIcon] = useState('📦')
  const [createdCategory, setCreatedCategory] = useState<Category | null>(null)
  const [error, setError] = useState<string | null>(null)

  const colors = useThemeColors()
  const isIncome = movement.type === 'Ingreso'

  // Determinar el estado visual del movimiento para tarjeta de crédito
  const isPendingDeferred = showCuota &&
    !movement.es_pago_tarjeta &&
    !movement.es_diferido_anterior &&
    movement.cuota_mes === 0 &&
    !(movement.num_cuotas_actual === 1 && movement.num_cuotas_total === 1) &&
    movement.type === 'Egreso'
  // → compra que ocurrió este mes pero se cobra después

  const isActiveDeferred = showCuota &&
    movement.es_diferido_anterior
  // → compra de un mes anterior que se cobra ahora

  const handleSave = async () => {
    setSaving(true)
    try {
      const changed = selectedCat !== movement.category_id
      await updateMovement(movement.id, {
        ...(changed ? { category_id: selectedCat, apply_to_matching: applyMatching } : {}),
        note: note || null,
      })
      setEditing(false)
      onUpdated()
    } catch (err) {
      setError(err instanceof Error ? err.message : (lang === 'es' ? 'No se pudo guardar' : 'Could not save'))
    } finally {
      setSaving(false)
    }
  }

  const handleCreate = async () => {
    if (!newName.trim()) return
    setSaving(true)
    setError(null)
    try {
      const category = await createCategory({ name: newName.trim(), keywords: [], color: '#6366f1', icon: newIcon })
      setCreatedCategory(category)
      setSelectedCat(category.id)
      setCreating(false)
      setNewName('')
      setNewIcon('📦')
      window.dispatchEvent(new Event('categories-changed'))
    } catch (err) {
      setError(err instanceof Error ? err.message : (lang === 'es' ? 'No se pudo crear la categoría' : 'Could not create category'))
    } finally { setSaving(false) }
  }

  const handleDelete = async () => {
    let target = movement.id
    let source = statementLabels[movement.month_id] ?? String(movement.month_id)
    if (members.length > 1) {
      const selected = await choose({
        title: lang === 'es' ? 'Seleccionar registro' : 'Select record',
        message: lang === 'es' ? 'Elige el extracto del que deseas eliminar el registro.' : 'Choose the statement from which to delete the record.',
        choices: members.map(m => ({
          value: String(m.id),
          label: `${statementLabels[m.month_id] ?? m.month_id} · ${formatAmount(m.cuota_mes || 0)}`,
        })),
      })
      if (selected === null) return
      target = Number(selected)
      const member = members.find(m => m.id === target)
      if (!member) return
      source = statementLabels[member.month_id] ?? String(member.month_id)
    }
    const approved = await confirm({
      title: lang === 'es' ? 'Eliminar movimiento' : 'Delete movement',
      message: lang === 'es'
        ? `¿Eliminar el registro de "${movement.description}" del extracto ${source}? Los demás registros se conservarán. Esta acción no se puede deshacer.`
        : `Delete "${movement.description}" from statement ${source}? Other records will remain. This cannot be undone.`,
      danger: true,
      confirmLabel: lang === 'es' ? 'Eliminar' : 'Delete',
    })
    if (!approved) return
    setSaving(true)
    setError(null)
    try {
      await deleteMovement(target)
      onUpdated()
    } catch (err) {
      setError(err instanceof Error ? err.message : (lang === 'es' ? 'No se pudo eliminar' : 'Could not delete'))
    } finally { setSaving(false) }
  }

  const cat = movement.category

  return (
    <tr className="cardinal-movement-row" data-income={isIncome} style={{ borderBottom: '1px solid var(--border)', opacity: isPendingDeferred ? 0.55 : 1 }}>
      <td className="px-4 py-2.5 text-xs font-mono" style={{ color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>
        {movement.date}
      </td>
      <td className="px-4 py-2.5 text-sm max-w-xs">
        <div className="truncate" style={{ color: 'var(--text-primary)' }} title={movement.description}>
          {movement.description}
        </div>
        {warning && <div className="text-xs mt-1" style={{ color: '#d97706' }}>⚠ {warning}</div>}
        {members.length > 1 && <div className="text-xs mt-1" style={{ color: 'var(--text-muted)' }}>
          {lang === 'es' ? `Una compra · ${members.length} registros en extractos` : `One purchase · ${members.length} statement records`}
        </div>}
        {movement.note && (
          <div className="text-xs truncate mt-0.5" style={{ color: 'var(--text-muted)' }}>{movement.note}</div>
        )}
      </td>
      <td
        className="px-4 py-2.5 text-right text-sm font-mono font-medium"
        style={{
          color: isIncome ? 'var(--accent-green)' : 'var(--accent-red)',
          opacity: isPendingDeferred ? 0.7 : 1,
        }}
        title={
          isPendingDeferred
            ? movement.num_cuotas_total && movement.num_cuotas_total > 1
              ? t('movement.ttipTotalInstallments', { n: String(movement.num_cuotas_total) })
              : t('movement.ttipNextStatement')
            : isActiveDeferred
            ? t('movement.ttipOriginalAmount', { amount: formatAmount(movement.amount) })
            : undefined
        }
      >
        {isIncome ? '+' : '-'}{formatAmount(movement.amount)}
      </td>
      <td className="px-4 py-2.5 text-xs">
        {showCuota && movement.es_pago_tarjeta ? (
          <span
            className="px-2 py-0.5 rounded-full text-xs"
            style={{ background: hexAlpha(colors.accentPrimary, 0.15), color: colors.accentPrimary }}
          >
            {t('movement.cardPayment')}
          </span>
        ) : (
          <span
            className="px-2 py-0.5 rounded-full text-xs"
            style={{ background: isIncome ? hexAlpha(colors.accentGreen, 0.15) : hexAlpha(colors.accentRed, 0.15), color: isIncome ? colors.accentGreen : colors.accentRed }}
          >
            {movement.type}
          </span>
        )}
      </td>
      {showCuota && (
        <td className="px-4 py-2.5 text-right text-xs font-mono whitespace-nowrap">
          {movement.es_pago_tarjeta ? (
            <span
              className="px-2 py-0.5 rounded-full text-xs"
              style={{ background: 'rgba(79,127,255,0.15)', color: 'var(--accent-primary)' }}
            >
              {t('movement.paidBadge')}
            </span>
          ) : isPendingDeferred ? (
            // Compra registrada este mes pero cuota se cobra después
            <span
              className="px-2 py-0.5 rounded-full text-xs"
              title={
                movement.num_cuotas_total && movement.num_cuotas_total > 1
                  ? t('movement.installmentsDesc', { n: String(movement.num_cuotas_total), amount: formatAmount(movement.amount / movement.num_cuotas_total) })
                  : t('movement.nextStatementDesc')
              }
              style={{ background: hexAlpha(colors.accentAmber, 0.15), color: colors.accentAmber, cursor: 'help' }}
            >
              {movement.num_cuotas_total && movement.num_cuotas_total > 1
                ? t('movement.numInstallments', { n: String(movement.num_cuotas_total) })
                : t('movement.nextStatement')}
            </span>
          ) : isActiveDeferred ? (
            // Compra de mes anterior que se cobra ahora
            <div className="flex flex-col items-end gap-0.5">
              <span
                className="px-2 py-0.5 rounded-full text-xs"
                title={t('movement.deferredTitle', { date: movement.date })}
                style={{ background: hexAlpha(colors.textSecondary, 0.15), color: colors.textSecondary, cursor: 'help' }}
              >
                {t('movement.deferred')}
              </span>
              {movement.cuota_mes > 0 && (
                <span style={{ color: 'var(--accent-green)', fontSize: 11 }}>
                  {formatAmount(movement.cuota_mes)}
                </span>
              )}
            </div>
          ) : movement.cuota_mes > 0 ? (
            <span style={{ color: 'var(--accent-green)' }}>
              {formatAmount(movement.cuota_mes)}
            </span>
          ) : (
            <span style={{ color: 'var(--text-muted)' }}>—</span>
          )}
        </td>
      )}
      <td className="px-4 py-2.5 cardinal-movement-category">
        {editing ? (
          <div className="flex flex-col gap-2 min-w-48">
            <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedCat ?? ''}
              onChange={(e) => setSelectedCat(e.target.value ? Number(e.target.value) : null)}
              className="text-xs rounded px-2 py-1 w-32"
              style={{ background: 'var(--bg-tertiary)', color: 'var(--text-primary)', border: '1px solid var(--border)' }}
            >
              <option value="">{t('movements.uncategorized')}</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>{c.icon} {translateCategoryName(c.name, lang)}</option>
              ))}
              {createdCategory && !categories.some(c => c.id === createdCategory.id) &&
                <option value={createdCategory.id}>{createdCategory.icon} {createdCategory.name}</option>}
            </select>
            <button type="button" onClick={() => { setCreating(!creating); setError(null) }}
              className="text-xs px-2 py-1 rounded" style={{ background: 'var(--bg-tertiary)', color: 'var(--text-primary)' }}>
              {lang === 'es' ? '+ Nueva categoría' : '+ New category'}
            </button>
            <input
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder={t('movement.notePlaceholder')}
              className="text-xs rounded px-2 py-1 w-28"
              style={{ background: 'var(--bg-tertiary)', color: 'var(--text-primary)', border: '1px solid var(--border)' }}
            />
            <button onClick={handleSave} disabled={saving} className="text-xs px-2 py-1 rounded" style={{ background: 'var(--accent-primary)', color: '#fff' }}>
              {saving ? (lang === 'es' ? 'Guardando…' : 'Saving…') : (lang === 'es' ? 'Guardar' : 'Save')}
            </button>
            <button onClick={() => setEditing(false)} className="text-xs px-2 py-1 rounded" style={{ background: 'var(--bg-tertiary)', color: 'var(--text-secondary)' }}>
              {lang === 'es' ? 'Cancelar' : 'Cancel'}
            </button>
            </div>
            {creating && <div className="flex flex-wrap gap-2">
              <CategoryIconPicker value={newIcon} color="#6366f1" onChange={setNewIcon} inline />
              <input value={newName} onChange={e => setNewName(e.target.value)}
                placeholder={lang === 'es' ? 'Nombre de categoría' : 'Category name'}
                className="text-xs rounded px-2 py-1"
                style={{ background: 'var(--bg-tertiary)', color: 'var(--text-primary)', border: '1px solid var(--border)' }} />
              <button disabled={saving || !newName.trim()} onClick={handleCreate} className="text-xs px-2 py-1 rounded"
                style={{ background: 'var(--accent-primary)', color: '#fff' }}>{lang === 'es' ? 'Crear' : 'Create'}</button>
            </div>}
            <label className="flex items-start gap-2 text-xs" style={{ color: 'var(--text-secondary)' }}>
              <input type="checkbox" checked={applyMatching} onChange={e => setApplyMatching(e.target.checked)} />
              {lang === 'es' ? 'Aplicar también a movimientos con el mismo nombre en todos los meses' : 'Apply to movements with the same name across all months'}
            </label>
            {error && <span role="alert" className="text-xs" style={{ color: 'var(--accent-red)' }}>{error}</span>}
          </div>
        ) : (
          <button
            onClick={() => {
              setSelectedCat(movement.category_id)
              setNote(movement.note ?? '')
              setApplyMatching(true)
              setCreating(false)
              setError(null)
              setEditing(true)
            }}
            className="flex items-center gap-1.5 group"
          >
            {cat ? (
              <span
                className="text-xs px-2 py-0.5 rounded-full"
                style={{ background: `${cat.color}20`, color: cat.color, border: `1px solid ${cat.color}40` }}
              >
                {cat.icon} {translateCategoryName(cat.name, lang)}
              </span>
            ) : (
              <span className="text-xs" style={{ color: 'var(--text-muted)' }}>{t('movements.uncategorized')}</span>
            )}
            <span className="opacity-0 group-hover:opacity-100 text-xs" style={{ color: 'var(--text-muted)' }}>✏️</span>
          </button>
        )}
        {!editing && <button type="button" onClick={handleDelete} disabled={saving}
          className="cardinal-delete-record"
          aria-label={lang === 'es' ? 'Eliminar registro' : 'Delete record'}
          title={lang === 'es' ? 'Eliminar registro' : 'Delete record'}>
          <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">
            <path d="M4.5 4.5l7 7m0-7l-7 7" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
          </svg>
        </button>}
        {!editing && error && <div role="alert" className="text-xs" style={{ color: 'var(--accent-red)' }}>{error}</div>}
      </td>
    </tr>
  )
}
