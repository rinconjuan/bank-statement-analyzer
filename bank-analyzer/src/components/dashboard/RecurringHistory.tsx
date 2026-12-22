import { RecurringOccurrence } from '../../services/api'
import { useLanguage } from '../../contexts/LanguageContext'

export function RecurringHistory({ occurrences }: { occurrences: RecurringOccurrence[] }) {
  const { lang } = useLanguage()
  const max = Math.max(1, ...occurrences.map(o => o.amount))
  const formatAmount = (n: number) => new Intl.NumberFormat('es-CO', {
    style: 'currency', currency: 'COP', maximumFractionDigits: 0,
  }).format(n)
  const formatDate = (date: string) => {
    const [day, month, year] = date.split('/').map(Number)
    if (!day || !month || !year || month > 12 || day > 31) return date
    return new Intl.DateTimeFormat(lang === 'es' ? 'es-CO' : 'en-US', {
      day: '2-digit', month: 'short', year: 'numeric',
    }).format(new Date(year, month - 1, day))
  }

  return <div className="cardinal-recurring-history">
    <div className="cardinal-recurring-heading">
      <span>{lang === 'es' ? 'Mes del extracto' : 'Statement month'}</span>
      <span>{lang === 'es' ? 'Fecha del cargo' : 'Charge date'}</span>
      <span>{lang === 'es' ? 'Importe' : 'Amount'}</span>
    </div>
    {occurrences.map((o, index) => <div className="cardinal-recurring-entry" key={`${o.month}-${o.date}-${index}`}>
      <span className="cardinal-recurring-month">{o.label}</span>
      <time className="cardinal-recurring-date" title={o.date}>{formatDate(o.date)}</time>
      <span className="cardinal-recurring-amount">{formatAmount(o.amount)}</span>
      <div className="cardinal-recurring-track" aria-hidden="true">
        <span style={{ width: `${Math.max(0, o.amount / max * 100)}%` }} />
      </div>
    </div>)}
  </div>
}
