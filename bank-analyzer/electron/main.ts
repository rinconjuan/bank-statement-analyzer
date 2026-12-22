import { app, BrowserWindow, ipcMain, dialog, shell } from 'electron'
import * as path from 'path'
import { mkdirSync } from 'fs'
import { PythonBridge } from './python-bridge'
import { registerIpcHandlers } from './ipc-handlers'
import { setupAutoUpdater } from './updater'

let mainWindow: BrowserWindow | null = null
let pythonBridge: PythonBridge | null = null
app.setName('CARDINAL')

// Keep the existing data directory when the product name changes.
const userDataPath = path.join(app.getPath('appData'), 'bank-analyzer')
mkdirSync(userDataPath, { recursive: true })
app.setPath('userData', userDataPath)
if (process.platform === 'win32') app.setAppUserModelId('com.bankanalyzer.app')

const isDev = process.env.NODE_ENV === 'development' || !app.isPackaged

async function createWindow(): Promise<void> {
  mainWindow = new BrowserWindow({
    icon: path.join(__dirname, process.platform === 'win32' ? '../assets/cardinal.ico' : '../assets/cardinal.png'),
    width: 1400,
    height: 900,
    minWidth: 1000,
    minHeight: 600,
    show: true,
    titleBarStyle: process.platform === 'darwin' ? 'hiddenInset' : 'default',
    backgroundColor: '#0d0f14',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  })

  // Launch Python backend
  pythonBridge = new PythonBridge()
  let port: number

  try {
    // Pass userData so the DB is stored in a persistent location that survives
    // app updates and reinstalls (e.g. %APPDATA%/bank-analyzer/ on Windows).
    port = await pythonBridge.start(app.getPath('userData'))
    console.log(`Python backend ready on port ${port}`)
  } catch (err) {
    pythonBridge?.stop()
    console.error('Failed to start Python backend:', err)
    // Show a user-friendly dialog instead of an uncaught-exception crash.
    // Note: the Electron main process has no access to the React i18n context,
    // so the message is shown in both supported languages (ES / EN).
    dialog.showErrorBox(
      'CARDINAL - Backend startup error',
      `No se pudo iniciar el servicio de backend.\n` +
      `Could not start the backend service.\n\n` +
      `${err instanceof Error ? err.message : String(err)}\n\n` +
      `Por favor reinstale la aplicación.\n` +
      `Please reinstall the application.`
    )
    app.quit()
    return
  }

  // Expose port globally so the IPC 'get:apiPort' handler can read it.
  ;(global as unknown as Record<string, unknown>).API_PORT = port

  // Also inject into renderer on every navigation as a fallback.
  mainWindow.webContents.on('did-finish-load', () => {
    if (mainWindow && !mainWindow.isVisible()) {
      mainWindow.show()
      mainWindow.focus()
    }

    mainWindow?.webContents.executeJavaScript(
      `window.API_PORT = ${port};`
    )
  })

  // Register IPC handlers BEFORE loading the URL so they are available
  // when the renderer calls getApiPort() during its bootstrap phase.
  registerIpcHandlers(mainWindow)

  if (isDev) {
    await mainWindow.loadURL('http://localhost:5173')
    mainWindow.webContents.openDevTools()
  } else {
    await mainWindow.loadFile(path.join(__dirname, '../dist/index.html'))
  }

  setupAutoUpdater(mainWindow, () => pythonBridge?.stop())

  mainWindow.once('ready-to-show', () => {
    mainWindow?.show()
    mainWindow?.focus()
  })

  mainWindow.on('closed', () => {
    mainWindow = null
    pythonBridge?.stop()
    pythonBridge = null
  })
}

ipcMain.handle('get:appVersion', () => app.getVersion())

const hasLock = app.requestSingleInstanceLock()
if (!hasLock) {
  app.quit()
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore()
      mainWindow.focus()
    }
  })
  app.whenReady().then(createWindow).catch(err => {
    console.error('Window startup failed', err)
    pythonBridge?.stop()
    app.quit()
  })
}

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit()
  }
})

app.on('activate', () => {
  if (hasLock && BrowserWindow.getAllWindows().length === 0) {
    createWindow()
  }
})

app.on('before-quit', () => {
  pythonBridge?.stop()
})

// Extra safety net: ensure the backend is stopped even when the OS terminates
// the app directly (e.g. via the NSIS installer during an update).
app.on('will-quit', () => {
  pythonBridge?.stop()
})

// Synchronous last-resort cleanup: Node's 'exit' event fires even on abrupt
// termination and only allows synchronous code — stop() uses execSync on
// Windows so this works correctly.
process.on('exit', () => {
  pythonBridge?.stop()
})
