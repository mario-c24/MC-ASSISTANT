# MC Assistant

Plataforma de IA híbrida: NVIDIA API (online) + modelos locales con Ollama (offline). Primera versión funcional (paso 1).

## Instalar y ejecutar (Windows)
1. Instala Python 3.11+ y, para modo offline, Ollama (ollama.com).
2. Copia `.env.example` como `.env` y escribe tu `NVIDIA_API_KEY` (nunca la subas a GitHub).
3. Doble clic en `run.bat`. Se abre http://localhost:8000.

## Modelo local de prueba (8 GB de RAM)
- Botón **Administrar modelos** > catálogo > Nemotron 3 Nano 4B > Descargar (pide confirmación), o
- importa tu propio `.gguf` y pulsa **Registrar en Ollama**.
- Nota: al registrar un `.gguf` suelto, Ollama puede no conocer su plantilla de chat. Si las respuestas salen raras, usa la descarga del catálogo.

## Qué funciona (por probar en tu PC)
- Chat con streaming, historial en SQLite (`data/`), selector Automático / NVIDIA / Local.
- Cambio de modelo sin perder la conversación (el historial es independiente del modelo).
- Probar conexión con un chat real; errores explicados en español.
- Importar .gguf (valida formato y tamaño), comprobar RAM, descarga solo con confirmación.
- Claves solo en `.env`, leídas por el servidor; el navegador nunca las ve.

## Administración de empresas y reportes (v1)
- Menú **Administración de empresas**: KPIs, período, plantilla Excel, importación validada (si hay un error se rechaza todo y se indica la fila), datos de demostración siempre marcados y removibles.
- **Generar reporte Excel**: hojas Resumen (KPIs + 4 gráficos nativos de Excel), Calculos, y tablas TblVentas, TblInventario y TblGastos listas para **Power BI Desktop** (Obtener datos > Libro de Excel).
- Limitaciones honestas: no genera archivos .pbix (formato propietario de Microsoft); los KPIs del Resumen son valores de la fecha de generación, no fórmulas vivas; las existencias vienen del Excel importado y una venta no las descuenta automáticamente todavía.
- Son cálculos administrativos y estimaciones, no documentos contables ni fiscales oficiales.

## Pendiente (no implementado todavía)
Registro de ventas/compras dentro de la app (con descuento de inventario y asiento financiero), que la IA consulte estos datos, resto de departamentos, editar/regenerar mensajes, buscar y organizar por proyectos, adjuntos y OCR, voz, memoria avanzada,
skills/MCP y permisos, módulos empresariales, Tauri/.exe, cifrado, consumo/límites de NVIDIA,
llama.cpp como segundo motor, términos y política de privacidad.

## Añadir un proveedor
En `backend/app/providers.py`: crea una clase `Provider` (status, list_models, stream) y agrégala a `PROVIDERS`.
