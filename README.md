# PuntoTech Bot

Bot de Telegram para la comunidad PuntoTech. Genera tarjetas de bienvenida con la foto de perfil del usuario y muestra la información de eventos activos desde un Gist público.

## Qué hace

* Da la bienvenida a nuevos miembros con una tarjeta generada en memoria usando `bg.png` y `JetBrainsMono-Bold.ttf`.
* Si el usuario no tiene foto de perfil visible, dibuja un avatar con su inicial.
* Agrega el botón **Participar en el sorteo** cuando hay texto en el Gist.
* Lee el texto del evento desde un Gist público con caché de 2 minutos.
* Aplica un límite de 5 minutos por usuario en `/start` para evitar spam.

## Comandos

* `/start`: envía la tarjeta de bienvenida del usuario con el botón del sorteo.
* `/sorteo`: muestra directamente el texto del sorteo o evento activo.

## Archivos necesarios

* `main.py`: punto de entrada del bot (modo polling).
* `handlers.py`: comandos (`/start`, `/sorteo`), bienvenidas y manejo de errores.
* `utils.py`: consulta cacheada del Gist, descarga de avatar y generación de tarjetas.
* `logger.py`: configuración de logging.
* `bg.png`: marco base de la tarjeta.
* `JetBrainsMono-Bold.ttf`: fuente de la tarjeta.
* `requirements.txt`: dependencias de Python.

## Variables de entorno

* `BOT_TOKEN`: token obtenido en `@BotFather`.
* `EVENT_GIST_URL`: enlace raw del Gist público sin hash de commit. Si queda vacío, el botón no se muestra.

## Ejecución local

```bash
pip install -r requirements.txt
export BOT_TOKEN="tu_token"
export EVENT_GIST_URL="https://gist.githubusercontent.com/usuario/id/raw/archivo.txt"
python main.py
```

## Despliegue

El bot corre en modo polling con `python main.py` (o con `docker compose up --build -d`). Configura `BOT_TOKEN` y `EVENT_GIST_URL` en `.env` o en el panel del hosting y verifica que `bg.png` y `JetBrainsMono-Bold.ttf` estén presentes.
