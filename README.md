# Cleverbot Chat

## Ejecutar localmente

Instala dependencias e inicia la aplicación:

```bash
pip install -r requirements.txt
cp .env.example .env
uvicorn main:app --reload
```

Agrega tu clave de Gemini en `GEMINI_API_KEY` dentro de `.env`. Ese archivo está
excluido de Git; no subas la clave a GitHub. `.env.example` solo contiene un
marcador de posición y sí se puede incluir en commits.

Abre <http://localhost:8000>. Si no se configura PostgreSQL, la aplicación usa
`chat_history.db` como almacenamiento SQLite local.

## Configuración en Render

1. Crea una base de datos PostgreSQL en Render y conecta su URL interna mediante
   la variable de entorno `DATABASE_URL`.
2. Define `GEMINI_API_KEY` como variable de entorno.
3. Usa `pip install -r requirements.txt` como comando de instalación y
   `uvicorn main:app --host 0.0.0.0 --port $PORT` como comando de inicio.
4. Define `COOKIE_SECURE=true` para que la cookie de sesión solo se envíe por HTTPS.

Al arrancar, la aplicación comprueba la conexión PostgreSQL. Si no está disponible,
registra una advertencia y cambia a SQLite. El almacenamiento local de Render puede
ser temporal; utiliza PostgreSQL para conservar los datos entre despliegues.

Las contraseñas se guardan como hashes y cada usuario conserva sus cinco conversaciones
más recientes. Los intercambios se guardan al recibir la respuesta del bot, así no
dependen de que el navegador envíe una notificación al cerrarse.
