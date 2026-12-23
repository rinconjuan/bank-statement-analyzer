import cardinalMark from '../assets/cardinal.svg'
import { useState, useCallback, useMemo, useEffect } from 'react'
import { Sidebar } from './components/layout/Sidebar'
import { TopBar } from './components/layout/TopBar'
import { SummaryCards } from './components/dashboard/SummaryCards'
import { CreditCardSummary } from './components/dashboard/CreditCardSummary'
import { CategoryChart } from './components/dashboard/CategoryChart'
import { SavingsInsights } from './components/dashboard/SavingsInsights'
import { TrendsView } from './components/dashboard/TrendsView'
import { MesAMes } from './components/views/MesAMes'
import { ReconciliationView } from './components/views/ReconciliationView'
import { BudgetView } from './components/views/BudgetView'
import { UploadZone } from './components/upload/UploadZone'
import { SettingsView } from './components/settings/SettingsView'
import { HelpModal } from './components/help/HelpModal'
import { useMonths } from './hooks/useMonths'
import { useMovements } from './hooks/useMovements'
import { useCategories } from './hooks/useCategories'
import { useLanguage } from './contexts/LanguageContext'
import { useDialogs } from './contexts/DialogContext'
import { UploadResponse } from './services/api'

export default function App() {
  const [activeMonthId, setActiveMonthId] = useState<number | null>(null)
  const [showUpload, setShowUpload] = useState(false)
  const [showHelp, setShowHelp] = useState(false)
  const [activeView, setActiveView] = useState<'dashboard' | 'mes_a_mes' | 'tendencias' | 'conciliacion' | 'presupuesto' | 'settings'>('dashboard')
  const { t } = useLanguage()
  const { confirm } = useDialogs()

  const { months, refresh: refreshMonths, remove: removeMonth } = useMonths()
  const { categories, refresh: refreshCategories, create: createCategory, update: updateCategory, remove: removeCategory } = useCategories()

  const { summary, refresh: refreshMovements } = useMovements({ month_id: activeMonthId ?? undefined })
  useEffect(() => {
    const refresh = () => { void refreshMonths(); void refreshMovements() }
    window.addEventListener('transactions-reclassified', refresh)
    window.addEventListener('categories-changed', refreshCategories)
    return () => {
      window.removeEventListener('transactions-reclassified', refresh)
      window.removeEventListener('categories-changed', refreshCategories)
    }
  }, [refreshMonths, refreshMovements, refreshCategories])

  useEffect(() => {
    if (activeMonthId === null && months.length > 0) {
      const latest = [...months].sort((a, b) => b.year - a.year || b.month - a.month || b.id - a.id)[0]
      setActiveMonthId(latest.id)
    }
  }, [months, activeMonthId])

  const activeMonth = useMemo(() => months.find((m) => m.id === activeMonthId) ?? null, [months, activeMonthId])

  const handleUploaded = useCallback(async (response: UploadResponse) => {
    setShowUpload(false)
    await refreshMonths()
    setActiveMonthId(response.month_id)
    setActiveView('dashboard')
  }, [refreshMonths])

  const handleDeleteMonth = useCallback(async (id: number) => {
    if (!(await confirm({ title: t('catEditor.deleteBtn'), message: t('sidebar.confirmDelete'), danger: true, confirmLabel: t('catEditor.deleteBtn') }))) return
    await removeMonth(id)
    if (activeMonthId === id) setActiveMonthId(null)
  }, [removeMonth, activeMonthId, t, confirm])

  return (
    <div className="flex h-screen overflow-hidden" style={{ background: 'var(--bg-primary)' }}>
      <Sidebar
        months={months}
        activeMonthId={activeMonthId}
        onSelectMonth={(id) => { setActiveMonthId(id); setActiveView('dashboard') }}
        onUploadClick={() => setShowUpload(true)}
        onDeleteMonth={handleDeleteMonth}
        activeView={activeView}
        onViewChange={setActiveView}
      />

      <div className="flex flex-col flex-1 overflow-hidden">
        <TopBar activeMonth={activeMonth} onUploadClick={() => setShowUpload(true)} />

        <main className="cardinal-content flex-1 overflow-y-auto p-6">
          {activeView === 'settings' ? (
            <SettingsView
              categories={categories}
              onCreate={createCategory}
              onUpdate={updateCategory}
              onDelete={removeCategory}
            />
          ) : activeView === 'mes_a_mes' ? (
            <MesAMes categories={categories} />
          ) : activeView === 'tendencias' ? (
            <TrendsView />
          ) : activeView === 'conciliacion' ? (
            <ReconciliationView />
          ) : activeView === 'presupuesto' ? (
            <BudgetView categories={categories} initialPeriod={activeMonth ? `${activeMonth.year}-${String(activeMonth.month).padStart(2, '0')}` : undefined} />
          ) : activeMonthId === null ? (
            <div className="flex flex-col items-center justify-center h-full gap-4">
              <img src={cardinalMark} alt="CARDINAL" className="w-24 h-24" />
              <h2 className="text-xl font-semibold" style={{ color: 'var(--text-primary)' }}>
                {t('welcome.title')}
              </h2>
              <p style={{ color: 'var(--text-secondary)' }}>
                {t('welcome.subtitle')}
              </p>
              <button
                onClick={() => setShowUpload(true)}
                className="px-6 py-3 rounded-xl font-medium text-sm hover:opacity-90 transition-all"
                style={{ background: 'var(--accent-primary)', color: '#fff' }}
              >
                {t('welcome.button')}
              </button>
            </div>
          ) : (
            <div className="space-y-6 w-full">
              <div className="flex items-center justify-between gap-4">
                <div className="cardinal-section-heading">
                  <h2>{t('nav.dashboard')}</h2>
                  <p>{t('dashboard.overviewHint')}</p>
                </div>
                <button
                  onClick={() => setShowHelp(true)}
                  className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg transition-opacity hover:opacity-80"
                  style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border)', color: 'var(--text-secondary)' }}
                  title={t('app.helpTooltip')}
                >
                  <span>❓</span> {t('btn.help')}
                </button>
              </div>
              {activeMonth?.statement_type === 'tarjeta_credito' ? (
                <CreditCardSummary month={activeMonth} />
              ) : (
                <>
                  {summary && activeMonth && (
                    <SavingsInsights summary={summary} month={activeMonth} />
                  )}
                  <SummaryCards
                    summary={summary}
                    statementType={activeMonth?.statement_type}
                    minPayment={activeMonth?.min_payment}
                    totalPayment={activeMonth?.total_payment}
                    saldoAnterior={activeMonth?.saldo_anterior}
                    nuevoSaldo={activeMonth?.nuevo_saldo}
                  />
                </>
              )}
              <CategoryChart summary={summary} />
            </div>
          )}
        </main>
      </div>

      {showUpload && (
        <UploadZone onUploaded={handleUploaded} onCancel={() => setShowUpload(false)} />
      )}

      {showHelp && (
        <HelpModal initialTab="dashboard" onClose={() => setShowHelp(false)} />
      )}
    </div>
  )
}
