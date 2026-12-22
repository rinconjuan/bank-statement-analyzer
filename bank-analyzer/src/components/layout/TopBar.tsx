import { useEffect, useState } from 'react'
import { CardinalIcon } from './CardinalIcon'
import { MonthWithStats } from '../../services/api'
import { getExportUrl } from '../../services/api'
import { useLanguage } from '../../contexts/LanguageContext'
import { useDialogs } from '../../contexts/DialogContext'

const MONTH_NAMES_ES = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre']
const MONTH_NAMES_EN = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']

interface TopBarProps {
  activeMonth: MonthWithStats | null
  onUploadClick: () => void
}

export function TopBar({ activeMonth, onUploadClick }: TopBarProps) {
  const { lang, setLang, t } = useLanguage()
  const { confirm } = useDialogs()
  const MONTH_NAMES = lang === 'en' ? MONTH_NAMES_EN : MONTH_NAMES_ES
  const [updaterState, setUpdaterState] = useState<string>('idle')
  const [updaterVersion, setUpdaterVersion] = useState<string | undefined>(undefined)
  const [appVersion, setAppVersion] = useState<string>('dev')

  useEffect(() => {
    const unsubscribe = window.electronAPI?.onUpdaterStatus((status) => {
      setUpdaterState(status.state)
      setUpdaterVersion(status.version)
    })

    window.electronAPI?.getAppVersion().then((version) => {
      if (version) setAppVersion(version)
    }).catch(() => setAppVersion('dev'))

    return () => {
      if (unsubscribe) unsubscribe()
    }
  }, [])

  const handleExport = (type: 'csv' | 'excel' | 'report') => {
    if (!activeMonth) return
    const url = getExportUrl(type, activeMonth.id)
    window.open(url, '_blank')
  }

  return (
    <header
      className="cardinal-toolbar flex items-center justify-between px-6 py-3 flex-shrink-0"
      style={{ background: 'var(--bg-secondary)', borderBottom: '1px solid var(--border)', height: '56px' }}
    >
      <div>
        {activeMonth ? (
          <div className="flex items-center gap-3">
            <h1 className="text-base font-semibold" style={{ color: 'var(--text-primary)' }}>
              {MONTH_NAMES[activeMonth.month - 1]} {activeMonth.year}
            </h1>
            {activeMonth.bank_name && (
              <span
                className="text-xs px-2 py-0.5 rounded-full"
                style={{ background: 'var(--bg-tertiary)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
              >
                {activeMonth.bank_name}
              </span>
            )}
          </div>
        ) : (
          <h1 className="text-base font-semibold" style={{ color: 'var(--text-secondary)' }}>
            {t('topBar.selectMonth')}
          </h1>
        )}
      </div>

      <div className="flex items-center gap-2">
        <span
          className="text-[10px] px-2 py-1 rounded-md font-medium"
          style={{ background: 'var(--bg-tertiary)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
        >
          v{appVersion}
        </span>

        {updaterState === 'downloaded' && (
          <button
            onClick={async () => {
              const approved = await confirm({
                title: lang === 'es' ? 'Actualizar CARDINAL' : 'Update CARDINAL',
                message: lang === 'es'
                  ? 'Finaliza cualquier importación antes de reiniciar e instalar la actualización.'
                  : 'Finish any imports before restarting and installing the update.',
                confirmLabel: lang === 'es' ? 'Reiniciar y actualizar' : 'Restart and update',
              })
              if (approved) await window.electronAPI?.installUpdate()
            }}
            className="text-xs px-3 py-1.5 rounded-lg transition-all hover:opacity-80 font-medium"
            style={{ background: 'var(--accent-green)', color: '#fff' }}
            title={t('topBar.updateTooltip')}
          >
            {t('topBar.updateBtn')}{updaterVersion ? ` (${updaterVersion})` : ''}
          </button>
        )}

        {/* Language toggle */}
        <button
          onClick={() => setLang(lang === 'es' ? 'en' : 'es')}
          className="text-xs px-2.5 py-1.5 rounded-lg transition-all hover:opacity-80 font-semibold"
          style={{ background: 'var(--bg-tertiary)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
          title={lang === 'es' ? 'Switch to English' : 'Cambiar a Español'}
        >
<CardinalIcon name="globe" size={15} /> {lang === 'es' ? 'ES' : 'EN'}
        </button>

        {activeMonth && (
          <>
            <button
              onClick={() => handleExport('csv')}
              className="text-xs px-3 py-1.5 rounded-lg transition-all hover:opacity-80"
              style={{ background: 'var(--bg-tertiary)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
            >
              <CardinalIcon name="download" size={15} /> CSV
            </button>
            <button
              onClick={() => handleExport('excel')}
              className="text-xs px-3 py-1.5 rounded-lg transition-all hover:opacity-80"
              style={{ background: 'var(--bg-tertiary)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
            >
              <CardinalIcon name="sheet" size={15} /> Excel
            </button>
            <button
              onClick={() => handleExport('report')}
              className="text-xs px-3 py-1.5 rounded-lg transition-all hover:opacity-80"
              style={{ background: 'var(--bg-tertiary)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
            >
              <CardinalIcon name="report" size={15} /> {lang === 'es' ? 'Reporte' : 'Report'}
            </button>
          </>
        )}
        <button
          onClick={onUploadClick}
          className="text-xs px-3 py-1.5 rounded-lg transition-all hover:opacity-80 font-medium"
          style={{ background: 'var(--accent-primary)', color: '#fff' }}
        >
          {t('topBar.newStatement')}
        </button>
      </div>
    </header>
  )
}
