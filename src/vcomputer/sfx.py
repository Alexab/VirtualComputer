"""Уровень 2: ноты, мелодии и готовые звуковые эффекты поверх регистров звука.

Этот код — учебный материал: всё сделано записью чисел в регистры каналов.
"""

import threading

from . import api
from .memmap import SND_CH
from .sound import NOISE, SQUARE

_NOTES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11, "H": 11}
_players = {}


def freq(note):
    """Частота ноты: "A4" -> 440, "C#5", "Eb3". Русские до-ре-ми тоже: "Ля4"."""
    note = str(note).strip()
    ru = {"До": "C", "Ре": "D", "Ми": "E", "Фа": "F", "Соль": "G", "Ля": "A", "Си": "B"}
    for k, v in ru.items():
        if note.capitalize().startswith(k):
            note = v + note[len(k):]
            break
    name = note[0].upper()
    if name not in _NOTES:
        raise ValueError(f"Непонятная нота {note!r}: нужно, например, C4, A#3, Eb5")
    rest = note[1:]
    semi = _NOTES[name]
    while rest and rest[0] in "#b":
        semi += 1 if rest[0] == "#" else -1
        rest = rest[1:]
    try:
        octave = int(rest)
    except ValueError:
        raise ValueError(f"В ноте {note!r} нет октавы: нужно, например, C4") from None
    midi = 12 * (octave + 1) + semi
    return round(440 * 2 ** ((midi - 69) / 12))


def note(ch, name, ms=250, wave=SQUARE, volume=200):
    """Сыграть ноту на канале ch: sfx.note(0, "C4", 250)."""
    api.tone(ch, freq(name), ms, volume, wave)


def _stop_player(ch):
    old = _players.pop(ch, None)
    if old is not None:
        old.set()


def play_sequence(ch, events, wave=SQUARE, volume=200, slide=0):
    """Проиграть в фоне список (частота, мс); частота 0 — пауза."""
    _stop_player(ch)
    stop = threading.Event()
    _players[ch] = stop

    def run():
        for f, ms in events:
            if stop.is_set():
                return
            if f:
                api.tone(ch, f, max(1, int(ms * 0.9)), volume, wave)
                if slide:
                    m = api._machine
                    if m is not None:
                        m.data[SND_CH + 16 * ch + 10:SND_CH + 16 * ch + 12] = \
                            (slide & 0xFFFF).to_bytes(2, "little")
            if stop.wait(ms / 1000):
                return

    api._m()                                   # компьютер включён до запуска потока
    threading.Thread(target=run, daemon=True, name=f"vcomputer-melody-{ch}").start()


def melody(ch, text, tempo=120, wave=SQUARE, volume=200):
    """Мелодия в фоне: "C4:4 E4:4 G4:2 -:4 C5:1" — нота:длительность (4 — четверть),
    «-» — пауза. Программа не ждёт окончания."""
    beat = 60000 / tempo                       # длительность четверти, мс
    events = []
    for token in text.split():
        name, _, length = token.partition(":")
        dur = beat * 4 / (float(length) if length else 4)
        events.append((0 if name in ("-", "_", "R", "r") else freq(name), dur))
    play_sequence(ch, events, wave, volume)


def stop_melody(ch):
    _stop_player(ch)
    api.stop(ch)


# --- готовые эффекты ----------------------------------------------------------------

def coin(ch=3):
    play_sequence(ch, [(988, 70), (1319, 180)], SQUARE, 160)


def jump(ch=3):
    api.tone(ch, 300, 180, 170, SQUARE, slide=40)


def hit(ch=3):
    api.tone(ch, 2000, 90, 200, NOISE)


def explosion(ch=3):
    api.tone(ch, 900, 450, 230, NOISE, slide=-25, release=30)


def laser(ch=3):
    api.tone(ch, 1500, 200, 160, SQUARE, slide=-80)

