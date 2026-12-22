# Revisión de dependencias

## Resultado

- npm audit informa 0 vulnerabilidades conocidas después de actualizar Electron, electron-builder, Vite, React Router y dependencias transitivas.
- Se añadieron overrides para tar, plist, semver y minimatch. Se verificó que los módulos cargan y que la aplicación compila.
- Se actualizaron FastAPI, Pydantic, pdfplumber y python-multipart.
- La resolución de requisitos para Windows con Python 3.11 encontró un aviso para Pillow 13.0.0, CVE-2026-137940, sin versión corregida indicada por pip-audit.
- Las 18 pruebas de Python pasaron en un entorno temporal con los requisitos actualizados. El entorno se eliminó.
- TypeScript y la compilación de producción pasaron.

## Repetir comprobaciones

Desde la raíz del proyecto

    npm.cmd run typecheck --prefix bank-analyzer
    npm.cmd run build --prefix bank-analyzer
    npm.cmd audit --prefix bank-analyzer
    npm.cmd outdated --prefix bank-analyzer
    .\.venv\Scripts\python.exe -m pip check

Para Python, auditar también los requisitos resueltos con pip-audit desde un entorno separado. Los avisos dependen de la fecha y del registro consultado.

Los overrides pueden introducir cambios de API en herramientas de empaquetado. Conviene validar un instalador de Windows antes de publicar una versión.

El empaquetado Windows de prueba pas? con recursos ficticios. El ejecutable existente del backend estaba bloqueado durante la primera prueba. Se requiere reconstruir y probar el instalador real antes de publicar.
