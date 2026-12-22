# Actualizaciones desde GitHub Releases

La versión instalada para Windows comprueba GitHub Releases de
`rinconjuan/bank-statement-analyzer` después del arranque y cada seis horas.
Descarga la versión estable en segundo plano. El botón de la barra superior
permite confirmar el reinicio e instalarla. Cerrar la app normalmente no instala
la actualización. La versión portable y el modo desarrollo no se actualizan.

Este flujo supone que el repositorio de releases es público. Si es privado,
el actualizador necesita otra estrategia de acceso. No incluya tokens personales
en la aplicación. Las actualizaciones requieren conexión a GitHub.

## Preparar una versión en Windows

1. Instale Node.js 22.12 o superior y Python 3.11 de 64 bits. Desde
   `bank-analyzer`, instale las dependencias en su entorno Python con
   `python -m pip install -r python/requirements.txt pyinstaller` y las de
   Node con `npm.cmd ci`.
2. Cambie la versión en `package.json` y en la raíz de `package-lock.json`
   (incluida la entrada `packages[""].version`). Debe ser mayor que la
   versión instalada, por ejemplo 1.3.3.
3. Ejecute `powershell -NoProfile -ExecutionPolicy Bypass -File ./prepare-release.ps1`
   desde `bank-analyzer`. Si usa un entorno virtual, actívelo primero o defina
   `BANK_ANALYZER_PYTHON` con la ruta a su python.exe. El script reconstruye
   Python, compila la app y prepara los archivos en `release-files/<versión>/`.
4. Guarde y suba los cambios al repositorio. En GitHub cree una release con
   una etiqueta que coincida con la versión, por ejemplo `v1.3.3`, sobre
   ese mismo commit. Adjunte el instalador .exe, su .blockmap y `latest.yml`
   de la carpeta preparada. Publique la release como versión estable.
5. Instale manualmente el primer instalador que incluya el actualizador.
   Para probar el flujo completo, publique después otra versión superior y
   abra la anterior. Haga una copia de seguridad de su base de datos antes
   de probar una actualización.

No se requiere GitHub Actions. El repositorio ya no incluye el workflow de
publicación. La configuración de actualizaciones se incorpora al instalador
NSIS durante la compilación. Los archivos de cada release deben proceder de
la misma compilación. Para distribución a terceros se recomienda firmar
digitalmente el instalador; la firma requiere un certificado adecuado.
