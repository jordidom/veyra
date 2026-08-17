# Veyra v9

Actualización desde **Veyra v8**.

## Instalación de la actualización

1. Haz una copia de seguridad de `veyra_db` antes de actualizar.
2. Sustituye los archivos de Veyra v8 por los de este paquete.
3. Ejecuta `migration_v9.sql` **una sola vez** en phpMyAdmin/MySQL.
4. Arranca Veyra con `python app.py`.

No vuelvas a ejecutar las migraciones v2-v8 si ya las habías aplicado.

## Subtítulos reales .vtt

Veyra ahora guarda pistas WebVTT por película o episodio. Desde la ficha del contenido, siendo administrador, usa **Subtítulos**. Para episodios aparece la opción junto a cada capítulo.

Cada pista tiene código (`es`, `en`, `de`, `pl`...), nombre visible y archivo `.vtt`. Los archivos se guardan en `private_subtitles/` y se sirven mediante una ruta Flask protegida: no están dentro de `static`.

El reproductor muestra un selector **CC** y utiliza las preferencias de subtítulos guardadas en el perfil (activados, idioma y tamaño).

Ejemplo mínimo de archivo VTT:

```text
WEBVTT

00:00:02.000 --> 00:00:05.000
Hola, bienvenido a Veyra.

00:00:06.000 --> 00:00:09.000
Este es un subtítulo de ejemplo.
```

## Próximamente

El contenido admite el nuevo estado `Próximamente` y una fecha/hora de estreno. Los títulos aparecen en `/proximamente` y también en una fila del Inicio. La ficha se puede consultar, pero no se ofrece reproducción hasta cambiar el estado a `Publicado`.

La fecha no publica automáticamente el contenido: por ahora es informativa. Cuando quieras estrenarlo, cambia el estado desde el panel admin a **Publicado**; en ese momento se mantiene el sistema de notificación de nuevo contenido.

## Copias de seguridad

En **Admin → Copias de seguridad** puedes:

- crear un `.sql` de la base de datos;
- ver fecha y tamaño;
- descargarlo;
- eliminar copias antiguas.

Las copias se guardan en `backups/` y solo son accesibles por un administrador autenticado.

Veyra usa `mysqldump`. En XAMPP normalmente se encuentra en:

```text
C:\xampp\mysql\bin\mysqldump.exe
```

Si no se detecta automáticamente, configura la variable de entorno `MYSQLDUMP_BIN` con la ruta al ejecutable.

**Importante:** la copia SQL no contiene los archivos grandes. Para una copia integral debes respaldar también:

- `private_videos/`
- `private_subtitles/`
- `static/uploads/`
- `backups/` (si quieres conservar el histórico de SQL)

## Seguridad

Los vídeos siguen protegidos por las rutas privadas de Veyra y los `.vtt` reciben el mismo enfoque: una pista solo se entrega a una sesión autenticada y cuando pertenece a contenido publicado.


# Veyra v10 — Tráilers y colecciones
Ejecuta migration_v10.sql una vez desde v9. Los tráilers van en private_trailers/. Las colecciones se administran desde Admin → Colecciones.


# Veyra v11 · Google Drive para películas, episodios y tráilers

## Actualización desde v10
1. Haz una copia de seguridad de `veyra_db`.
2. Ejecuta `migration_v11.sql` una sola vez.
3. Ejecuta `pip install -r requirements.txt`.
4. Configura una cuenta de servicio de Google y activa Google Drive API.
5. Guarda el JSON de credenciales fuera del repositorio y configura `GOOGLE_SERVICE_ACCOUNT_FILE`.
6. En Google Drive, comparte la carpeta o cada archivo con el correo `client_email` de la cuenta de servicio como Lector.
7. Reinicia Veyra.

## Cómo añadir una película de Drive
En Admin → Añadir/Editar contenido → Película:
- Almacenamiento: `Google Drive`.
- Pega el enlace normal de Drive o el ID del archivo.
- Veyra extrae y guarda el `file_id`.

Ejemplo aceptado:
`https://drive.google.com/file/d/1AbCdEf.../view?usp=sharing`

También puedes pegar solo:
`1AbCdEf...`

Para un episodio, selecciona Google Drive al crear el episodio y pega su enlace. Para un tráiler, usa la sección Tráiler de la ficha de administración.

## Privacidad
No necesitas configurar los vídeos como "Cualquiera con el enlace". Es mejor mantenerlos privados y compartirlos solamente con el correo de la cuenta de servicio. El navegador nunca recibe las credenciales de Google: solicita `/media/...` a Veyra y Flask comprueba primero la sesión/perfil antes de pedir los bytes a Drive.

## Importante
Google Drive funciona para una plataforma personal con pocos usuarios, pero no es un CDN de vídeo. En esta v11 el tráfico Drive → Veyra → navegador pasa por tu servidor Flask. Si en el futuro hay muchos usuarios o mucho consumo, conviene migrar los vídeos a almacenamiento de objetos/CDN.

No subas jamás el JSON de la cuenta de servicio a GitHub ni lo incluyas dentro de `static/`.
