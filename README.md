# JNotes · Villagarcía

Aplicación web personal de notas rápidas en español, optimizada para ARM64, con búsqueda de texto completo en SQLite FTS5 e interfaz adaptable a escritorio, tablet y móvil.

## Stack tecnológico

| Tecnología | Utilidad |
| :--- | :--- |
| **Python 3.12** | Lenguaje base del servicio backend. |
| **FastAPI** | API REST (`/api/notas`, `/api/resumen`, `/api/health`) y entrega del frontend. |
| **Uvicorn** | Servidor ASGI para ejecutar FastAPI. |
| **Pydantic** | Validación de esquemas en creación y actualización de notas. |
| **SQLite (WAL + FTS5)** | Base de datos en `/data/notas.db` con modo WAL e índice FTS5. |
| **Vue 3** | Estado reactivo, filtros, pestañas móviles, calendario, árbol de etiquetas y edición. |
| **Tailwind CSS** | Diseño adaptable (móvil/tablet/escritorio) y tema oscuro. |
| **Marked** | Renderizado de Markdown, tablas y listas. |
| **DOMPurify** | Saneamiento HTML conservando clases y casillas interactivas. |
| **Docker / Docker Compose** | Despliegue, volumen persistente (`./data:/data`) y `healthcheck`. |

## Estructura y operación

- **Directorio:** `/srv/DOCKERS/jnotes`
- **Puerto por defecto:** `5235` (`APP_PORT=5235`)
- **Base de datos:** `/srv/DOCKERS/jnotes/data/notas.db`
- **Copias de seguridad:** `/srv/DOCKERS/jnotes/backups`

Comandos útiles:
- `cd /srv/DOCKERS/jnotes && docker compose ps`
- `cd /srv/DOCKERS/jnotes && docker compose up -d --build`
