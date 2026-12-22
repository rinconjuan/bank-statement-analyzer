import { spawn, ChildProcessWithoutNullStreams, execFileSync } from 'child_process'
import * as path from 'path'
import * as fs from 'fs'
import * as http from 'http'
import * as readline from 'readline'
import { app } from 'electron'

function waitForHealth(port: number, child: ChildProcessWithoutNullStreams, deadline: number): Promise<void> {
  return new Promise((resolve, reject) => {
    const check = () => {
      if (child.exitCode !== null || child.signalCode !== null) {
        reject(new Error('El backend terminó durante el arranque.'))
        return
      }
      if (Date.now() >= deadline) {
        reject(new Error('El backend no respondió a tiempo.'))
        return
      }
      const req = http.get({ hostname: '127.0.0.1', port, path: '/health', timeout: 1000 }, res => {
        res.resume()
        if (res.statusCode === 200) resolve()
        else setTimeout(check, 200)
      })
      req.on('timeout', () => req.destroy())
      req.on('error', () => setTimeout(check, 200))
    }
    check()
  })
}

export class PythonBridge {
  private process: ChildProcessWithoutNullStreams | null = null

  async start(userDataPath: string): Promise<number> {
    if (this.process) throw new Error('El backend ya está iniciado.')
    const dev = !app.isPackaged
    const python = dev
      ? (process.env.BANK_ANALYZER_PYTHON || (process.platform === 'win32' ? 'python' : 'python3'))
      : path.join(process.resourcesPath, 'python', 'bank-analyzer-backend.exe')
    if (!dev && !fs.existsSync(python)) throw new Error('No se encontró el ejecutable del backend.')
    fs.mkdirSync(userDataPath, { recursive: true })
    const child = spawn(python, dev ? [path.join(__dirname, '../python/main.py')] : [], {
      cwd: dev ? path.join(__dirname, '../python') : path.dirname(python),
      windowsHide: true,
      env: {
        ...process.env,
        DB_PATH: path.join(userDataPath, 'bank_analyzer.db'),
        PYTHONUNBUFFERED: '1',
        BANK_ANALYZER_PARENT_WATCH: '1',
      },
      stdio: ['pipe', 'pipe', 'pipe'],
    })
    this.process = child
    child.stdin.on('error', () => {})
    let stderr = ''
    child.stderr.on('data', chunk => {
      stderr = (stderr + chunk.toString()).slice(-4000)
      console.error('[Python]', chunk.toString())
    })
    const deadline = Date.now() + 60000
    try {
      const port = await new Promise<number>((resolve, reject) => {
        const lines = readline.createInterface({ input: child.stdout })
        const timer = setTimeout(() => {
          lines.close()
          reject(new Error('Tiempo de inicio del backend agotado.'))
        }, 60000)
        child.once('error', err => {
          if (this.process === child) this.process = null
          clearTimeout(timer)
          lines.close()
          reject(err)
        })
        child.once('exit', (code, signal) => {
          clearTimeout(timer)
          lines.close()
          if (this.process === child) this.process = null
          reject(new Error('El backend terminó (' + (code ?? signal) + '). ' + stderr))
        })
        lines.on('line', line => {
          const match = /^BANK_ANALYZER_PORT:(\d+)$/.exec(line.trim())
          if (!match) return
          const port = Number(match[1])
          if (port < 1 || port > 65535) return
          clearTimeout(timer)
          lines.close()
          child.stdout.resume()
          resolve(port)
        })
      })
      await waitForHealth(port, child, deadline)
      return port
    } catch (err) {
      this.stop()
      throw err
    }
  }

  stop(): void {
    const child = this.process
    this.process = null
    if (!child) return
    child.stdin.end()
    if (!child.pid || child.exitCode !== null || child.signalCode !== null) return
    // Only terminate the process tree created by this instance.
    try {
      if (process.platform === 'win32') {
        execFileSync('taskkill', ['/PID', String(child.pid), '/T', '/F'], { stdio: 'ignore', windowsHide: true, timeout: 5000 })
      } else {
        child.kill('SIGTERM')
      }
    } catch (err) {
      console.error('[PythonBridge] Cleanup failed', err)
    }
  }
}
