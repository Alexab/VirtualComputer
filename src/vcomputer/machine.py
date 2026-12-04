"""Machine — виртуальный компьютер: память, устройства, такт 60 Гц, жизненный цикл."""

import base64
import json
import math
import os
import random
import sys
import threading
import time
from pathlib import Path

from . import glyphs
from ._version import HW_VERSION
from .keyboard import Keyboard
from .memmap import (
    DISK_BUF, DISK_BUF_SIZE, DISK_CMD, DISK_FILE_SIZE, DISK_LEN, DISK_NAME,
    DISK_OFFSET, DISK_RESULT_LEN, DISK_STATUS,
    FONT8, FONT16, FRAME_COUNTER, KEY_STATE, MODE_GFX, MODE_RGB, MODE_TEXT,
    MOUSE_BUTTONS, MOUSE_INSIDE, MOUSE_X, MOUSE_Y, PALETTE, PCM_RATE, PAGES,
    RANDOM, SND_CH, SND_MASTER_VOL, SYS_QUIT, SYS_VERSION, TIME_MS, TXT_COLS,
    TXT_CUR_ON, TXT_FG, TXT_BG, TXT_FONT_H, TXT_ROWS, VID_HEIGHT, VID_MODE, VID_SHOW,
    VID_WIDTH,
)
from .memory import Memory, rd16, rd32, wr16, wr32
from .mouse import Mouse
from .disk import Disk
from .sound import SoundChip
from .palette import default_palette_bytes


class _InspectorTrace:
    """Короткая запись видимых данных памяти для локального учебного инспектора."""

    MAX_BYTES = 1024 * 1024
    MAX_FRAMES = 12

    def __init__(self, path):
        self.path = Path(path)
        self.run_id = os.environ.get("VCOMPUTER_INSPECTOR_RUN_ID")
        self.script = os.environ.get("VCOMPUTER_INSPECTOR_SCRIPT")
        self.snapshots = []

    @staticmethod
    def _encoded(raw):
        return base64.b64encode(raw).decode("ascii")

    def capture(self, machine):
        d = machine.data
        mode = d[VID_MODE]
        width, height = rd16(d, VID_WIDTH), rd16(d, VID_HEIGHT)
        page_no = d[VID_SHOW] & 1
        page_base = PAGES[page_no]
        if mode == MODE_TEXT:
            cols, rows = rd16(d, TXT_COLS), rd16(d, TXT_ROWS)
            raw = bytes(d[page_base:page_base + cols * rows * 4])
            scale = 1
        else:
            raw = bytes(d[page_base:page_base + width * height])
            scale = max(1, math.ceil((len(raw) / 300_000) ** 0.5))
            if scale > 1:
                raw = bytes(raw[y * width + x]
                            for y in range(0, height, scale)
                            for x in range(0, width, scale))
        snap = {
            "frame": rd32(d, FRAME_COUNTER), "mode": mode, "width": width, "height": height,
            "show_page": page_no, "page_base": page_base, "scale": scale,
            "columns": rd16(d, TXT_COLS), "rows": rd16(d, TXT_ROWS),
            "font_height": d[TXT_FONT_H], "pixels": self._encoded(raw),
            "palette": self._encoded(bytes(d[PALETTE:PALETTE + 768])),
            "keys": self._encoded(bytes(d[KEY_STATE:KEY_STATE + 256])),
            "mouse": {"x": rd16(d, MOUSE_X), "y": rd16(d, MOUSE_Y),
                      "buttons": d[MOUSE_BUTTONS], "inside": bool(d[MOUSE_INSIDE])},
            "sound": self._encoded(bytes(d[SND_CH:SND_CH + 64])),
        }
        self.snapshots.append(snap)
        self.snapshots = self.snapshots[-self.MAX_FRAMES:]
        self._write()

    def reset(self):
        self.snapshots.clear()
        self._write()

    def _write(self):
        try:
            while True:
                payload = json.dumps({"version": 1, "run_id": self.run_id, "script": self.script,
                                      "snapshots": self.snapshots},
                                     separators=(",", ":")).encode("utf-8")
                if len(payload) <= self.MAX_BYTES or len(self.snapshots) <= 1:
                    break
                self.snapshots.pop(0)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_name(self.path.name + ".tmp")
            temp.write_bytes(payload)
            temp.replace(self.path)
        except OSError:
            # Запись инспектора необязательна и не должна останавливать программу.
            pass


class Machine:
    def __init__(self, config):
        self.config = config
        self.check_mode = os.environ.get("VCOMPUTER_CHECK_MODE", "").lower() in ("1", "true", "yes", "on")
        self.memory = Memory()
        self.data = self.memory.data
        self.lock = threading.RLock()
        self.cond = threading.Condition(self.lock)
        self.keyboard = Keyboard(self.data)
        self.mouse = Mouse(self.data)
        self.sound = SoundChip(self.data, config.fps, config.sound)
        self.disk = Disk(self._disk_root(), config.max_file_kib, config.max_total_kib,
                         config.max_files)
        self.video = None
        self.backend = None
        self.quit = False              # окно закрыто
        self.paused = False
        self.finished = False          # программа закончилась
        self.error_text = None         # сообщение об ошибке поверх экрана
        self.title_dirty = False
        self.console = None
        self.frame_time_ms = 0.0
        self.fps_measured = 0.0
        trace_path = os.environ.get("VCOMPUTER_INSPECTOR_PATH")
        self.inspector = _InspectorTrace(trace_path) if trace_path else None
        self._thread = None
        self._stop = threading.Event()
        self._started = threading.Event()
        self._start_error = None
        self._t0 = None
        self._next_t = None
        self._fps_t = None
        self._fps_n = 0
        self._power_on()

    # --- включение ----------------------------------------------------------

    def _disk_root(self):
        root = Path(self.config.disk_root)
        if root.is_absolute():
            return root
        if self.config.path is not None:          # папка компьютера с vcomputer.toml
            return self.config.root / root
        main = getattr(sys.modules.get("__main__"), "__file__", None)
        base = Path(main).resolve().parent if main else Path.cwd()
        return base / root

    def _power_on(self):
        d = self.data
        cfg = self.config
        d[PALETTE:PALETTE + 768] = default_palette_bytes()
        d[FONT8:FONT8 + 2048] = glyphs.font_rom(8)
        d[FONT16:FONT16 + 4096] = glyphs.font_rom(16)
        d[SYS_VERSION] = HW_VERSION
        d[SND_MASTER_VOL] = cfg.volume
        wr16(d, PCM_RATE, 11025)
        d[TXT_FG], d[TXT_BG] = 7, 0
        d[TXT_CUR_ON] = 3

    def start(self):
        """Открыть окно и запустить видеокарту (в своём потоке или синхронно)."""
        if self.config.threaded:
            self._thread = threading.Thread(target=self._thread_main, name="vcomputer-video",
                                            daemon=True)
            self._thread.start()
            self._started.wait()
            if self._start_error:
                raise self._start_error
        else:
            self._open()

    def _open(self):
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        from .backend_pygame import PygameBackend
        from .video import VideoCard

        cfg = self.config
        self.video = VideoCard(self.data, cfg.font, cfg.warn_slow)
        self.backend = PygameBackend(self)
        self.video.on_mode_change = self.backend.on_mode_change
        self.video.apply_mode(cfg.mode, cfg.width, cfg.height)
        self.backend.open()
        self.sound.open()
        self._t0 = time.perf_counter()
        self._next_t = self._t0
        self._fps_t = self._t0

    def _thread_main(self):
        try:
            self._open()
        except BaseException as e:      # noqa: BLE001 — передаём в основной поток
            self._start_error = e
            self._started.set()
            return
        self._started.set()
        try:
            while not self._stop.is_set() and not self.quit:
                self.tick()
                self._pace()
        finally:
            self.sound.close()
            self.backend.close()

    # --- такт ---------------------------------------------------------------

    def _pace(self):
        if self.check_mode:
            return
        period = 1.0 / self.config.fps
        self._next_t += period
        now = time.perf_counter()
        delay = self._next_t - now
        if delay > 0:
            time.sleep(delay)
        elif delay < -0.25:            # сильно отстали — не догоняем
            self._next_t = now

    def tick(self):
        """Один кадр: события окна, режим, смена страниц, вывод, счётчики."""
        t_start = time.perf_counter()
        d = self.data
        self.backend.poll()
        with self.lock:
            self.video.update_mode()
            if not self.paused:
                self.video.handle_flip()
        frame_no = rd32(d, FRAME_COUNTER)
        frame = self.video.render(frame_no)
        self.backend.present(frame)
        if not self.paused:
            self.sound.tick()
            self.disk_controller()
        self.frame_time_ms = (time.perf_counter() - t_start) * 1000
        with self.cond:
            if not self.paused:
                wr32(d, FRAME_COUNTER, frame_no + 1)
                elapsed_ms = ((frame_no + 1) * 1000 // self.config.fps
                              if self.check_mode else int((time.perf_counter() - self._t0) * 1000))
                wr32(d, TIME_MS, elapsed_ms)
                wr32(d, RANDOM, random.getrandbits(32))
                max_frames = self.config.max_frames
                if max_frames and frame_no + 1 >= max_frames:
                    self._set_quit()
            self.cond.notify_all()
        self._fps_n += 1
        now = time.perf_counter()
        if now - self._fps_t >= 0.5:
            self.fps_measured = self._fps_n / (now - self._fps_t)
            self._fps_t, self._fps_n = now, 0
        if self.inspector is not None and (frame_no == 0 or (frame_no + 1) % 6 == 0):
            self.inspector.capture(self)

    # --- дисковый контроллер -------------------------------------------------

    def disk_controller(self):
        """Команда в DISK_CMD: выполнить, записать DISK_STATUS, обнулить команду."""
        d = self.data
        cmd = d[DISK_CMD]
        if not cmd:
            return
        from .disk import BAD_NAME, IO_ERROR, OK, TOO_BIG, DiskError
        disk = self.disk
        raw = bytes(d[DISK_NAME:DISK_NAME + 256]).split(bytes(1), 1)[0]
        status, result_len = OK, 0
        try:
            try:
                name = raw.decode("utf-8")
            except UnicodeDecodeError:
                raise DiskError("имя не в UTF-8", BAD_NAME) from None
            offset = rd32(d, DISK_OFFSET)
            length = rd16(d, DISK_LEN)
            if length > DISK_BUF_SIZE:
                raise DiskError("DISK_LEN больше 4096", TOO_BIG)
            if cmd == 1:                                    # READ
                data = disk.load_bytes(name, offset, length)
                d[DISK_BUF:DISK_BUF + len(data)] = data
                result_len = len(data)
            elif cmd == 2:                                  # WRITE
                result_len = disk.save_bytes(name, d[DISK_BUF:DISK_BUF + length], offset=offset)
            elif cmd == 3:                                  # APPEND
                result_len = disk.save_bytes(name, d[DISK_BUF:DISK_BUF + length], append=True)
            elif cmd == 4:                                  # DELETE
                disk.delete(name)
            elif cmd == 5:                                  # SIZE
                wr32(d, DISK_FILE_SIZE, disk.size(name))
            elif cmd == 6:                                  # LIST
                listing = "\n".join(disk.files()).encode("utf-8")[:DISK_BUF_SIZE]
                d[DISK_BUF:DISK_BUF + len(listing)] = listing
                result_len = len(listing)
            else:
                raise DiskError(f"неизвестная команда {cmd}", IO_ERROR)
        except DiskError as e:
            status = e.status
        d[DISK_STATUS] = status
        wr16(d, DISK_RESULT_LEN, result_len)
        d[DISK_CMD] = 0

    # --- ожидание кадров (вызывается из программы) ---------------------------

    def wait_frames(self, n=1):
        """Ждать n кадров. Возвращает False, если окно закрыли."""
        if self._thread is None:
            for _ in range(n):
                if self.quit:
                    return False
                self.tick()
                self._pace()
            return not self.quit
        with self.cond:
            target = rd32(self.data, FRAME_COUNTER) + n
            while not self.quit and rd32(self.data, FRAME_COUNTER) < target:
                if not self._thread.is_alive():
                    return False
                self.cond.wait(0.2)
        return not self.quit

    def wait_closed(self):
        """Ждать, пока окно не закроют."""
        while not self.quit:
            if not self.wait_frames(15):
                break

    # --- закрытие -------------------------------------------------------------

    def _set_quit(self):
        self.quit = True
        self.data[SYS_QUIT] = 1

    def on_close(self):
        """Пользователь закрыл окно."""
        with self.cond:
            self._set_quit()
            self.cond.notify_all()

    def set_finished(self, error_text=None):
        self.finished = True
        if error_text:
            self.error_text = error_text
        self.title_dirty = True        # заголовок обновит поток видеокарты

    def shutdown(self):
        self._stop.set()
        if self._thread is not None:
            if self._thread is not threading.current_thread():
                self._thread.join(timeout=5)
        elif self.backend is not None:
            self.sound.close()
            self.backend.close()


def env_flag(name):
    return os.environ.get(name, "").lower() in ("1", "true", "yes", "on")
