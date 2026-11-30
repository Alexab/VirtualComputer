from vcomputer import memmap
from vcomputer.keyboard import (
    EV_PRESSED, EV_REPEAT, KEY_A, KEY_BACKSPACE, KEY_ENTER, KEY_W, SDL_SCANCODES,
    Keyboard,
)
from vcomputer.memory import Memory
from vcomputer.mouse import BTN_LEFT, DOWN, MOVE, UP, WHEEL, Mouse
from vcomputer.view import View, auto_scale


# --- клавиатура -------------------------------------------------------------------

def test_key_state_and_events():
    m = Memory()
    kb = Keyboard(m.data)
    kb.inject(KEY_A, True)
    assert m.data[memmap.KEY_STATE + KEY_A] == 1
    kb.inject(KEY_A, True)                      # автоповтор
    kb.inject(KEY_A, False)
    assert m.data[memmap.KEY_STATE + KEY_A] == 0
    assert kb.read_key() == (KEY_A, True)
    raw = m.data[memmap.KEY_EVENTS + 2:memmap.KEY_EVENTS + 4]
    assert raw[1] & EV_REPEAT and raw[1] & EV_PRESSED
    assert kb.read_key() == (KEY_A, True)
    assert kb.read_key() == (KEY_A, False)
    assert kb.read_key() is None


def test_key_queue_overflow():
    m = Memory()
    kb = Keyboard(m.data)
    for _ in range(70):
        kb.inject(KEY_A, True)
        kb.inject(KEY_A, False)
    assert m.data[memmap.KEY_EV_OVERFLOW] == 140 - 63
    n = 0
    while kb.read_key() is not None:
        n += 1
    assert n == 63


def test_chars_russian_and_control():
    m = Memory()
    kb = Keyboard(m.data)
    kb.push_text("Ёж")
    kb.inject(KEY_ENTER, True)
    kb.inject(KEY_BACKSPACE, True)
    assert [kb.read_char() for _ in range(5)] == ["Ё", "ж", "\n", "\b", None]


def test_scancodes_are_physical():
    assert SDL_SCANCODES[26] == KEY_W          # W в любой раскладке
    assert SDL_SCANCODES[4] == KEY_A


# --- мышь --------------------------------------------------------------------------

def test_mouse_events_and_merge():
    m = Memory()
    ms = Mouse(m.data)
    ms.move(10, 20, True)
    ms.move(11, 21, True)                       # склеивается с предыдущим
    ms.button(BTN_LEFT, True)
    ms.button(BTN_LEFT, False)
    ms.wheel(2)
    ev = [ms.read_event() for _ in range(5)]
    assert ev[0].kind == MOVE and (ev[0].x, ev[0].y) == (11, 21)
    assert ev[1].kind == DOWN and ev[1].buttons == BTN_LEFT
    assert ev[2].kind == UP
    assert ev[3].kind == WHEEL and ev[3].wheel == 2
    assert ev[4] is None
    assert ms.take_wheel() == 2 and ms.take_wheel() == 0
    ms.wheel(-3)
    assert ms.take_wheel() == -3


# --- окно --------------------------------------------------------------------------

def test_auto_scale():
    assert auto_scale(320, 240, 1920, 1080) == 3
    assert auto_scale(320, 240, 2560, 1440) == 4
    assert auto_scale(1920, 1080, 1366, 768) < 1


def test_view_default_and_reset():
    v = View(320, 240, (1920, 1080))
    assert v.window_size == (960, 720)
    v.resize(1500, 900)
    v.zoom_at(100, 100, 5)
    v.pan(-50, -30)
    v.step_window(-1)
    v.reset()
    assert v.window_size == (960, 720) and v.zoom == 1 and (v.ox, v.oy) == (0, 0)


def test_view_mouse_mapping():
    v = View(320, 240, (1920, 1080))           # ×3, окно 960×720
    assert v.to_virtual(0, 0) == (0, 0, True)
    assert v.to_virtual(959, 719) == (319, 239, True)
    assert v.to_virtual(4, 4) == (1, 1, True)
    v.resize(1060, 720)                         # поля по 50 пикселей слева и справа
    assert v.to_virtual(50, 0)[:2] == (0, 0)
    assert v.to_virtual(10, 0) == (0, 0, False)
    v.zoom_at(530, 360, 1)                      # ×6 вокруг центра
    x, y, inside = v.to_virtual(530, 360)
    assert inside and abs(x - 160) <= 1 and abs(y - 120) <= 1


def test_step_window_limited_by_screen():
    v = View(320, 240, (1920, 1080))
    assert v.step_window(+1) == (1280, 960)     # ×4 помещается в 1920×1080
    assert v.step_window(+1) == (1280, 960)     # ×5 = 1600×1200 — уже нет
    assert v.step_window(-1) == (960, 720)
