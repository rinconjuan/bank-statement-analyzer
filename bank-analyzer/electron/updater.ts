import { app, BrowserWindow, dialog, ipcMain } from 'electron'
import { autoUpdater } from 'electron-updater'

export type UpdaterState = 'idle' | 'checking' | 'available' | 'not-available' | 'downloaded' | 'error'
export interface UpdaterStatus {
  state: UpdaterState
  version?: string
  note?: string
}

let currentWindow: BrowserWindow | null = null
let status: UpdaterStatus = { state: 'idle' }
let configured = false

function publish(next: UpdaterStatus): void {
  status = next
  if (currentWindow && !currentWindow.isDestroyed() && !currentWindow.webContents.isDestroyed()) {
    currentWindow.webContents.send('updater:status', next)
  }
}

export function setupAutoUpdater(window: BrowserWindow, stopBackend: () => void): void {
  currentWindow = window
  if (configured) {
    publish(status)
    return
  }
  configured = true
  ipcMain.handle('updater:status', () => status)

  if (!app.isPackaged || process.platform !== 'win32' || process.env.PORTABLE_EXECUTABLE_FILE) {
    publish({ state: 'idle' })
    return
  }

  autoUpdater.autoDownload = true
  // Installation happens only after the user chooses to restart.
  autoUpdater.autoInstallOnAppQuit = false
  autoUpdater.allowPrerelease = false
  autoUpdater.on('checking-for-update', () => {
    if (status.state !== 'downloaded') publish({ state: 'checking' })
  })
  autoUpdater.on('update-available', info => {
    if (status.state !== 'downloaded') publish({ state: 'available', version: info.version })
  })
  autoUpdater.on('update-not-available', () => {
    if (status.state !== 'downloaded') publish({ state: 'not-available' })
  })
  autoUpdater.on('update-downloaded', info => publish({ state: 'downloaded', version: info.version }))
  autoUpdater.on('error', err => {
    console.error('[Updater]', err)
    if (status.state !== 'downloaded') publish({ state: 'error', note: err.message })
  })

  ipcMain.handle('updater:install', async () => {
    if (status.state !== 'downloaded' || !currentWindow || currentWindow.isDestroyed()) return
    const result = await dialog.showMessageBox(currentWindow, {
      type: 'question',
      buttons: ['Reiniciar y actualizar / Restart and update', 'Cancelar / Cancel'],
      defaultId: 1,
      cancelId: 1,
      message: '¿Instalar la actualización ahora? / Install the update now?',
      detail: 'Finaliza cualquier importación antes de continuar. / Finish any import before continuing.',
    })
    if (result.response === 0) {
      stopBackend()
      autoUpdater.quitAndInstall(false, true)
    }
  })

  let checking = false
  const check = async () => {
    if (checking || status.state === 'downloaded') return
    checking = true
    try {
      await autoUpdater.checkForUpdates()
    } catch (err) {
      console.error('[Updater] Check failed', err)
    } finally {
      checking = false
    }
  }
  const initial = setTimeout(() => { void check() }, 8000)
  const periodic = setInterval(() => { void check() }, 6 * 60 * 60 * 1000)
  initial.unref()
  periodic.unref()
}
