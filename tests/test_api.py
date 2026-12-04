import subprocess
import sys

import pytest

from vcomputer import memmap
from vcomputer.memory import rd16


def run_py(code, **env):
    import os
    e = dict(os.environ, **env)
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          encoding="utf-8", env=e, timeout=60)


def test_import_has_no_side_effects():
    r = run_py("import sys, vcomputer as vc\n"
               "print('pygame' in sys.modules, vc.api._machine is None, 'mem' in vc.__dict__)")
    assert r.returncode == 0, r.stderr
    assert r.stdout.split() == ["False", "True", "False"]


def test_star_import_gives_nothing():
    r = run_py("before = set(globals())\nfrom vcomputer import *\n"
               "print(sorted(set(globals()) - before - {'before'}))")
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "[]"


def test_names_are_pep8_and_not_builtins():
    import builtins
    import vcomputer as vc
    for name in dir(vc):
        if name.startswith("_"):
            continue
        obj = getattr(vc, name)
        if callable(obj) and not isinstance(obj, type) and name not in ("MouseEvent",):
            assert name == name.lower(), name
            assert name not in dir(builtins), name
        elif isinstance(obj, int):
            assert name == name.upper(), name


def test_power_on_state(vc):
    d = vc.mem
    assert len(d) == memmap.MEM_SIZE
    assert vc.mode() == vc.MODE_TEXT and (vc.width(), vc.height()) == (320, 240)
    assert (vc.cols(), vc.rows()) == (40, 30)
    assert d[memmap.SYS_VERSION] == 2
    assert rd16(d, memmap.TXT_COLS) == 40 and rd16(d, memmap.TXT_ROWS) == 30
    assert vc.get_color(7) == (255, 241, 232)


def test_frames_and_vsync(vc):
    f = vc.frames()
    vc.vsync(3)
    assert vc.frames() == f + 3


@pytest.mark.parametrize("mode", [0, 1, 2])
@pytest.mark.parametrize("size", memmap.SIZES)
def test_all_modes(vc, mode, size):
    vc.set_mode(mode, *size)
    assert (vc.mode(), vc.width(), vc.height()) == (mode, *size)
    assert vc.mem[memmap.VID_ERROR] == 0
    vc.vsync()                      # кадр строится без ошибок


def test_font_auto_and_set_font(vc):
    vc.set_mode(vc.MODE_TEXT, 640, 480)
    assert (vc.cols(), vc.rows()) == (80, 30)
    vc.set_font(8)
    assert vc.rows() == 60
    vc.set_mode(vc.MODE_TEXT, 2048, 1024)
    assert rd16(vc.mem, memmap.TXT_COLS) == 256


def test_bad_mode(vc):
    with pytest.raises(ValueError):
        vc.set_mode(vc.MODE_GFX, 650, 480)
    with pytest.raises(ValueError):
        vc.set_mode(vc.MODE_GFX, 2048, 2048)
    # через регистры: ошибка в VID_ERROR, режим прежний
    d = vc.mem
    d[memmap.VID_WIDTH:memmap.VID_WIDTH + 2] = (2048).to_bytes(2, "little")
    d[memmap.VID_HEIGHT:memmap.VID_HEIGHT + 2] = (2048).to_bytes(2, "little")
    vc.vsync()
    assert d[memmap.VID_ERROR] == memmap.VID_ERR_PAGE
    assert (vc.width(), vc.height()) == (320, 240)


def test_page_addresses_do_not_move(vc):
    vc.set_mode(vc.MODE_GFX, 1920, 1080)
    assert vc.draw_page() == vc.VIDEO0
    vc.flip()
    assert vc.draw_page() == vc.VIDEO1 and vc.show_page() == vc.VIDEO0
    vc.flip()
    assert vc.draw_page() == vc.VIDEO0 and vc.show_page() == vc.VIDEO1


def test_text_cell_rendering(vc):
    addr = vc.VIDEO0 + (2 * vc.cols() + 5) * 4
    vc.poke16(addr, ord("█"))
    vc.poke(addr + 2, vc.RED)
    vc.vsync()
    surf = vc.api._machine.video.render()
    assert surf.get_at((5 * 8 + 3, 2 * 8 + 3))[:3] == (255, 0, 77)
    # перерисовка буквы в FONT8 меняет изображение
    code = vc.to_code("█")
    vc.fill(vc.FONT8 + 8 * code, 8, 0)
    vc.vsync()
    surf = vc.api._machine.video.render()
    assert surf.get_at((5 * 8 + 3, 2 * 8 + 3))[:3] == (0, 0, 0)


def test_unicode_outside_charset_renders(vc):
    vc.write_at(0, 0, "╳日")
    vc.vsync()
    assert vc.char_at(0, 0) == "╳" and vc.char_at(1, 0) == "日"


def test_palette_change(vc):
    vc.set_color(1, 10, 20, 30)
    assert vc.get_color(1) == (10, 20, 30)
    with pytest.raises(ValueError):
        vc.set_color(1, 300, 0, 0)


def test_window_close_ends_program(vc):
    m = vc.api._machine
    m.on_close()
    assert vc.running() is False
    with pytest.raises(SystemExit):
        vc.vsync()


def test_pygame_close_stops_video_thread_before_closing_display(vc, monkeypatch):
    import threading
    import pygame

    api = vc.api
    api._reset()
    thread_errors = []
    monkeypatch.setattr(threading, "excepthook", lambda args: thread_errors.append(args.exc_value))
    api.start(threaded=True)
    machine = api._machine
    machine.config.exit_on_end = True

    pygame.event.post(pygame.event.Event(pygame.QUIT))
    machine._thread.join(timeout=3)

    assert not machine._thread.is_alive()
    assert machine.quit
    assert thread_errors == []
    assert not pygame.display.get_init()
