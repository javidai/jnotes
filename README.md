# JNotes · Villagarcía

Aplicación web personal de notas rápidas en español, optimizada para ARM64, con búsqueda de texto completo en SQLite FTS5, papelera lógica, exportación Markdown y soporte PWA sin dependencias externas en runtime.

## Stack tecnológico

| Tecnología | Utilidad |
| :--- | :--- |
| **Python 3.12** | Lenguaje base del servicio backend. |
| **FastAPI** | API REST, exportación `.zip`, rutas PWA (`/manifest.json`, `/sw.js`) y entrega de archivos estáticos. |
| **Uvicorn** | Servidor ASGI para ejecutar FastAPI. |
| **Pydantic** | Validación de esquemas en creación y actualización de notas. |
| **SQLite (WAL + FTS5)** | Base de datos en `/data/notas.db` con modo WAL, triggers FTS5, sanitización de consultas y columnas de papelera (`eliminada`, `eliminada_en`). |
| **Vue 3** | Estado reactivo, filtros, vistas de activas/archivadas/papelera, calendario, árbol de etiquetas y edición. |
| **Tailwind CSS** | Diseño adaptable (móvil/tablet/escritorio) y tema oscuro. |
| **Marked** | Renderizado de Markdown, tablas y listas. |
| **DOMPurify** | Saneamiento HTML conservando clases y casillas interactivas. |
| **Docker / Docker Compose** | Despliegue, volumen persistente (`./data:/data`) y `healthcheck`. |

## Funcionalidades clave

- **CRUD, archivado y papelera lógica:** borrado suave por defecto (`DELETE /api/notas/{id}`), restauración (`POST /api/notas/{id}/restaurar`), borrado definitivo (`?definitiva=true`) y vaciado de papelera (`DELETE /api/papelera`).
- **Búsqueda FTS5 segura:** sanitización de términos y símbolos especiales (`C++`, `foo-bar`, operadores o comillas) con respaldo `LIKE` cuando corresponda.
- **Exportación Markdown (`.zip`):** `GET /api/export` genera un archivo `.zip` con notas en `activas/` y `archivadas/` (excluyendo la papelera), con *frontmatter* YAML y etiquetas.
- **Frontend local y PWA:** librerías servidas desde `/static/vendor/`, manifiesto en `/manifest.json`, iconos en `/static/icons/` y *Service Worker* en `/sw.js` (activo en contexto seguro `HTTPS` o `localhost`).

## Estructura y operación

- **Directorio:** `/srv/DOCKERS/jnotes`
- **Puerto por defecto:** `5235` (`APP_PORT=5235`)
- **Base de datos:** `/srv/DOCKERS/jnotes/data/notas.db`
- **Copias de seguridad:** `/srv/DOCKERS/jnotes/backups` (script `backup.sh` con `PRAGMA integrity_check` y retención de las 2 últimas copias)
- **Tests:** `tests/test_api.py` (`requirements-dev.txt` con `pytest` y `httpx`)

Comandos útiles:
- `cd /srv/DOCKERS/jnotes && docker compose ps`
- `cd /srv/DOCKERS/jnotes && docker compose up -d --build`
- `cd /srv/DOCKERS/jnotes && ./backup.sh`
