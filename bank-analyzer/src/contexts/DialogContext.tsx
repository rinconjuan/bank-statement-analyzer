import { createContext, ReactNode, useContext, useEffect, useRef, useState } from 'react'
import { useLanguage } from './LanguageContext'

type Choice = { value: string; label: string }
type DialogOptions = {
  message: string
  title?: string
  danger?: boolean
  choices?: Choice[]
  confirmLabel?: string
  notice?: boolean
}
type DialogService = {
  confirm: (options: DialogOptions) => Promise<boolean>
  choose: (options: DialogOptions & { choices: Choice[] }) => Promise<string | null>
  notify: (message: string) => Promise<void>
}

const DialogContext = createContext<DialogService | null>(null)

export function DialogProvider({ children }: { children: ReactNode }) {
  const { lang } = useLanguage()
  const [request, setRequest] = useState<DialogOptions | null>(null)
  const [selection, setSelection] = useState('')
  const resolver = useRef<((value: string | null) => void) | null>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  const labels = lang === 'es'
    ? { title: 'CARDINAL', confirm: 'Aceptar', cancel: 'Cancelar' }
    : { title: 'CARDINAL', confirm: 'OK', cancel: 'Cancel' }

  function open(options: DialogOptions): Promise<string | null> {
    resolver.current?.(null)
    setSelection(options.choices?.[0]?.value ?? '')
    setRequest(options)
    return new Promise(resolve => { resolver.current = resolve })
  }

  function finish(value: string | null) {
    const resolve = resolver.current
    resolver.current = null
    setRequest(null)
    resolve?.(value)
  }

  useEffect(() => {
    const element = dialog.current
    if (!element) return
    if (request && !element.open) element.showModal()
    if (!request && element.open) element.close()
  }, [request])

  useEffect(() => () => { resolver.current?.(null) }, [])

  const service: DialogService = {
    confirm: async options => (await open(options)) !== null,
    choose: options => open(options),
    notify: async message => { await open({ message, notice: true }) },
  }

  return <DialogContext.Provider value={service}>
    {children}
    <dialog
      ref={dialog}
      className="cardinal-dialog"
      aria-labelledby="cardinal-dialog-title"
      aria-describedby="cardinal-dialog-message"
      onCancel={event => { event.preventDefault(); finish(null) }}
      onClick={event => { if (event.target === event.currentTarget) finish(null) }}
    >
      {request && <div className="cardinal-dialog-content">
        <div className="cardinal-dialog-brand">CARDINAL</div>
        <h2 id="cardinal-dialog-title">{request.title ?? labels.title}</h2>
        <p id="cardinal-dialog-message">{request.message}</p>
        {request.choices && <select
          aria-label={request.message}
          value={selection}
          onChange={event => setSelection(event.target.value)}
        >
          {request.choices.map(choice => <option key={choice.value} value={choice.value}>{choice.label}</option>)}
        </select>}
        <div className="cardinal-dialog-actions">
          {!request.notice && <button type="button" className="cardinal-dialog-cancel" autoFocus={request.danger} onClick={() => finish(null)}>{labels.cancel}</button>}
          <button type="button" className={request.danger ? 'cardinal-dialog-danger' : 'cardinal-dialog-accept'}
            autoFocus={!request.danger} onClick={() => finish(request.choices ? selection : 'accepted')}>
            {request.confirmLabel ?? labels.confirm}
          </button>
        </div>
      </div>}
    </dialog>
  </DialogContext.Provider>
}

export function useDialogs(): DialogService {
  const value = useContext(DialogContext)
  if (!value) throw new Error('useDialogs must be used inside DialogProvider')
  return value
}
