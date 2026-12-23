import { useState, useRef, useCallback } from 'react'
import { uploadStatement, UploadResponse, StatementReviewError, ReviewMovement } from '../../services/api'
import { useLanguage } from '../../contexts/LanguageContext'

interface UploadZoneProps {
  onUploaded: (response: UploadResponse) => void
  onCancel: () => void
}

const STATEMENT_TYPE_VALUES = [
  { value: 'cuenta_ahorro',   icon: '🏦', labelKey: 'upload.typeSavings' },
  { value: 'tarjeta_credito', icon: '💳', labelKey: 'upload.typeCredit'  },
] as const

export function UploadZone({ onUploaded, onCancel }: UploadZoneProps) {
  const { t, lang } = useLanguage()
  const [dragging, setDragging] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [preview, setPreview] = useState<UploadResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [bank, setBank] = useState('davivienda')
  const [statementType, setStatementType] = useState('cuenta_ahorro')
  const [pendingFile, setPendingFile] = useState<File | null>(null)
  const [passwordMode, setPasswordMode] = useState(false)
  const [password, setPassword] = useState('')
  const [review, setReview] = useState<{ file: File; pwd: string; warnings: string[]; rows: ReviewMovement[] } | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  const doUpload = useCallback(async (file: File, pwd: string = '') => {
    setUploading(true)
    setError(null)
    try {
      const result = await uploadStatement(file, statementType, pwd, false, [], bank)
      setPreview(result)
      setPasswordMode(false)
      setPendingFile(null)
      setPassword('')
    } catch (e) {
      const msg = e instanceof Error ? e.message : t('upload.errorFile')
      if (e instanceof StatementReviewError) {
        setReview({ file, pwd, warnings: e.warnings, rows: e.duplicates })
        setPasswordMode(false)
      } else if (msg === 'PDF_PASSWORD_REQUIRED') {
        setPendingFile(file)
        setPasswordMode(true)
        if (pwd) {
          setError(t('upload.errorPassword'))
        } else {
          setError(null)
        }
      } else {
        setError(msg)
      }
    } finally {
      setUploading(false)
    }
  }, [statementType, bank, t])

  const saveReview = async () => {
    if (!review) return
    setUploading(true)
    setError(null)
    try {
      const result = await uploadStatement(review.file, statementType, review.pwd, true, review.rows, bank)
      setReview(null)
      setPreview(result)
      setPendingFile(null)
      setPassword('')
    } catch (err) {
      setError(err instanceof Error ? err.message : t('upload.errorFile'))
    } finally { setUploading(false) }
  }

  const editReview = (index: number, change: Partial<ReviewMovement>) => {
    setReview(current => current && ({ ...current, rows: current.rows.map(row => row.index === index ? { ...row, ...change } : row) }))
  }

  const handleFile = useCallback(async (file: File) => {
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setError(t('upload.errorPdf'))
      return
    }
    await doUpload(file)
  }, [doUpload, t])

  const onDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    setDragging(false)
    const file = e.dataTransfer.files[0]
    if (file) handleFile(file)
  }, [handleFile])

  const handlePasswordSubmit = useCallback(async () => {
    if (!pendingFile || !password.trim()) return
    await doUpload(pendingFile, password.trim())
  }, [pendingFile, password, doUpload])

  const MONTH_NAMES = t('months.long').split('|')
  const statementTypes = STATEMENT_TYPE_VALUES.map(s => ({ ...s, label: t(s.labelKey) }))
  const selectedType = statementTypes.find(s => s.value === statementType)!

  return (
    <div className="fixed inset-0 flex items-center justify-center z-50" style={{ background: 'rgba(0,0,0,0.6)' }}>
      <div
        className="rounded-2xl p-6 w-full max-w-lg mx-4 relative"
        style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border)' }}
      >
        <button
          onClick={onCancel}
          className="absolute top-4 right-4 w-8 h-8 flex items-center justify-center rounded-lg text-lg"
          style={{ color: 'var(--text-muted)', background: 'var(--bg-tertiary)' }}
        >
          ×
        </button>

        <h2 className="text-lg font-semibold mb-4" style={{ color: 'var(--text-primary)' }}>
          {t('upload.title')}
        </h2>

        {review ? (
          <div className="space-y-3">
            <h3 className="font-semibold">{lang === 'es' ? 'Revisar movimientos similares' : 'Review similar movements'}</h3>
            <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>
              {lang === 'es'
                ? 'Para cada movimiento, elige Conservar si es válido o Excluir si está repetido por error. Solo se guardarán los movimientos que conserves.'
                : 'For each movement, choose Keep if it is valid or Exclude if it is an accidental duplicate. Only kept movements will be saved.'}
            </p>
            {review.warnings.map((w, i) => <p key={i} className="text-sm">{w}</p>)}
            <div className="cardinal-review-list space-y-3 max-h-80 overflow-y-auto">
              {review.rows.map((row, position) => (
                <div key={row.index} className="cardinal-review-row rounded-xl p-3 space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold">{lang === 'es' ? 'Movimiento' : 'Movement'} {position + 1}</span>
                    <div className="cardinal-review-actions" role="group" aria-label={lang === 'es' ? 'Decisión del movimiento' : 'Movement decision'}>
                      <button type="button" aria-pressed={!row.remove} onClick={() => editReview(row.index, { remove: false })}>
                        {lang === 'es' ? 'Conservar' : 'Keep'}
                      </button>
                      <button type="button" aria-pressed={!!row.remove} className="cardinal-review-exclude" onClick={() => editReview(row.index, { remove: true })}>
                        {lang === 'es' ? 'Excluir' : 'Exclude'}
                      </button>
                    </div>
                  </div>
                  {row.bank_reference && <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                    {lang === 'es' ? 'Referencia bancaria' : 'Bank reference'} · {row.bank_reference}
                  </p>}
                  <label className="cardinal-review-field">
                    {lang === 'es' ? 'Descripción' : 'Description'}
                    <input disabled={!!row.remove} value={row.description} onChange={e => editReview(row.index, { description: e.target.value })} />
                  </label>
                  <div className="cardinal-review-fields">
                    <label className="cardinal-review-field">
                      {lang === 'es' ? 'Fecha' : 'Date'}
                      <input disabled={!!row.remove} placeholder="DD/MM/AAAA" value={row.date} onChange={e => editReview(row.index, { date: e.target.value })} />
                    </label>
                    <label className="cardinal-review-field">
                      {lang === 'es' ? 'Monto' : 'Amount'}
                      <input disabled={!!row.remove} type="number" min="0.01" step="0.01" value={row.amount} onChange={e => editReview(row.index, { amount: Number(e.target.value) })} />
                    </label>
                    <label className="cardinal-review-field">
                      {lang === 'es' ? 'Tipo' : 'Type'}
                      <select disabled={!!row.remove} value={row.type} onChange={e => editReview(row.index, { type: e.target.value as ReviewMovement['type'] })}>
                        <option value="Ingreso">{lang === 'es' ? 'Ingreso' : 'Income'}</option>
                        <option value="Egreso">{lang === 'es' ? 'Egreso' : 'Expense'}</option>
                      </select>
                    </label>
                  </div>
                </div>
              ))}
            </div>
            <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              {lang === 'es' ? 'Se guardarán' : 'Will be saved'} {review.rows.filter(row => !row.remove).length} / {review.rows.length}
            </p>
            {error && <p className="text-sm" style={{ color: 'var(--accent-red)' }}>{error}</p>}
            <div className="flex gap-2">
              <button disabled={uploading} onClick={saveReview} className="flex-1 rounded-lg py-2" style={{ background: 'var(--accent-primary)', color: '#fff' }}>
                {lang === 'es' ? 'Guardar selección' : 'Save selection'}
              </button>
              <button onClick={() => { setReview(null); setError(null) }} className="rounded-lg px-3" style={{ background: 'var(--bg-tertiary)', color: 'var(--text-primary)' }}>{lang === 'es' ? 'Cancelar' : 'Cancel'}</button>
            </div>
          </div>
        ) : passwordMode ? (
          /* ── Password prompt ── */
          <div>
            <div className="rounded-xl p-4 mb-4 text-center" style={{ background: 'var(--bg-tertiary)', border: '1px solid var(--border)' }}>
              <div className="text-3xl mb-2">🔒</div>
              <div className="text-sm font-medium mb-1" style={{ color: 'var(--text-primary)' }}>
                {t('upload.password.protected')}
              </div>
              <div className="text-xs mb-3" style={{ color: 'var(--text-muted)' }}>
                {t('upload.password.desc')}
              </div>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter') handlePasswordSubmit() }}
                placeholder={t('upload.password.placeholder')}
                autoFocus
                className="w-full text-sm rounded-lg px-3 py-2 mb-3"
                style={{ background: 'var(--bg-secondary)', color: 'var(--text-primary)', border: '1px solid var(--border)', outline: 'none' }}
              />
              {error && (
                <div className="mb-3 text-xs px-3 py-2 rounded-lg" style={{ background: 'rgba(239,68,68,0.1)', color: 'var(--accent-red)' }}>
                  {error}
                </div>
              )}
              <div className="flex gap-2">
                <button
                  onClick={handlePasswordSubmit}
                  disabled={uploading || !password.trim()}
                  className="flex-1 py-2 rounded-xl font-medium text-sm transition-all hover:opacity-90 disabled:opacity-50"
                  style={{ background: 'var(--accent-primary)', color: '#fff' }}
                >
                  {uploading ? t('upload.processing') : t('upload.password.submit')}
                </button>
                <button
                  onClick={() => { setPasswordMode(false); setPendingFile(null); setPassword(''); setError(null) }}
                  className="px-4 py-2 rounded-xl text-sm"
                  style={{ background: 'var(--bg-tertiary)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
                >
                  {t('upload.cancel')}
                </button>
              </div>
            </div>
          </div>
        ) : !preview ? (
          <>
            <label className="block text-xs font-medium mb-4">
              Banco / Bank
              <select value={bank} onChange={e => setBank(e.target.value)} className="block w-full mt-1 rounded-lg px-3 py-2 text-sm" style={{ background: 'var(--bg-tertiary)', color: 'var(--text-primary)', border: '1px solid var(--border)' }}>
                <option value="davivienda">Davivienda</option>
                <option value="bancolombia">Bancolombia</option>
                <option value="falabella">Falabella</option>
                <option value="bbva">BBVA</option>
                <option value="nequi">Nequi</option>
              </select>
            </label>
            {/* Statement type selector */}
            <div className="mb-4">
              <div className="text-xs font-medium mb-2" style={{ color: 'var(--text-secondary)' }}>
                {t('upload.typeLabel')}
              </div>
              <div className="flex gap-2">
                {statementTypes.map(s => (
                  <button
                    key={s.value}
                    onClick={() => setStatementType(s.value)}
                    className="flex-1 flex flex-col items-center gap-1 py-2 px-1 rounded-xl text-xs font-medium transition-all"
                    style={{
                      background: statementType === s.value ? 'rgba(79,127,255,0.15)' : 'var(--bg-tertiary)',
                      border: statementType === s.value ? '1px solid rgba(79,127,255,0.5)' : '1px solid var(--border)',
                      color: statementType === s.value ? 'var(--accent-primary)' : 'var(--text-secondary)',
                    }}
                  >
                    <span className="text-base">{s.icon}</span>
                    {s.label}
                  </button>
                ))}
              </div>
            </div>

            <div
              onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
              onDragLeave={() => setDragging(false)}
              onDrop={onDrop}
              onClick={() => inputRef.current?.click()}
              className="border-2 border-dashed rounded-xl p-10 text-center cursor-pointer transition-all"
              style={{
                borderColor: dragging ? 'var(--accent-primary)' : 'var(--border-subtle)',
                background: dragging ? 'rgba(79,127,255,0.05)' : 'var(--bg-tertiary)',
              }}
            >
              <div className="text-4xl mb-3">{uploading ? '⏳' : selectedType.icon}</div>
              <div className="text-sm font-medium mb-1" style={{ color: 'var(--text-primary)' }}>
                {uploading ? t('upload.processing') : t('upload.dragHere')}
              </div>
              <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
                {uploading ? '' : `${selectedType.label} · ${t('upload.clickToSelect')}`}
              </div>
            </div>
            <input
              ref={inputRef}
              type="file"
              accept=".pdf"
              className="hidden"
              onChange={(e) => { const f = e.target.files?.[0]; if (f) handleFile(f) }}
            />
            {error && (
              <div className="mt-3 text-sm px-3 py-2 rounded-lg" style={{ background: 'rgba(239,68,68,0.1)', color: 'var(--accent-red)' }}>
                {error}
              </div>
            )}
          </>
        ) : (
          <div>
            <div className="rounded-xl p-4 mb-4" style={{ background: 'var(--bg-tertiary)', border: '1px solid var(--border)' }}>
              <div className="flex items-center gap-3 mb-3">
                <div className="text-2xl">✅</div>
                <div>
                  <div className="font-medium text-sm" style={{ color: 'var(--text-primary)' }}>
                    {MONTH_NAMES[preview.month - 1]} {preview.year}
                  </div>
                  <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
                    {t('upload.movementsFound', { n: String(preview.movements_count) })} · {selectedType.icon} {selectedType.label}
                  </div>
                </div>
              </div>
              <div className="text-xs font-medium mb-2" style={{ color: 'var(--text-secondary)' }}>{t('upload.preview')}</div>
              <div className="space-y-1 max-h-40 overflow-y-auto">
                {preview.preview.map((m) => (
                  <div key={m.id} className="flex justify-between text-xs py-1" style={{ borderBottom: '1px solid var(--border)' }}>
                    <span className="truncate flex-1 mr-2" style={{ color: 'var(--text-secondary)' }}>{m.description}</span>
                    <span style={{ color: m.type === 'Ingreso' ? 'var(--accent-green)' : 'var(--accent-red)', whiteSpace: 'nowrap' }}>
                      {m.type === 'Ingreso' ? '+' : '-'}${m.amount.toFixed(0)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
            <div className="flex gap-2">
              <button
                onClick={() => onUploaded(preview)}
                className="flex-1 py-2.5 rounded-xl font-medium text-sm transition-all hover:opacity-90"
                style={{ background: 'var(--accent-primary)', color: '#fff' }}
              >
                {t('upload.confirm')}
              </button>
              <button
                onClick={() => { setPreview(null); setError(null) }}
                className="px-4 py-2.5 rounded-xl text-sm"
                style={{ background: 'var(--bg-tertiary)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
              >
                {t('upload.uploadAnother')}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
