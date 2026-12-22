# Comparación local de extracción PDF

Se probaron los extractos de noviembre (ahorros) y diciembre (crédito) en Windows, CPU. Los documentos se procesaron localmente.

| Motor | Noviembre | Diciembre | Frases de referencia en diciembre |
|---|---:|---:|---:|
| Parser actual | 0,71 s, 18 movimientos | 3,19 s, 59 movimientos | 3/3 |
| Docling | 46,45 s | 5,47 s | 3/3 en texto |
| PaddleOCR PP-StructureV3 | 208,41 s | 417,75 s | 3/3 en resultado JSON |

Docling se probó con OCR y estructura de tablas desactivados. Paddle se probó sin fórmulas, orientación ni unwarping, con oneDNN desactivado tras un fallo en Windows. Los tiempos son de conversión por archivo y excluyen instalación y parte de la inicialización. La primera conversión de Docling puede incluir carga diferida.

Las frases son tres nombres de comercio usados como comprobación textual. Esta prueba no mide precisión de fechas, importes, signos, filas ni saldos. Docling y Paddle devuelven texto o estructura, mientras el parser actual devuelve movimientos. Los conteos no son directamente comparables. No se verificó un conjunto completo de movimientos contra transcripción manual.

Recomendación: mantener el parser específico de Davivienda para documentos con texto y evaluar extracción por coordenadas para evitar unir columnas o palabras. Reservar OCR para páginas escaneadas o con texto inutilizable. Antes de integrar otro motor, validar fechas, descripciones, importes y conciliación contra filas revisadas manualmente.

Los entornos temporales y sus cachés de modelos fueron eliminados al terminar. No se modificó la aplicación durante esta comparación.
