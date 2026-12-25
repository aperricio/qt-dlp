<h1 align="center">qt-dlp</h1>

<p align="center">
  <img src="img/qt-dlp.png" alt="qt-dlp" width="500">
</p>

<p align="center">
  Una interfaz gráfica sencilla y potente para <a href="https://github.com/yt-dlp/yt-dlp">yt-dlp</a>, escrita en Qt 6.
</p>

**qt-dlp** es un único archivo Python (PyQt6) que se integra con tu escritorio Qt/KDE: usa el tema, los iconos y la fuente del sistema, sin hojas de estilo propias. Está pensada como alternativa Qt, sin Flatpak ni dependencias de .NET, a aplicaciones GTK como Parabolic. No necesita entorno virtual: solo PyQt6, yt-dlp y ffmpeg instalados desde los repositorios de tu distribución.
 
## Características
 
- **Lista de descargas con perfiles por enlace.** Pega una o varias URLs, elige un perfil y pulsa *Añadir*. Cada fila recuerda su perfil, así que puedes mezclar en la misma lista un vídeo en 1080p, un MP3 y un álbum, y descargarlos cuando quieras.
- **Añadir no descarga.** Las URLs quedan como *Pendiente* hasta que pulses *Descargar todo* o el botón de descarga de su fila.
- **Pausa y reanudar**, global o por descarga. Al pausar se detiene yt-dlp conservando los archivos parciales; al reanudar continúa por donde iba.
- **Cola con límite** de descargas simultáneas, con barra de progreso, velocidad y tiempo restante por descarga.
- **Modo álbum de YouTube Music:** descarga el disco completo con las pistas de estudio, en MP3 a máxima calidad, con carátula y metadatos.
- **Carátula del disco como `cover.jpg`** (opcional): en el modo álbum puede guardar la carátula junto a las pistas, en la misma carpeta.
- **Miniaturas cuadradas en audio:** al incrustar la carátula en un MP3, Opus o M4A, se recorta al cuadrado central (una imagen de 1280×720 pasa a 720×720), como esperan los reproductores de música. No afecta a los vídeos.
- **Carpeta temporal:** los archivos parciales y el procesado ocurren en una carpeta temporal y, al terminar, el archivo final se mueve al destino.
- **Búsqueda integrada:** si en lugar de una URL escribes texto, busca en YouTube y muestra los resultados con vista previa; desde ahí puedes reproducirlos con tu reproductor o añadirlos a la lista de descargas.
- **Formatos a la carta:** una tabla con todos los formatos disponibles (incluidos los combinados) para elegir uno, o uno de vídeo y otro de audio.
- **Contenido con restricción de edad:** si yt-dlp lo pide, reintenta automáticamente con las cookies de tu navegador.
- **Notificaciones** del escritorio al terminar y registro completo de yt-dlp por descarga, para diagnosticar fallos.
 
## Requisitos
 
- Python 3.8 o superior
- [PyQt6](https://pypi.org/project/PyQt6/)
- [yt-dlp](https://github.com/yt-dlp/yt-dlp)
- [ffmpeg](https://ffmpeg.org/) (necesario para fusionar vídeo y audio, y para convertir a MP3; para MP3 hace falta un ffmpeg con soporte de `libmp3lame`)
- Opcional: `notify-send` (paquete `libnotify`) para los avisos del escritorio
- Opcional: un reproductor para la función *Reproducir* de las búsquedas: `mpv` (recomendado), `haruna`, `celluloid`, `vlc` o `smplayer`
 
## Instalación
 
Instala las dependencias con el gestor de paquetes de tu distribución.
 
Arch Linux:
 
```bash
sudo pacman -S python-pyqt6 yt-dlp ffmpeg libnotify
```
 
Debian / Ubuntu:
 
```bash
sudo apt install python3-pyqt6 yt-dlp ffmpeg libnotify-bin
```
 
En otras distribuciones, instala los paquetes equivalentes. Si tu distribución no empaqueta PyQt6, puedes instalarlo con `pip install PyQt6`.
 
> **Mantén yt-dlp actualizado.** YouTube y otros sitios cambian a menudo y las versiones antiguas dejan de funcionar. Si una descarga falla sin motivo claro, actualízalo primero.
 
Después, descarga el proyecto y ejecútalo:
 
```bash
git clone https://github.com/<tu-usuario>/qt-dlp.git
cd qt-dlp
python3 qt-dlp.py
```
 
La estructura del proyecto es esta:
 
```
qt-dlp/
├── qt-dlp.py        # la aplicación
├── img/
│   └── qt-dlp.png   # icono de la ventana
└── README.md
```
 
El icono se busca en `img/qt-dlp.png`, junto al script, así que puedes mover la carpeta donde quieras. Si no existe, se usa un icono del tema del sistema.
 
## Uso
 
1. **Pega** una o varias URLs (separadas por espacios o saltos de línea) en el campo superior. Si al abrir la aplicación hay una URL en el portapapeles, la rellena por ti. Si en vez de una URL escribes texto, se abre una [búsqueda](#búsqueda).
2. **Elige el perfil** en el desplegable situado entre la URL y *Añadir*. Por defecto es *Mejor calidad*.
3. Pulsa **Añadir** (o Intro). Las URLs aparecen en la lista como *Pendiente*, con su perfil indicado.
4. Pulsa **Descargar todo**, o el botón de descarga de una fila concreta.
 
El perfil y la carpeta de destino se fijan en el momento de añadir. Cambiar el desplegable después no afecta a lo que ya está en la lista.
 
### Búsqueda
 
Si escribes texto que no es un enlace (por ejemplo `lofi hip hop`) y pulsas Intro o *Añadir*, se abre una ventana con los 15 primeros resultados de YouTube. La búsqueda la hace el propio yt-dlp.
 
- A la izquierda se ve la vista previa del resultado seleccionado, con su título, canal y duración.
- **Añadir a la lista** (o doble clic) añade los resultados seleccionados a la lista de descargas, con el perfil que tengas elegido en ese momento. Puedes seleccionar varios con Ctrl o Mayús.
- **Reproducir** abre el vídeo en el primer reproductor que encuentre, por este orden: mpv, haruna, celluloid, vlc y smplayer (o el que indiques en *Configuración*). mpv, haruna y celluloid reciben la URL directamente; con los demás, la aplicación obtiene antes el enlace directo con yt-dlp, normalmente en 360p porque usa un único archivo con audio y vídeo. Si no hay ningún reproductor instalado, abre el vídeo en el navegador.
- La ventana puede quedarse abierta mientras trabajas, y una nueva búsqueda la reutiliza.
 
Los enlaces de YouTube escritos sin `https://` (como `youtu.be/abc`) se reconocen como URL, no como búsqueda.
 
### Botones
 
Debajo de la lista:
 
| Botón | Qué hace |
|---|---|
| **Descargar todo** | Descarga los pendientes, reanuda los pausados y reintenta los cancelados o con error. |
| **Pausar todo** | Pausa lo que esté descargando o esperando en la cola. |
 
En cada fila:
 
| Botón | Qué hace |
|---|---|
| Descargar | Inicia la descarga (o la repite si ya había terminado o fallado). |
| Pausar / Reanudar | Pausa la descarga o la continúa. No se puede pausar mientras se fusiona o convierte el archivo. |
| Cancelar | Detiene la descarga. |
| Eliminar | La quita de la lista (cancelándola antes si estaba activa). |
 
Doble clic en una fila abre la carpeta del archivo. El menú contextual (clic derecho) ofrece *Abrir carpeta*, *Copiar URL* y *Ver registro*, con la salida completa de yt-dlp. **Limpiar terminadas** quita de la lista las completadas, canceladas y fallidas.
 
### Perfiles
 
| Perfil | Equivale a |
|---|---|
| Mejor calidad | Mejor vídeo y mejor audio disponibles |
| 1080p / 720p / 480p | Mejor calidad con ese límite de altura |
| Audio MP3 / Opus / M4A | Solo audio, extraído en ese formato |
| Álbum MP3 (YouTube Music) | Ver más abajo |
| Personalizado (…) | Los formatos que elijas con el botón **Formatos…** |
 
**Formatos…** abre una tabla con todos los formatos del primer enlace del campo. Selecciona uno, o uno de vídeo y otro de audio (Ctrl+clic) para combinarlos. El resultado se añade al desplegable como perfil personalizado.
 
### Modo álbum de YouTube Music
 
El perfil *Álbum MP3 (YouTube Music)* descarga el disco completo con las pistas de estudio, en MP3 a máxima calidad, con carátula y metadatos, dentro de una carpeta con el nombre del disco y las pistas numeradas (`01 - …`, `02 - …`).
 
Acepta cualquier URL que contenga `list=` (por ejemplo el enlace `watch?v=…&list=OLAK5uy_…` de la primera canción) o directamente el ID `OLAK5uy_…`. La aplicación lo convierte internamente en la URL de la lista del álbum (`https://music.youtube.com/playlist?list=…`), que es la que enlaza las pistas de estudio. La carátula incrustada se recorta al cuadrado central (se puede desactivar en *Configuración*). Mientras descarga, el estado muestra el avance por pistas (*Descargando 3/12*).
 
Si alguna pista no se puede descargar (por ejemplo, no está disponible en tu país), el resto se descarga igualmente y la fila queda como *Terminada con errores*. El registro indica qué pista falló.
 
### Carpetas
 
- **Destino:** por defecto, tu Escritorio. Se cambia con el botón de carpeta de la ventana principal. En *Configuración* puedes activar *Preguntar la carpeta en cada descarga*.
- **Carpeta temporal:** por defecto, tu carpeta de Descargas. Aquí se guardan los archivos parciales (`.part`) mientras se descarga y, al terminar, el archivo final se mueve al destino. Se cambia en *Configuración*; si la dejas vacía, se descarga directamente en el destino.
 
Los archivos parciales permanecen en la carpeta temporal mientras la descarga no termine, para poder reanudarla. Si cancelas una descarga para siempre, bórralos a mano.
 
## Configuración
 
Se abre con el botón de engranaje. Los ajustes se guardan en `~/.config/qt-dlp/Config.conf`.
 
| Opción | Por defecto | Descripción |
|---|---|---|
| Navegador para cookies | firefox | Solo se usa si el contenido tiene restricción de edad. `none` desactiva el uso de cookies. |
| Descargas simultáneas | 2 | De 1 a 8. |
| Preguntar la carpeta en cada descarga | no | Abre un selector de carpeta cada vez que pulsas *Añadir*. |
| Incrustar metadatos | sí | |
| Incrustar miniatura | no | |
| Guardar la carátula como cover.jpg | no | Solo en el modo álbum: al terminar, guarda `cover.jpg` en la carpeta del disco. Es la misma imagen que se incrusta en las pistas, así que sale cuadrada si la opción de recorte está activada. |
| Recortar la miniatura a cuadrada en audio | sí | Solo en descargas de audio con miniatura incrustada (incluido el modo álbum). Recorta el centro de la imagen; si ya es cuadrada, no la toca. |
| Incrustar subtítulos (es, en) | no | |
| Quitar patrocinios (SponsorBlock) | no | Elimina los segmentos de tipo *sponsor*. |
| Descargar listas completas | no | Si una URL es una lista de reproducción, descarga todos sus vídeos. |
| Plantilla de nombre | `%(title)s [%(id)s].%(ext)s` | [Plantilla de salida de yt-dlp](https://github.com/yt-dlp/yt-dlp#output-template). |
| Argumentos extra de yt-dlp | (vacío) | Se añaden tal cual a la línea de comandos, por ejemplo `--limit-rate 2M`. |
| Reproductor de las búsquedas | (vacío) | Comando del reproductor, con argumentos si quieres (`mpv --fs`). Vacío = automático. |
| Carpeta temporal | Descargas | Ver el apartado *Carpetas*. |
 
## Solución de problemas
 
- **Una descarga falla.** Pulsa clic derecho en la fila y elige *Ver registro*: muestra el comando exacto y toda la salida de yt-dlp. Si el error parece de extracción, actualiza yt-dlp.
- **Un enlace `embed` con `list=` falla.** En las URLs de tipo `youtube.com/embed/ID?list=ID`, yt-dlp interpreta el valor de `list=` como una lista de reproducción, y un ID de vídeo no lo es. Quita ese parámetro, usa `playlist=` en su lugar o usa el enlace normal `watch?v=ID`.
- **«No encuentro en el PATH: yt-dlp / ffmpeg».** Instálalos con el gestor de paquetes de tu distribución. La aplicación los busca en el `PATH`.
- **No aparecen los avisos del escritorio.** Instala `libnotify` (`notify-send`). Sin él, la aplicación funciona igual, pero sin notificaciones.
 
## Aviso
 
Descarga solo contenido que tengas derecho a descargar y respeta los términos de servicio de cada sitio. Esta aplicación es solo una interfaz para yt-dlp y no tiene relación con YouTube ni con sus autores.
 
## Agradecimientos
 
- [yt-dlp](https://github.com/yt-dlp/yt-dlp), que hace todo el trabajo pesado.
- [Qt](https://www.qt.io/) y [PyQt6](https://www.riverbankcomputing.com/software/pyqt/).
