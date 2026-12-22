# Arranque y cierre en Windows

La aplicación conserva Electron/React para la interfaz y Python/FastAPI para leer extractos. El proceso principal inicia el backend y recibe su puerto por la salida estándar. El backend vigila la entrada estándar y solicita su cierre si Electron desaparece. En un cierre normal Electron termina el árbol de procesos que creó. Una segunda instancia enfoca la ventana existente.

## Preparación

Use Node.js y Python 3.11 de 64 bits en Windows. Desde `bank-analyzer`, instale las dependencias con `npm.cmd ci` y `python -m pip install -r python/requirements.txt pyinstaller pytest` en su entorno virtual. Para desarrollo, ejecute `npm.cmd run dev`. Puede indicar el intérprete con la variable `BANK_ANALYZER_PYTHON`.

Para crear el instalador, ejecute `npm.cmd run electron:build`. El paso previo reconstruye el ejecutable Python y compila la interfaz. El ejecutable existente en `python-dist` debe regenerarse después de modificar Python. El empaquetado actual del backend está dirigido a Windows.

La base de datos permanece en el directorio userData de Electron. Haga una copia de seguridad antes de probar un instalador nuevo. Los procesos huérfanos de versiones anteriores pueden requerir cierre manual desde el Administrador de tareas. Verifique su identidad antes de terminarlos.
