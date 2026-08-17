# Veyra v12 — Google Drive sencillo

Veyra v12 elimina la cuenta de servicio, el JSON de credenciales y Google Drive API para los vídeos.

## Cómo añadir una película
1. Sube el MP4 a Google Drive.
2. Pulsa Compartir.
3. En Acceso general selecciona `Cualquier persona con el enlace`.
4. Permiso: `Lector`.
5. Copia el enlace.
6. En Admin > contenido selecciona `Google Drive (enlace público)`.
7. Pega el enlace y guarda.

Ejemplo:
https://drive.google.com/file/d/ID_DEL_ARCHIVO/view?usp=sharing

Veyra extrae el ID y reproduce:
https://drive.google.com/file/d/ID_DEL_ARCHIVO/preview

El mismo sistema funciona para episodios y tráilers.

## Actualizar desde v11
Ejecuta `migration_v12.sql` una sola vez. No modifica tablas: sirve para dejar registrada la actualización.
Los IDs de Drive que ya guardaste en v11 siguen siendo compatibles.

## Importante
- El archivo de Drive debe ser visible para `Cualquier persona con el enlace`.
- Ya NO necesitas GOOGLE_SERVICE_ACCOUNT_FILE, GOOGLE_SERVICE_ACCOUNT_JSON, client_email ni compartir carpetas con una cuenta de servicio.
- Los vídeos locales continúan funcionando.
- Google Drive usa su reproductor embebido para los vídeos de Drive. Por esa razón, las funciones del reproductor propio de Veyra (progreso exacto, subtítulos VTT propios, velocidad/control personalizado y autoplay de siguiente episodio) siguen disponibles para archivos locales, pero no pueden controlar internamente el iframe de Drive.
- Google Drive no es un CDN de streaming; para uso privado y pocos usuarios puede ser suficiente.
