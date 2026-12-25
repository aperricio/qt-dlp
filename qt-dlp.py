#!/usr/bin/env python3
"""qt-dlp: interfaz Qt para yt-dlp.

Dependencias: PyQt6, yt-dlp y ffmpeg (en Arch: python-pyqt6 yt-dlp ffmpeg)
Opcional: libnotify (notify-send) para avisar al terminar una descarga.
"""
import json
import re
import shlex
import shutil
import subprocess
import sys
from collections import deque
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from PyQt6.QtCore import (QObject, QProcess, QSettings, QStandardPaths, Qt,
                          QTimer, QUrl, pyqtSignal)
from PyQt6.QtGui import QDesktopServices, QFontDatabase, QIcon, QPixmap
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog,
                             QDialogButtonBox, QFileDialog, QFormLayout,
                             QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                             QMainWindow, QMenu, QMessageBox, QPlainTextEdit,
                             QProgressBar,
                             QPushButton, QSpinBox, QToolButton,
                             QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

ICON = Path(__file__).resolve().parent / "img" / "qt-dlp.png"
ROLE = Qt.ItemDataRole.UserRole

BROWSERS = ["firefox", "chrome", "chromium", "edge", "brave", "opera",
            "vivaldi", "librewolf", "none"]
PRESETS = [
    ("Mejor calidad", ["-f", "bv*+ba/b"]),
    ("1080p", ["-f", "bv*[height<=1080]+ba/b[height<=1080]"]),
    ("720p", ["-f", "bv*[height<=720]+ba/b[height<=720]"]),
    ("480p", ["-f", "bv*[height<=480]+ba/b[height<=480]"]),
    ("Audio MP3", ["-x", "--audio-format", "mp3"]),
    ("Audio Opus", ["-x", "--audio-format", "opus"]),
    ("Audio M4A", ["-x", "--audio-format", "m4a"]),
]
ALBUM_NAME = "Álbum MP3 (YouTube Music)"
ALBUM_ARGS = ["-x", "--audio-format", "mp3", "--audio-quality", "0",
              "--embed-thumbnail", "--embed-metadata"]
ALBUM_TEMPLATE = "%(playlist_title)s/%(playlist_index)02d - %(title)s.%(ext)s"
# Recorte central a cuadrado: 1280x720 -> 720x720 (una imagen ya cuadrada no cambia)
SQUARE_PPA = 'ThumbnailsConvertor+FFmpeg_o:-c:v mjpeg -vf crop="\'min(iw,ih)\':\'min(iw,ih)\'"'
ALBUM_ID = re.compile(r"OLAK5uy_[\w-]+")
# Búsqueda: reproductores que abren URLs de YouTube por sí solos (usan yt-dlp)
PLAYERS = ["mpv", "haruna", "celluloid", "vlc", "smplayer"]
MPV_FAMILY = {"mpv", "haruna", "celluloid"}
SEARCH_COUNT = 15
THUMB_URL = "https://i.ytimg.com/vi/{id}/mqdefault.jpg"
CHECKS = [
    ("ask_dest", "Preguntar la carpeta en cada descarga"),
    ("embed_metadata", "Incrustar metadatos"),
    ("embed_thumbnail", "Incrustar miniatura"),
    ("square_thumb", "Recortar la miniatura a cuadrada en audio (recorte central)"),
    ("album_cover", "Guardar la carátula como cover.jpg en los álbumes de YouTube Music"),
    ("embed_subs", "Incrustar subtítulos (es, en)"),
    ("sponsorblock", "Quitar patrocinios (SponsorBlock)"),
    ("playlists", "Descargar listas de reproducción completas"),
]
AGE_HINTS = ("confirm your age", "age-restricted", "age verification")
PREFIX = "QTDLP|"
PROGRESS_TEMPLATE = ("download:" + PREFIX + "%(progress.downloaded_bytes)s|"
                     "%(progress.total_bytes)s|%(progress.total_bytes_estimate)s|"
                     "%(progress.speed)s|%(progress.eta)s")


def human_size(n):
    for unit in ("B", "KiB", "MiB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.2f} GiB"


def num(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def album_url(token):
    """URL canónica de la lista del álbum (pistas de estudio) o None si no hay lista."""
    if ALBUM_ID.fullmatch(token):
        return f"https://music.youtube.com/playlist?list={token}"
    ids = parse_qs(urlparse(token).query).get("list")
    return f"https://music.youtube.com/playlist?list={ids[0]}" if ids else None


def as_url(token, album_mode=False):
    """URL a partir de lo escrito (acepta youtube.com/... sin https://) o None."""
    if token.startswith(("http://", "https://")):
        return token
    if re.match(r"(www\.|m\.|music\.)?(youtube\.com|youtube-nocookie\.com|youtu\.be)/", token):
        return "https://" + token
    if album_mode and ALBUM_ID.fullmatch(token):
        return token
    return None


def fmt_duration(seconds):
    if not seconds:
        return "—"
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


class Config:
    def __init__(self):
        self.s = QSettings("qt-dlp", "Config")
        desktop = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DesktopLocation)
        downloads = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DownloadLocation)
        self.defaults = {
            "preferred_browser": "firefox", "max_parallel": 2, "ask_dest": False,
            "embed_metadata": True, "embed_thumbnail": False, "square_thumb": True, "album_cover": False,
            "embed_subs": False, "sponsorblock": False, "playlists": False,
            "template": "%(title)s [%(id)s].%(ext)s", "extra": "", "player": "",
            "dest": desktop, "temp": downloads,
        }

    def get(self, key):
        default = self.defaults[key]
        return self.s.value(key, default, type=type(default))

    def set(self, key, value):
        self.s.setValue(key, value)


class Job(QObject):
    """Una descarga = un proceso yt-dlp."""
    changed = pyqtSignal(object)
    done = pyqtSignal(object)

    def __init__(self, url, fmt_args, dest, cfg, album=False, profile=""):
        super().__init__()
        self.url, self.fmt_args, self.dest, self.cfg = url, fmt_args, dest, cfg
        self.album, self.profile = album, profile
        self.proc, self.gen = None, 0
        self.reset()

    def reset(self):
        self.title, self.state = self.url, "Pendiente"
        self.percent, self.speed, self.eta = 0.0, "", ""
        self.use_cookies = self.cancelled = self.paused = False
        self.filepath, self.last_lines, self.buf, self.item_info = None, [], "", ""
        self.errors, self.item_total, self.log = [], 0, deque(maxlen=500)

    @property
    def failed(self):
        return self.state.startswith(("Error", "Terminada con errores"))

    def running(self):
        return (self.proc is not None
                and self.proc.state() != QProcess.ProcessState.NotRunning)

    def build_args(self):
        c = self.cfg
        playlist = self.album or c.get("playlists")
        template = ALBUM_TEMPLATE if self.album else c.get("template")
        a = (["--ignore-config"] if self.album else []) + [
             "--newline", "--progress-template", PROGRESS_TEMPLATE,
             "--yes-playlist" if playlist else "--no-playlist",
             "-P", self.dest, "-o", template] + self.fmt_args
        temp = c.get("temp")
        if temp and Path(temp).resolve() != Path(self.dest).resolve():
            a += ["-P", "temp:" + temp]  # parciales aquí; el final se mueve a dest
        if c.get("embed_metadata"):
            a.append("--embed-metadata")
        if c.get("embed_thumbnail"):
            a.append("--embed-thumbnail")
        if c.get("embed_subs"):
            a += ["--embed-subs", "--sub-langs", "es.*,en.*"]
        if c.get("sponsorblock"):
            a += ["--sponsorblock-remove", "sponsor"]
        if self.use_cookies:
            a += ["--cookies-from-browser", c.get("preferred_browser")]
        embeds = c.get("embed_thumbnail") or "--embed-thumbnail" in self.fmt_args
        if embeds and "-x" in self.fmt_args and c.get("square_thumb"):
            a += ["--convert-thumbnails", "jpg", "--ppa", SQUARE_PPA]
        a += shlex.split(c.get("extra"))
        return a + [self.url]

    def start(self):
        if self.proc:
            self.proc.deleteLater()
        self.gen += 1
        self.cancelled, self.paused, self.last_lines, self.buf = False, False, [], ""
        self.state = "Iniciando…"
        temp = self.cfg.get("temp")
        if temp:
            try:
                Path(temp).mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.on_output)
        self.proc.errorOccurred.connect(self.on_error)
        self.proc.finished.connect(self.on_finished)
        args = self.build_args()
        self.log.append("$ yt-dlp " + shlex.join(args))
        self.proc.start("yt-dlp", args)
        self.changed.emit(self)

    def on_output(self):
        self.buf += bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        *lines, self.buf = self.buf.replace("\r", "\n").split("\n")
        for line in lines:
            if line.strip():
                self.parse(line.strip())
        self.changed.emit(self)

    def parse(self, line):
        if line.startswith(PREFIX):
            _, done, total, est, speed, eta = (line.split("|") + [""] * 5)[:6]
            tot, got = num(total) or num(est), num(done)
            if tot and got is not None:
                self.percent = min(100.0, got / tot * 100)
            sp, e = num(speed), num(eta)
            self.speed = f"{human_size(sp)}/s" if sp else ""
            self.eta = f"{int(e) // 60}:{int(e) % 60:02d}" if e is not None else ""
            if not (self.paused or self.cancelled):
                self.state = f"Descargando {self.item_info}".strip()
            return
        self.last_lines = (self.last_lines + [line])[-6:]
        self.log.append(line)
        if line.startswith("ERROR"):
            self.errors.append(line)
        item = re.match(r"\[download\] Downloading item (\d+) of (\d+)", line)
        if item:
            self.item_info = f"{item.group(1)}/{item.group(2)}"
            self.item_total = int(item.group(2))
        elif line.startswith("[download] Destination:"):
            self.filepath = line.split(":", 1)[1].strip()
            self.title = re.sub(r"\.f[\w-]+$", "", Path(self.filepath).stem)
        elif line.startswith("[Merger]") and '"' in line:
            self.filepath = line.split('"')[1]
            self.state = "Procesando"
        elif line.startswith("[ExtractAudio] Destination:"):
            self.filepath = line.split(":", 1)[1].strip()
            self.state = "Procesando"
        elif line.startswith("[MoveFiles]"):
            moved = re.search(r'Moving file "(.*)" to "(.*)"', line)
            if moved:
                self.filepath = moved.group(2)
        elif line.startswith(("[ExtractAudio]", "[EmbedThumbnail]", "[Metadata]",
                              "[EmbedSubtitle]", "[Merger]")):
            self.state = "Procesando"

    def on_error(self, err):
        if err == QProcess.ProcessError.FailedToStart:
            self.state = "Error: no se pudo ejecutar yt-dlp"
            self.changed.emit(self)
            self.done.emit(self)

    def on_finished(self, code, _status):
        text = " ".join(self.last_lines).lower()
        if code == 0:
            self.state, self.percent, self.speed, self.eta = "Completado", 100.0, "", ""
        elif self.paused:
            self.state, self.speed, self.eta = "Pausado", "", ""
        elif self.cancelled:
            self.state, self.speed, self.eta = "Cancelado", "", ""
        elif (not self.use_cookies and self.cfg.get("preferred_browser") != "none"
              and any(h in text for h in AGE_HINTS)):
            self.use_cookies = True  # restricción de edad: reintento con cookies
            self.start()
            return
        else:
            n = len(self.errors)
            if self.item_total and n < self.item_total:
                # lista con alguna pista fallida (p. ej. no disponible en tu país)
                self.state = "Terminada con errores" + (f" ({n})" if n else "")
            else:
                msg = (self.errors or self.last_lines or [f"código {code}"])[-1]
                self.state = "Error: " + msg[:120]
        if (self.album and self.cfg.get("album_cover")
                and (self.state == "Completado" or self.state.startswith("Terminada"))):
            self.save_cover()
        self.changed.emit(self)
        self.done.emit(self)

    def save_cover(self):
        """Extrae la carátula incrustada de una pista y la guarda como cover.jpg."""
        folder = Path(self.filepath).parent if self.filepath else None
        tracks = sorted(folder.glob("*.mp3")) if folder and folder.is_dir() else []
        if not tracks:
            self.log.append("[qt-dlp] No encuentro pistas MP3 de donde sacar la carátula")
            return
        out = folder / "cover.jpg"
        proc = QProcess(self)
        proc.finished.connect(lambda code, _s: self._cover_done(code, out, proc))
        self.log.append(f"[qt-dlp] Guardando la carátula en {out}")
        proc.start("ffmpeg", ["-y", "-loglevel", "error", "-i", str(tracks[0]),
                              "-map", "0:v:0", "-frames:v", "1", "-q:v", "1", str(out)])

    def _cover_done(self, code, out, proc):
        if code == 0 and out.exists():
            self.log.append("[qt-dlp] cover.jpg guardada")
        else:
            err = bytes(proc.readAllStandardError()).decode("utf-8", "replace").strip()
            self.log.append("[qt-dlp] No se pudo guardar cover.jpg: " + err[:200])
        proc.deleteLater()

    def cancel(self):
        self.cancelled = True
        if self.running():
            self.state = "Cancelando…"
            self.proc.terminate()
            self._kill_later()
            self.changed.emit(self)
        elif self.state in ("En cola", "Pausado"):
            self.state = "Cancelado"
            self.changed.emit(self)

    def pause(self):
        """Pausar = parar el proceso conservando el .part; al reanudar continúa."""
        if self.cancelled:
            return
        if self.running():
            if self.state == "Procesando":
                return  # no interrumpir la fusión/conversión
            self.paused = True
            self.state = "Pausando…"
            self.proc.terminate()
            self._kill_later()
            self.changed.emit(self)
        elif self.state == "En cola":
            self.state = "Pausado"
            self.changed.emit(self)

    def resume(self):
        if self.state == "Pausado":
            self.state = "En cola"
            self.changed.emit(self)

    def _kill_later(self):
        """Si no obedece a SIGTERM en 3 s, SIGKILL, pero solo a ESE proceso."""
        gen = self.gen
        QTimer.singleShot(3000, lambda: self._kill(gen))

    def _kill(self, gen):
        if gen == self.gen and self.running():
            self.proc.kill()


class SettingsDialog(QDialog):
    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("Configuración")
        self.setMinimumWidth(460)
        form = QFormLayout(self)

        self.browser = QComboBox()
        self.browser.addItems(BROWSERS)
        self.browser.setCurrentText(cfg.get("preferred_browser"))
        self.browser.setToolTip("Solo se usa si el vídeo tiene restricción de edad. "
                                "'none' = nunca usar cookies.")
        form.addRow("Navegador para cookies:", self.browser)

        self.parallel = QSpinBox()
        self.parallel.setRange(1, 8)
        self.parallel.setValue(cfg.get("max_parallel"))
        form.addRow("Descargas simultáneas:", self.parallel)

        self.checks = {}
        for key, label in CHECKS:
            box = QCheckBox(label)
            box.setChecked(cfg.get(key))
            self.checks[key] = box
            form.addRow(box)

        self.template = QLineEdit(cfg.get("template"))
        form.addRow("Plantilla de nombre:", self.template)
        self.extra = QLineEdit(cfg.get("extra"))
        self.extra.setPlaceholderText("p. ej. --limit-rate 2M")
        form.addRow("Argumentos extra de yt-dlp:", self.extra)

        self.player = QLineEdit(cfg.get("player"))
        self.player.setPlaceholderText("vacío = automático (mpv, haruna, celluloid, vlc, smplayer)")
        form.addRow("Reproductor de las búsquedas:", self.player)

        self.temp = QLineEdit(cfg.get("temp"))
        self.temp.setPlaceholderText("vacío = descargar directamente en el destino")
        self.temp.setToolTip("Aquí van los archivos parciales (.part) y el procesado; "
                             "al terminar, el archivo final se mueve al destino.")
        browse = QPushButton(QIcon.fromTheme("folder-open"), "")
        browse.clicked.connect(self.browse_temp)
        temp_row = QHBoxLayout()
        temp_row.addWidget(self.temp, 1)
        temp_row.addWidget(browse)
        form.addRow("Carpeta temporal:", temp_row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def browse_temp(self):
        path = QFileDialog.getExistingDirectory(self, "Carpeta temporal", self.temp.text())
        if path:
            self.temp.setText(path)

    def save(self):
        self.cfg.set("preferred_browser", self.browser.currentText())
        self.cfg.set("max_parallel", self.parallel.value())
        for key, box in self.checks.items():
            self.cfg.set(key, box.isChecked())
        self.cfg.set("template", self.template.text().strip() or self.cfg.defaults["template"])
        self.cfg.set("extra", self.extra.text().strip())
        self.cfg.set("player", self.player.text().strip())
        self.cfg.set("temp", self.temp.text().strip())
        self.accept()


class FormatsDialog(QDialog):
    """Tabla de formatos para elegir a mano (incluye los combinados)."""

    def __init__(self, url, cfg, parent=None):
        super().__init__(parent)
        self.url, self.cfg = url, cfg
        self.format_spec, self.use_cookies, self.proc = None, False, None
        self.setWindowTitle("Formatos disponibles")
        self.resize(840, 480)
        lay = QVBoxLayout(self)
        self.info = QLabel("Obteniendo formatos…")
        self.info.setWordWrap(True)
        lay.addWidget(self.info)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["ID", "Ext", "Resolución", "FPS", "Vídeo",
                                   "Audio", "Tamaño", "Notas"])
        self.tree.setRootIsDecorated(False)
        self.tree.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        lay.addWidget(self.tree, 1)
        lay.addWidget(QLabel("Elige un formato, o uno de vídeo y otro de audio "
                             "(Ctrl+clic) para combinarlos."))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        if url:
            self.fetch()
        else:
            self.info.setText("Escribe primero una URL en la ventana principal.")

    def fetch(self):
        args = ["--dump-single-json", "--no-playlist"]
        if self.use_cookies:
            args += ["--cookies-from-browser", self.cfg.get("preferred_browser")]
        self.proc = QProcess(self)
        self.proc.finished.connect(self.on_fetched)
        self.proc.errorOccurred.connect(
            lambda _e: self.info.setText("No se pudo ejecutar yt-dlp."))
        self.proc.start("yt-dlp", args + [self.url])

    def on_fetched(self, code, _status):
        out = bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        err = bytes(self.proc.readAllStandardError()).decode("utf-8", "replace")
        if code != 0:
            if (not self.use_cookies and self.cfg.get("preferred_browser") != "none"
                    and any(h in err.lower() for h in AGE_HINTS)):
                self.use_cookies = True
                self.fetch()
                return
            self.info.setText("Error: " + (err.strip().splitlines() or ["desconocido"])[-1][:300])
            return
        info = json.loads(out)
        self.info.setText(info.get("title", self.url))
        formats = sorted(info.get("formats", []),
                         key=lambda f: (f.get("height") or 0, f.get("tbr") or 0),
                         reverse=True)
        short = lambda c: "—" if c == "none" else (c or "?").split(".")[0]
        for f in formats:
            v, a = f.get("vcodec"), f.get("acodec")
            if (v == "none" and a == "none") or f.get("ext") == "mhtml":
                continue
            kind = "audio" if v == "none" else "video" if a == "none" else "both"
            size = f.get("filesize") or f.get("filesize_approx")
            res = f.get("resolution") or (f"{f['height']}p" if f.get("height") else "—")
            item = QTreeWidgetItem([
                f["format_id"], f.get("ext", ""), res,
                str(int(f["fps"])) if f.get("fps") else "", short(v), short(a),
                human_size(size) if size else "?", f.get("format_note") or ""])
            item.setData(0, ROLE, (f["format_id"], kind))
            self.tree.addTopLevelItem(item)
        for col in range(7):
            self.tree.resizeColumnToContents(col)

    def accept(self):
        sel = sorted((i.data(0, ROLE) for i in self.tree.selectedItems()),
                     key=lambda t: t[1] == "audio")
        kinds = [k for _, k in sel]
        if len(sel) == 1 or kinds == ["video", "audio"]:
            self.format_spec = "+".join(i for i, _ in sel)
            super().accept()
        else:
            self.info.setText("Elige un solo formato, o uno de vídeo y uno de audio.")


class SearchDialog(QDialog):
    """Resultados de una búsqueda en YouTube: vista previa, reproducir o añadir a la lista."""

    def __init__(self, main, query):
        super().__init__(main)
        self.main, self.cfg = main, main.cfg
        self.proc, self.buf = None, ""
        self.cache, self.pending, self.current_id = {}, set(), None
        self.net = QNetworkAccessManager(self)
        self.net.finished.connect(self.on_thumb)
        self.setWindowTitle("Buscar en YouTube")
        self.resize(940, 470)

        outer = QVBoxLayout(self)
        top = QHBoxLayout()
        self.query = QLineEdit()
        self.query.returnPressed.connect(self.run_search)
        go = QPushButton(QIcon.fromTheme("edit-find"), "Buscar")
        go.clicked.connect(self.run_search)
        top.addWidget(self.query, 1)
        top.addWidget(go)
        outer.addLayout(top)

        body = QHBoxLayout()
        left = QVBoxLayout()
        self.preview = QLabel("Selecciona un resultado")
        self.preview.setFixedSize(320, 180)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setFrameShape(QLabel.Shape.StyledPanel)
        self.info = QLabel()
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setWordWrap(True)
        self.info.setFixedWidth(320)
        left.addWidget(self.preview)
        left.addWidget(self.info)
        left.addStretch()
        body.addLayout(left)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Título", "Canal", "Duración"])
        self.tree.setRootIsDecorated(False)
        self.tree.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        header = self.tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, width in ((1, 150), (2, 70)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            self.tree.setColumnWidth(col, width)
        self.tree.itemSelectionChanged.connect(self.on_select)
        self.tree.itemDoubleClicked.connect(lambda *_: self.add_selected())
        self.tree.setToolTip("Doble clic: añadir a la lista de descargas")
        body.addWidget(self.tree, 1)
        outer.addLayout(body, 1)

        bottom = QHBoxLayout()
        self.status = QLabel("")
        play = QPushButton(QIcon.fromTheme("media-playback-start"), "Reproducir")
        play.clicked.connect(self.play)
        add = QPushButton(QIcon.fromTheme("list-add"), "Añadir a la lista")
        add.clicked.connect(self.add_selected)
        close = QPushButton(QIcon.fromTheme("window-close"), "Cerrar")
        close.clicked.connect(self.close)
        for w, stretch in ((self.status, 1), (play, 0), (add, 0), (close, 0)):
            bottom.addWidget(w, stretch)
        outer.addLayout(bottom)
        self.search(query)

    # ---------- búsqueda ----------
    def run_search(self):
        self.search(self.query.text())

    def search(self, query):
        query = query.strip()
        self.query.setText(query)
        if not query:
            return
        if self.proc is not None and self.proc.state() != QProcess.ProcessState.NotRunning:
            self.proc.kill()
        self.tree.clear()
        self.current_id, self.buf = None, ""
        self.preview.setPixmap(QPixmap())
        self.preview.setText("Selecciona un resultado")
        self.info.clear()
        self.status.setText("Buscando…")
        proc = QProcess(self)
        self.proc = proc
        proc.readyReadStandardOutput.connect(lambda: self.on_output(proc))
        proc.finished.connect(lambda code, _s: self.on_finished(proc, code))
        proc.errorOccurred.connect(
            lambda err: self.on_failed(proc) if err == QProcess.ProcessError.FailedToStart else None)
        proc.start("yt-dlp", ["--flat-playlist", "--dump-json", "--no-warnings",
                              f"ytsearch{SEARCH_COUNT}:{query}"])

    def shutdown(self):
        if self.proc is not None and self.proc.state() != QProcess.ProcessState.NotRunning:
            self.proc.kill()
            self.proc.waitForFinished(500)

    def on_failed(self, proc):
        if proc is self.proc:
            self.status.setText("No se pudo ejecutar yt-dlp")

    def on_output(self, proc):
        if proc is not self.proc:
            return
        self.buf += bytes(proc.readAllStandardOutput()).decode("utf-8", "replace")
        *lines, self.buf = self.buf.split("\n")
        for line in lines:
            try:
                self.add_entry(json.loads(line))
            except ValueError:
                continue

    def add_entry(self, entry):
        vid = entry.get("id")
        if not vid:
            return
        data = {"id": vid, "title": entry.get("title") or vid,
                "channel": entry.get("channel") or entry.get("uploader") or "",
                "duration": entry.get("duration"),
                "url": f"https://www.youtube.com/watch?v={vid}"}
        item = QTreeWidgetItem([data["title"], data["channel"], fmt_duration(data["duration"])])
        item.setData(0, ROLE, data)
        self.tree.addTopLevelItem(item)
        if self.tree.topLevelItemCount() == 1:
            self.tree.setCurrentItem(item)

    def on_finished(self, proc, code):
        if proc is not self.proc:
            return
        count = self.tree.topLevelItemCount()
        if count:
            self.status.setText(f"{count} resultados")
        elif code != 0:
            err = bytes(proc.readAllStandardError()).decode("utf-8", "replace").strip()
            self.status.setText("Error en la búsqueda: " + (err.splitlines() or ["desconocido"])[-1][:200])
        else:
            self.status.setText("Sin resultados")

    # ---------- vista previa ----------
    def on_select(self):
        items = self.tree.selectedItems()
        if not items:
            return
        data = items[0].data(0, ROLE)
        self.current_id = data["id"]
        self.info.setText(f"{data['title']}\n{data['channel']} · {fmt_duration(data['duration'])}")
        self.show_thumb(data["id"])

    def show_thumb(self, vid):
        if vid in self.cache:
            pix = self.cache[vid]
            if pix is None:
                self.preview.setPixmap(QPixmap())
                self.preview.setText("(sin vista previa)")
            else:
                self.preview.setPixmap(pix)
            return
        self.preview.setPixmap(QPixmap())
        self.preview.setText("Cargando…")
        if vid in self.pending:
            return
        self.pending.add(vid)
        request = QNetworkRequest(QUrl(THUMB_URL.format(id=vid)))
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        self.net.get(request).setProperty("vid", vid)

    def on_thumb(self, reply):
        vid = reply.property("vid")
        pix = QPixmap()
        ok = (reply.error() == QNetworkReply.NetworkError.NoError
              and pix.loadFromData(reply.readAll()))
        self.cache[vid] = pix.scaled(
            320, 180, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation) if ok else None
        self.pending.discard(vid)
        reply.deleteLater()
        if vid == self.current_id:
            self.show_thumb(vid)

    # ---------- acciones ----------
    def add_selected(self):
        items = self.tree.selectedItems()
        if not items:
            self.status.setText("Selecciona algún resultado")
            return
        urls = [i.data(0, ROLE)["url"] for i in items]
        if self.main.queue_urls(urls):
            self.status.setText(f"{len(urls)} añadida(s) a la lista · perfil: "
                                f"{self.main.preset.currentText()}")

    def find_player(self):
        custom = self.cfg.get("player").strip()
        for name in ([custom] if custom else PLAYERS):
            cmd = shlex.split(name)
            if cmd and shutil.which(cmd[0]):
                return cmd
        return None

    def play(self):
        items = self.tree.selectedItems()
        if not items:
            self.status.setText("Selecciona algún resultado")
            return
        url = items[0].data(0, ROLE)["url"]
        cmd = self.find_player()
        if not cmd:
            QDesktopServices.openUrl(QUrl(url))
            self.status.setText("No encuentro ningún reproductor: lo abro en el navegador")
        elif Path(cmd[0]).name in MPV_FAMILY:
            self.launch(cmd + [url])
        else:  # reproductores que no entienden YouTube: se les pasa el enlace directo
            self.status.setText(f"Obteniendo el enlace directo para {Path(cmd[0]).name}…")
            proc = QProcess(self)
            proc.finished.connect(lambda code, _s: self.on_resolved(proc, code, cmd))
            proc.start("yt-dlp", ["-g", "-f", "b/w", "--no-playlist", url])

    def on_resolved(self, proc, code, cmd):
        lines = bytes(proc.readAllStandardOutput()).decode("utf-8", "replace").split()
        proc.deleteLater()
        if code == 0 and lines:
            self.launch(cmd + [lines[0]])
        else:
            self.status.setText("No se pudo obtener el enlace de reproducción")

    def launch(self, cmd):
        try:
            subprocess.Popen(cmd, start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.status.setText("Reproduciendo con " + Path(cmd[0]).name)
        except OSError as exc:
            self.status.setText(f"No se pudo lanzar {cmd[0]}: {exc}")


class LogDialog(QDialog):
    """Salida completa de yt-dlp para una descarga (útil para diagnosticar errores)."""

    def __init__(self, job, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Registro de yt-dlp")
        self.resize(780, 420)
        lay = QVBoxLayout(self)
        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        view.setPlainText("\n".join(job.log) or "(todavía no hay salida)")
        lay.addWidget(view)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)


class RowActions(QWidget):
    """Botones de una descarga: descargar, pausar/reanudar, cancelar y eliminar."""

    def __init__(self, window, job):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 0, 2, 0)
        lay.setSpacing(2)

        def tool(icon, tip, slot):
            btn = QToolButton()
            btn.setIcon(QIcon.fromTheme(icon))
            btn.setToolTip(tip)
            btn.setAutoRaise(True)
            btn.clicked.connect(slot)
            lay.addWidget(btn)
            return btn

        self.download = tool("download", "Descargar", lambda: window.start_jobs([job]))
        self.pause = tool("media-playback-pause", "Pausar", lambda: window.toggle_pause(job))
        self.cancel = tool("process-stop", "Cancelar", lambda: job.cancel())
        self.remove = tool("edit-delete", "Eliminar de la lista", lambda: window.remove(job))

    def sync(self, job):
        busy = job.running() or job.state == "En cola"
        paused = job.state == "Pausado"
        transitional = job.state in ("Procesando", "Pausando…", "Cancelando…")
        self.download.setEnabled(not busy and not paused)
        self.pause.setEnabled(paused or (busy and not transitional))
        self.pause.setIcon(QIcon.fromTheme(
            "media-playback-start" if paused else "media-playback-pause"))
        self.pause.setToolTip("Reanudar" if paused else "Pausar")
        self.cancel.setEnabled((busy or paused) and job.state != "Cancelando…")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = Config()
        self.jobs, self.items = [], {}
        self.custom_idx, self.closing = None, False
        self.search_dialog = None
        self.setWindowTitle("qt-dlp")
        self.setWindowIcon(QIcon(str(ICON)) if ICON.exists() else QIcon.fromTheme("download"))
        self.setMinimumSize(720, 400)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        self.preset = QComboBox()
        self.preset.setToolTip("Perfil de descarga: se aplica a lo que añadas a partir de ahora")
        for name, args in PRESETS:
            self.preset.addItem(name, args)
        self.preset.addItem(ALBUM_NAME, ALBUM_ARGS)
        self.album_idx = self.preset.count() - 1
        self.preset.setItemData(
            self.album_idx,
            "Lista completa del álbum (pistas de estudio) en MP3 a máxima calidad, "
            "con carátula y metadatos, en una carpeta con el nombre del disco. "
            "Acepta cualquier URL con list=… o el ID OLAK5uy_… suelto.",
            Qt.ItemDataRole.ToolTipRole)
        fmt_btn = QPushButton(QIcon.fromTheme("view-list-details"), "Formatos…")
        fmt_btn.setToolTip("Elegir formatos concretos del primer enlace del campo")
        fmt_btn.clicked.connect(self.pick_formats)

        row = QHBoxLayout()
        self.url = QLineEdit()
        self.url.setPlaceholderText("Pega una o varias URLs, o escribe una búsqueda…")
        self.url.setClearButtonEnabled(True)
        self.url.returnPressed.connect(self.add_urls)
        add = QPushButton(QIcon.fromTheme("list-add"), "Añadir")
        add.clicked.connect(self.add_urls)
        row.addWidget(self.url, 1)
        row.addWidget(self.preset)
        row.addWidget(fmt_btn)
        row.addWidget(add)
        root.addLayout(row)

        opts = QHBoxLayout()
        self.dest_btn = QPushButton(QIcon.fromTheme("folder-download"), "")
        self.dest_btn.clicked.connect(self.choose_dest)
        clear_btn = QPushButton(QIcon.fromTheme("edit-clear-history"), "Limpiar terminadas")
        clear_btn.clicked.connect(self.clear_finished)
        cfg_btn = QPushButton(QIcon.fromTheme("configure"), "")
        cfg_btn.setToolTip("Configuración")
        cfg_btn.clicked.connect(self.show_settings)
        self.dest_btn.setFixedWidth(200)
        opts.addStretch()
        opts.addWidget(self.dest_btn)
        opts.addWidget(clear_btn)
        opts.addWidget(cfg_btn)
        root.addLayout(opts)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Título", "Perfil", "Estado", "Progreso", "Velocidad", "ETA", "Acciones"])
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        header = self.tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, width in ((1, 150), (2, 150), (3, 150), (4, 90), (5, 60), (6, 125)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            self.tree.setColumnWidth(col, width)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.show_menu)
        self.tree.itemDoubleClicked.connect(lambda it, _c: self.open_folder(it.data(0, ROLE)))
        root.addWidget(self.tree, 1)

        bottom = QHBoxLayout()
        dl_all = QPushButton(QIcon.fromTheme("download"), "Descargar todo")
        dl_all.setToolTip("Descarga los pendientes y reanuda los pausados")
        dl_all.clicked.connect(self.start_all)
        pause_all = QPushButton(QIcon.fromTheme("media-playback-pause"), "Pausar todo")
        pause_all.clicked.connect(self.pause_all)
        bottom.addStretch()
        bottom.addWidget(dl_all)
        bottom.addWidget(pause_all)
        bottom.addStretch()
        root.addLayout(bottom)

        self.refresh_dest()
        geometry = self.cfg.s.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)

        clip = QApplication.clipboard().text().strip()
        if clip.startswith(("http://", "https://")) and "\n" not in clip:
            self.url.setText(clip)

        missing = [b for b in ("yt-dlp", "ffmpeg") if not shutil.which(b)]
        if missing:
            QTimer.singleShot(0, lambda: QMessageBox.warning(
                self, "Faltan dependencias",
                "No encuentro en el PATH: " + ", ".join(missing)
                + "\n\nInstálalas con: sudo pacman -S yt-dlp ffmpeg"))
        self.update_status()

    # ---------- cola ----------
    def add_urls(self):
        """URLs -> a la lista; cualquier otro texto -> búsqueda en YouTube."""
        text = self.url.text().strip()
        album_mode = self.preset.currentIndex() == self.album_idx
        urls = [u for u in (as_url(t, album_mode) for t in text.split()) if u]
        if urls:
            if self.queue_urls(urls):
                self.url.clear()
        elif text:
            self.open_search(text)
            self.url.clear()
        else:
            self.statusBar().showMessage("Escribe una URL o una búsqueda", 4000)

    def open_search(self, query):
        if self.search_dialog is None:
            self.search_dialog = SearchDialog(self, query)
        else:
            self.search_dialog.search(query)
        self.search_dialog.show()
        self.search_dialog.raise_()
        self.search_dialog.activateWindow()

    def queue_urls(self, urls):
        """Añade URLs a la lista con el perfil actual (False si se cancela la carpeta)."""
        album_mode = self.preset.currentIndex() == self.album_idx
        args = self.preset.currentData()
        profile = self.preset.currentText()
        dest = self.cfg.get("dest")
        if self.cfg.get("ask_dest"):
            dest = QFileDialog.getExistingDirectory(self, "¿Dónde guardar?", dest)
            if not dest:
                return False
        for url in urls:
            album = False
            if album_mode and (canonical := album_url(url)):
                url, album = canonical, True
            job = Job(url, args, dest, self.cfg, album, profile)
            job.changed.connect(self.refresh)
            job.done.connect(self.on_done)
            item = QTreeWidgetItem([url, profile, "", "", "", "", ""])
            item.setData(0, ROLE, job)
            item.setToolTip(1, "yt-dlp " + " ".join(args))
            self.tree.addTopLevelItem(item)
            bar = QProgressBar()
            bar.setRange(0, 100)
            self.tree.setItemWidget(item, 3, bar)
            actions = RowActions(self, job)
            self.tree.setItemWidget(item, 6, actions)
            self.jobs.append(job)
            self.items[job] = (item, bar, actions)
            self.refresh(job)
        self.update_status()
        return True

    def pump(self):
        if self.closing:
            return
        active = sum(j.running() for j in self.jobs)
        for job in self.jobs:
            if active >= self.cfg.get("max_parallel"):
                break
            if job.state == "En cola":
                job.start()
                active += 1

    def refresh(self, job):
        if job not in self.items:
            return
        item, bar, actions = self.items[job]
        actions.sync(job)
        item.setText(0, job.title)
        item.setText(2, job.state)
        item.setText(4, job.speed)
        item.setText(5, job.eta)
        item.setToolTip(2, job.errors[-1] if job.failed and job.errors else job.state)
        bar.setValue(int(job.percent))
        self.update_status()

    def on_done(self, job):
        if job.state == "Completado":
            body = f"{job.item_total} pistas · {job.title}" if job.item_total else job.title
            self.notify("Descarga completada", body)
        elif job.failed:
            head = ("Descarga terminada con errores" if job.state.startswith("Terminada")
                    else "Error en la descarga")
            detail = job.errors[-1][:150] if job.errors else job.title
            self.notify(head, f"{job.title}\n{detail}")
        self.pump()

    def notify(self, title, body):
        if shutil.which("notify-send"):
            QProcess.startDetached("notify-send", ["-a", "qt-dlp", "-i", "download", title, body])

    def update_status(self):
        active = sum(j.running() for j in self.jobs)
        queued = sum(j.state == "En cola" for j in self.jobs)
        pending = sum(j.state == "Pendiente" for j in self.jobs)
        paused = sum(j.state == "Pausado" for j in self.jobs)
        self.statusBar().showMessage(
            f"{active} activas · {queued} en cola · {paused} pausadas · {pending} pendientes")

    def start_jobs(self, jobs):
        for job in jobs:
            if job.running() or job.state == "En cola":
                continue
            if job.state == "Pausado":
                job.resume()
                continue
            job.reset()
            job.state = "En cola"
            self.refresh(job)
        self.pump()

    def start_all(self):
        """Pendientes y pausadas (las reanuda), más canceladas o con error."""
        self.start_jobs([j for j in self.jobs
                         if j.state in ("Pendiente", "Pausado", "Cancelado")
                         or j.failed])

    def toggle_pause(self, job):
        if job.state == "Pausado":
            self.resume_jobs([job])
        else:
            job.pause()

    def remove(self, job):
        job.cancel()
        item = self.items.pop(job)[0]
        self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(item))
        self.jobs.remove(job)
        self.update_status()

    def clear_finished(self):
        for job in list(self.jobs):
            if job.state in ("Completado", "Cancelado") or job.failed:
                self.remove(job)

    def open_folder(self, job):
        found = Path(job.filepath) if job.filepath else None
        folder = found.parent if found and found.exists() else Path(job.dest)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def show_menu(self, pos):
        item = self.tree.itemAt(pos)
        if not item:
            return
        job = item.data(0, ROLE)
        menu = QMenu(self)
        menu.addAction(QIcon.fromTheme("folder-open"), "Abrir carpeta",
                       lambda: self.open_folder(job))
        menu.addAction(QIcon.fromTheme("edit-copy"), "Copiar URL",
                       lambda: QApplication.clipboard().setText(job.url))
        menu.addAction(QIcon.fromTheme("view-list-text"), "Ver registro",
                       lambda: LogDialog(job, self).exec())
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def pause_all(self):
        for job in self.jobs:
            job.pause()

    def resume_jobs(self, jobs):
        for job in jobs:
            job.resume()
        self.pump()

    # ---------- opciones ----------
    def refresh_dest(self):
        path = self.cfg.get("dest")
        text = self.dest_btn.fontMetrics().elidedText(
            Path(path).name or path, Qt.TextElideMode.ElideMiddle, 150)
        self.dest_btn.setText(text)
        self.dest_btn.setToolTip("Carpeta de descarga: " + path)

    def choose_dest(self):
        path = QFileDialog.getExistingDirectory(self, "Carpeta de descarga", self.cfg.get("dest"))
        if path:
            self.cfg.set("dest", path)
            self.refresh_dest()

    def pick_formats(self):
        urls = self.url.text().split()
        dialog = FormatsDialog(urls[0] if urls else "", self.cfg, self)
        if not (dialog.exec() and dialog.format_spec):
            return
        label, args = f"Personalizado ({dialog.format_spec})", ["-f", dialog.format_spec]
        if self.custom_idx is None:
            self.preset.addItem(label, args)
            self.custom_idx = self.preset.count() - 1
        else:
            self.preset.setItemText(self.custom_idx, label)
            self.preset.setItemData(self.custom_idx, args)
        self.preset.setCurrentIndex(self.custom_idx)

    def show_settings(self):
        SettingsDialog(self.cfg, self).exec()
        self.pump()

    def closeEvent(self, event):
        self.closing = True
        if self.search_dialog is not None:
            self.search_dialog.shutdown()
        self.cfg.s.setValue("geometry", self.saveGeometry())
        for job in self.jobs:
            job.cancelled = True
            if job.running():
                job.proc.kill()
                job.proc.waitForFinished(500)
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setApplicationName("qt-dlp")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
