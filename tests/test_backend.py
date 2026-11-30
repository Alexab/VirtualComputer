"""Служебные клавиши окна: работают и не попадают в очереди программы."""

import pygame

from vcomputer import memmap


def post_key(scancode, ctrl=True):
    mod = pygame.KMOD_LCTRL if ctrl else 0
    for t in (pygame.KEYDOWN, pygame.KEYUP):
        pygame.event.post(pygame.event.Event(t, key=0, scancode=scancode, mod=mod,
                                             unicode="", window=None))


def test_service_keys_not_in_program_queue(vc):
    m = vc.api._machine
    b = m.backend
    before = bytes(vc.mem[memmap.USER_RAM:memmap.USER_RAM + 1024])
    post_key(59)                      # Ctrl+F2 — монитор памяти
    post_key(58)                      # Ctrl+F1 — оверлей
    post_key(81)                      # Ctrl+↓ — листать монитор
    vc.vsync(2)
    assert b.monitor and b.overlay and b.monitor_addr == 16
    assert vc.read_key() is None                  # ни нажатий, ни отпусканий
    assert bytes(vc.mem[memmap.USER_RAM:memmap.USER_RAM + 1024]) == before


def test_ctrl_zero_resets_view(vc):
    b = vc.api._machine.backend
    default = b.view.default_window_size()
    b.view.zoom_at(10, 10, 3)
    b.view.resize(100, 100)
    post_key(39)                      # Ctrl+0
    vc.vsync()
    assert b.view.zoom == 1 and b.view.window_size == default


def test_ctrl_f9_pause_stops_frames(vc):
    m = vc.api._machine
    post_key(66)                      # Ctrl+F9 — пауза
    m.tick()
    f = vc.frames()
    m.tick()
    m.tick()
    assert vc.frames() == f and m.paused
    post_key(66)
    m.tick()
    assert not m.paused


def test_plain_key_goes_to_program(vc):
    post_key(4, ctrl=False)           # A
    vc.vsync()
    assert vc.read_key() == (vc.KEY_A, True)
    assert vc.read_key() == (vc.KEY_A, False)
