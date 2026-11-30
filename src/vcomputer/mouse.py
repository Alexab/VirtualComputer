"""Мышь: регистры координат, кнопок и колёсика + очередь событий."""

from collections import namedtuple

from .keyboard import ring_pop, ring_push
from .memmap import (
    KEY_MODS, MOUSE_BUTTONS, MOUSE_CURSOR, MOUSE_EV_HEAD, MOUSE_EV_OVERFLOW,
    MOUSE_EV_SIZE, MOUSE_EV_TAIL, MOUSE_EVENT_SIZE, MOUSE_EVENTS, MOUSE_INSIDE,
    MOUSE_QUEUE, MOUSE_WHEEL, MOUSE_X, MOUSE_Y,
)
from .memory import rd16, wr16

BTN_LEFT, BTN_RIGHT, BTN_MIDDLE = 1, 2, 4
MOVE, DOWN, UP, WHEEL = 1, 2, 3, 4

MouseEvent = namedtuple("MouseEvent", "kind buttons x y wheel")


def _signed(b):
    return b - 256 if b >= 128 else b


class Mouse:
    def __init__(self, data):
        self.data = data
        data[MOUSE_EV_SIZE] = MOUSE_QUEUE
        data[MOUSE_CURSOR] = 1

    def _push(self, kind, buttons, x, y, wheel=0):
        d = self.data
        entry = bytes((kind, buttons & 0xFF)) + x.to_bytes(2, "little") + \
            y.to_bytes(2, "little") + bytes((wheel & 0xFF, d[KEY_MODS]))
        if kind == MOVE:
            # Склейка: если последнее непрочитанное событие — тоже перемещение,
            # обновляем его, а не добавляем новое.
            head, tail = d[MOUSE_EV_HEAD], d[MOUSE_EV_TAIL]
            if head != tail:
                last = (tail - 1) % MOUSE_QUEUE
                addr = MOUSE_EVENTS + last * MOUSE_EVENT_SIZE
                if d[addr] == MOVE:
                    d[addr:addr + MOUSE_EVENT_SIZE] = entry
                    return
        ring_push(d, MOUSE_EVENTS, MOUSE_EV_HEAD, MOUSE_EV_TAIL, MOUSE_EV_OVERFLOW,
                  MOUSE_QUEUE, entry)

    def move(self, x, y, inside):
        d = self.data
        d[MOUSE_INSIDE] = 1 if inside else 0
        if (x, y) == (rd16(d, MOUSE_X), rd16(d, MOUSE_Y)):
            return
        wr16(d, MOUSE_X, x)
        wr16(d, MOUSE_Y, y)
        self._push(MOVE, d[MOUSE_BUTTONS], x, y)

    def button(self, btn, pressed):
        d = self.data
        if pressed:
            d[MOUSE_BUTTONS] |= btn
        else:
            d[MOUSE_BUTTONS] &= ~btn & 0xFF
        self._push(DOWN if pressed else UP, btn, rd16(d, MOUSE_X), rd16(d, MOUSE_Y))

    def wheel(self, steps):
        d = self.data
        total = max(-128, min(127, _signed(d[MOUSE_WHEEL]) + steps))
        d[MOUSE_WHEEL] = total & 0xFF
        self._push(WHEEL, d[MOUSE_BUTTONS], rd16(d, MOUSE_X), rd16(d, MOUSE_Y),
                   max(-128, min(127, steps)))

    def release_all(self):
        d = self.data
        for btn in (BTN_LEFT, BTN_RIGHT, BTN_MIDDLE):
            if d[MOUSE_BUTTONS] & btn:
                self.button(btn, False)

    # --- чтение (используется API) ----------------------------------------

    def read_event(self):
        e = ring_pop(self.data, MOUSE_EVENTS, MOUSE_EV_HEAD, MOUSE_EV_TAIL,
                     MOUSE_QUEUE, MOUSE_EVENT_SIZE)
        if e is None:
            return None
        return MouseEvent(e[0], e[1], e[2] | e[3] << 8, e[4] | e[5] << 8, _signed(e[6]))

    def take_wheel(self):
        d = self.data
        v = _signed(d[MOUSE_WHEEL])
        d[MOUSE_WHEEL] = 0
        return v
