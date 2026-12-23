import { ReactNode } from 'react'

const icons = {
  up: <><path d="M12 19V5m-6 6 6-6 6 6"/></>,
  down: <><path d="M12 5v14m-6-6 6 6 6-6"/></>,
  balance: <><path d="M4 8h15m-4-4 4 4-4 4M20 16H5m4-4-4 4 4 4"/></>,
  dashboard: <><rect x="3" y="3" width="8" height="8" rx="2"/><rect x="13" y="3" width="8" height="5" rx="2"/><rect x="3" y="13" width="8" height="8" rx="2"/><rect x="13" y="10" width="8" height="11" rx="2"/></>,
  calendar: <><rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18m-13 4h3m3 0h3m-9 3h3"/></>,
  trends: <><path d="M3 19h18M5 15l5-5 4 3 7-9m-5 0h5v5"/></>,
  settings: <><path d="M12 3l2 3 3 .5.8 3 2.2 2.5-2.2 2.5-.8 3-3 .5-2 3-2-3-3-.5-.8-3L4 12l2.2-2.5.8-3L10 6z"/><circle cx="12" cy="12" r="3"/></>,
  card: <><rect x="2.5" y="5" width="19" height="14" rx="3"/><path d="M3 10h18m-14 5h4"/></>,
  bank: <><path d="m3 9 9-5 9 5H3zm2 3v6m5-6v6m4-6v6m5-6v6M3 21h18"/></>,
  download: <><path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/></>,
  globe: <><circle cx="12" cy="12" r="9"/><path d="M3 12h18m-9-9c-5 5-5 13 0 18m0-18c5 5 5 13 0 18"/></>,
  report: <><path d="M6 3h8l5 5v13H6zM14 3v6h5M9 13h7m-7 4h7"/></>,
  reconcile: <><path d="M8 4H5v17h14V4h-3M9 3h6v4H9zM8 14l3 3 5-6"/></>,
  budget: <><rect x="3" y="5" width="18" height="15" rx="3"/><path d="M3 10h18m-5 5h2"/></>,
  sheet: <><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M4 9h16M4 15h16m-8-6v12"/></>,
  plus: <><path d="M12 5v14M5 12h14"/></>,
}

export type CardinalIconName = keyof typeof icons

export function CardinalIcon({ name, size = 20 }: { name: CardinalIconName; size?: number }): ReactNode {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="cardinal-icon">
    {icons[name]}
  </svg>
}
