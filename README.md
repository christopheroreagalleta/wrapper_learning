# Wrapper Learning — Lector Web & Servidor MCP de Memoria

Sistema local, agnóstico y contenedorizado que separa **el motor** (`app/`) de **tus datos** (`memoria/` y `skills/`). Expone un lector web para leer y escuchar tus notas, investigaciones, presentaciones y skills (texto a voz + diagramas Mermaid), junto con un servidor MCP (`Streamable HTTP` o `stdio`) para que tus agentes de IA consulten tu memoria persistente sin salir de tu máquina.

---

## Arranque rápido con Docker (recomendado)

Funciona al instante usando la plantilla base en `seed/` (o tus propias carpetas mediante `.env`):

```powershell
# 1. Opcional: copia .env.example a .env para apuntar a tus carpetas personales
cp .env.example .env

# 2. Levanta el servidor MCP (:8001/mcp) y el lector web (:8765)
docker compose up -d --build
```

- **Lector web:** `http://127.0.0.1:8765`
- **Servidor MCP:** `http://127.0.0.1:8001/mcp`

### Conectar el MCP en tu cliente (Antigravity, Cline, etc.)

```json
{
  "mcpServers": {
    "aprendizaje-memoria": {
      "url": "http://localhost:8001/mcp"
    }
  }
}
```

---

## Instalación local sin Docker

```powershell
python instalar.py
```

Configura el entorno en un solo paso y nunca sobrescribe archivos existentes:
1. Crea `.venv` e instala `requirements.txt`.
2. Copia `lector.ejemplo.yaml` como `lector.yaml` (si no existe).
3. Copia `.env.example` como `.env` y te pregunta opcionalmente tus carpetas (`MEMORIA_DIR`, `SKILLS_DIR`) y tu gestor de proyectos (`PROJECT_TRACKER`).
4. Si indicaste carpetas propias, siembra en ellas la estructura base de `seed/` sin pisar nada existente.
5. Imprime el mapa de ubicaciones (`python exec.py rutas`).

Después, levanta el lector (en Windows `.venv\Scripts\python`, en Linux/macOS `.venv/bin/python`):

```powershell
.venv\Scripts\python exec.py [puerto] [--config lector.yaml]   # puerto por defecto: 8765
```

Con `host: 0.0.0.0` en `lector.yaml` también abre desde otro equipo en la misma red Wi-Fi.

---

## Estructura del repositorio

```text
wrapper_learning/
├── app/                     # Motor del lector Flask, MCP y pruebas
│   ├── configuracion.py     # Lee y valida lector.yaml
│   ├── server.py            # Servidor web (/api/data, /api/config, /fuente/..., /<col>/img/...)
│   ├── mcp_memoria.py       # Servidor MCP (listar, buscar, leer, skills_listar, skill_cargar, rutas)
│   ├── decisiones.py        # Pila de decisiones abiertas por task
│   ├── scorer.py            # Evaluador de cobertura contra knowhow JSON
│   └── reader/              # UI web (comfort.js, modo foco, regla de lectura, Mermaid, TTS palabra por palabra, img/)
├── seed/                    # Plantilla inicial agnóstica
│   ├── memoria/             # notas/, tasks/, pres/, knowhow/ y lector.yaml base
│   ├── skills/              # 7 skills genéricas de metodología y flujo
│   └── vacio/               # Carpeta vacía de respaldo para montajes opcionales
├── docker-compose.yml       # Servicios memoria-mcp (:8001) y memoria-lector (:8765)
├── instalar.py              # Bootstrap local e inicialización de seed/
├── exec.py                  # Punto de entrada CLI del lector
└── lector.ejemplo.yaml      # Configuración ejemplo limpia
```

---

## Variables de entorno (`.env`)

Copia `.env.example` como `.env` (ignorado por Git):

- **Carpetas de datos y fuentes (opcionales):**
  - `MEMORIA_DIR`: carpeta con tu `lector.yaml`, `notas/`, `tasks/`, `pres/` y `knowhow/` (por defecto `./seed/memoria`).
  - `SKILLS_DIR`: carpeta con tus skills en formato `<nombre>/SKILL.md` (por defecto `./seed/skills`).
  - `FUENTES_PROYECTOS_DIR` / `FUENTES_ARCHIVOS_DIR`: carpetas montadas en **solo lectura** bajo `/fuente/...` para abrir referencias externas desde el lector (`.md` dentro del mismo visor con botón `← Regresar`, `.pdf` y `.html` en pestaña nueva).
  - `FUENTES_HOST_ROOT`: ruta raíz local para abrir enlaces de código (`.py`, `.js`, `.ts`, etc.) directamente en VS Code (`vscode://file/...`). Si queda vacío, se abren en pestaña nueva.
- **Gestor de proyectos (opcional):**
  - `PROJECT_TRACKER`: `trello`, `ado` o `github`.
  - `PROJECT_TRACKER_URL`, `PROJECT_TRACKER_BOARD`, `PROJECT_TRACKER_TOKEN`.

---

## Skills base incluidas (`seed/skills/`)

| Skill | Para qué sirve |
|---|---|
| `task-workflow` | Investigar antes de decidir: task, investigación, entendimiento, checkpoint y plan. Incluye verificador de numeración. |
| `notes-workflow` | Crear, editar y renombrar notas de referencia consolidada manteniendo el índice. |
| `checkpoint-entendimiento` | Preguntas breves de validación de comprensión antes de ejecutar cambios complejos. |
| `memoria-a-nota` | Convertir aprendizajes de sesión en notas estables verificadas. |
| `solucion-tdd` | Ejecutar planes de código ya decididos con desarrollo guiado por pruebas. |
| `lectura-en-frio` | Evaluar ambigüedad de tickets o requerimientos usando lectores sin contexto. |
| `read-project-reference` | Opcional: consultar tarjetas o issues en Trello, Azure DevOps o GitHub Projects. |

---

## Seguridad y privacidad

- Todo corre en local; no envía datos ni telemetría a internet.
- `.env` y tu `lector.yaml` personal están excluidos en `.gitignore`.
- Las carpetas declaradas en `excluir` (por defecto `private_data`) nunca se sirven.
- El endpoint `/fuente/...` solo lee extensiones seguras de una lista cerrada y bloquea cualquier intento de salir del directorio montado.

---

## Pruebas

```powershell
python -m pip install pytest
python -m pytest app seed/skills -q
```
