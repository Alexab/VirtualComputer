"""Звуковой чип: 4 тоновых канала + PCM-канал, синтез блоками раз в кадр.

Регистры канала n — с адреса SND_CH + 16*n (см. docs/architecture.md).
Без звукового устройства чип работает «молча»: длительности и позиция PCM
отсчитываются так же, программа ведёт себя одинаково.
"""

import math
import random
from array import array

from .memmap import (
    PCM_BUF, PCM_BUF_SIZE, PCM_CTRL, PCM_LEN, PCM_POS, PCM_RATE, PCM_START,
    PCM_VOLUME, SND_CH, SND_MASTER_VOL, SND_STATUS,
)
from .memory import rd16, wr16

RATE = 22050
CHANNELS = 4

# смещения регистров канала
FREQ, VOLUME, WAVE, DUTY, CTRL, DURATION, ATTACK, RELEASE, SLIDE = 0, 2, 3, 4, 5, 6, 8, 9, 10
CTRL_ON, CTRL_RESTART = 1, 2
SQUARE, TRIANGLE, SAW, SINE, NOISE = range(5)
PCM_PLAY, PCM_LOOP = 1, 2

_SINE = [math.sin(2 * math.pi * i / 256) for i in range(256)]
_TRI = [(4 * i / 256 - 1) if i < 128 else (3 - 4 * i / 256) for i in range(256)]
_SAW = [2 * i / 256 - 1 for i in range(256)]


def _signed16(v):
    return v - 0x10000 if v >= 0x8000 else v


class _Voice:
    __slots__ = ("phase", "env", "stage", "was_on", "timed", "noise")

    def __init__(self):
        self.phase = 0.0
        self.env = 0.0
        self.stage = "off"          # attack, sustain, release, off
        self.was_on = False
        self.timed = False          # длительность была задана
        self.noise = 0.0


class SoundChip:
    def __init__(self, data, fps=60, enabled=True):
        self.data = data
        self.fps = fps
        self.enabled = enabled
        self.voices = [_Voice() for _ in range(CHANNELS)]
        self.pcm_frac = 0.0
        self.channel = None
        self.pygame = None
        data[SND_STATUS] = 0

    # --- устройство ---------------------------------------------------------

    def open(self):
        if not self.enabled:
            return
        try:
            import pygame
            pygame.mixer.init(RATE, -16, 1, 512)
            self.pygame = pygame
            self.channel = pygame.mixer.Channel(0)
            self.data[SND_STATUS] = 1
        except Exception:           # noqa: BLE001 — нет звука: работаем молча
            self.channel = None
            self.data[SND_STATUS] = 0

    def close(self):
        if self.pygame is not None and self.pygame.mixer.get_init():
            self.pygame.mixer.quit()
        self.channel = None

    # --- такт ---------------------------------------------------------------

    def tick(self):
        """Обработать регистры за один кадр и (если есть звук) отдать блок сэмплов."""
        n = RATE // self.fps
        out = self.synth(n)
        if self.channel is not None and out is not None:
            snd = self.pygame.mixer.Sound(buffer=out.tobytes())
            if not self.channel.get_busy():
                self.channel.play(snd)
            elif self.channel.get_queue() is None:
                self.channel.queue(snd)

    def synth(self, n):
        d = self.data
        frame_ms = 1000 / self.fps
        audible = self.channel is not None
        mix = [0.0] * n if audible else None
        master = d[SND_MASTER_VOL] / 255
        for i, v in enumerate(self.voices):
            base = SND_CH + 16 * i
            ctrl = d[base + CTRL]
            on = bool(ctrl & CTRL_ON)
            if ctrl & CTRL_RESTART:
                d[base + CTRL] = ctrl & ~CTRL_RESTART & 0xFF
                v.phase, v.env, v.stage = 0.0, 0.0, "attack"
                v.timed = rd16(d, base + DURATION) > 0
            elif on and not v.was_on:
                v.stage = "attack"
                v.timed = rd16(d, base + DURATION) > 0
            elif not on and v.was_on and v.stage != "off":
                v.stage = "release"
            v.was_on = on
            if v.stage == "off":
                continue
            # длительность
            dur = rd16(d, base + DURATION)
            if v.timed and on:
                left = max(0, dur - round(frame_ms))
                wr16(d, base + DURATION, left)
                if left == 0:
                    v.stage = "release"
            freq = rd16(d, base + FREQ)
            if audible and freq > 0:
                self._voice(v, d, base, freq, n, mix)
            else:
                self._advance_env(v, d, base, n)
            # скольжение частоты
            slide = _signed16(rd16(d, base + SLIDE))
            if slide:
                wr16(d, base + FREQ, max(0, min(20000, freq + slide)))
            if v.stage == "off":
                d[base + CTRL] &= ~CTRL_ON & 0xFF
                v.was_on = False
        self._pcm(n, mix)
        if not audible:
            return None
        out = array("h", (max(-32767, min(32767, int(s * master * 9000))) for s in mix))
        return out

    def _env_steps(self, d, base):
        att = max(1, d[base + ATTACK] * 10 * RATE // 1000)
        rel = max(1, d[base + RELEASE] * 10 * RATE // 1000)
        return 1.0 / att, 1.0 / rel

    def _advance_env(self, v, d, base, n):
        up, down = self._env_steps(d, base)
        if v.stage == "attack":
            v.env = min(1.0, v.env + up * n)
            if v.env >= 1.0:
                v.stage = "sustain"
        elif v.stage == "release":
            v.env = max(0.0, v.env - down * n)
            if v.env <= 0.0:
                v.stage = "off"

    def _voice(self, v, d, base, freq, n, mix):
        vol = d[base + VOLUME] / 255
        wave = d[base + WAVE]
        duty = max(1, d[base + DUTY]) / 256
        step = freq / RATE
        up, down = self._env_steps(d, base)
        phase, env, stage, noise = v.phase, v.env, v.stage, v.noise
        for k in range(n):
            if stage == "attack":
                env += up
                if env >= 1.0:
                    env, stage = 1.0, "sustain"
            elif stage == "release":
                env -= down
                if env <= 0.0:
                    env, stage = 0.0, "off"
                    break
            if wave == SQUARE:
                s = 1.0 if phase < duty else -1.0
            elif wave == TRIANGLE:
                s = _TRI[int(phase * 256) & 255]
            elif wave == SAW:
                s = _SAW[int(phase * 256) & 255]
            elif wave == SINE:
                s = _SINE[int(phase * 256) & 255]
            else:
                s = noise
            phase += step
            if phase >= 1.0:
                phase -= int(phase)
                if wave == NOISE:
                    noise = random.uniform(-1.0, 1.0)
            mix[k] += s * vol * env
        v.phase, v.env, v.stage, v.noise = phase, env, stage, noise

    def _pcm(self, n, mix):
        d = self.data
        ctrl = d[PCM_CTRL]
        if not ctrl & PCM_PLAY:
            return
        rate = rd16(d, PCM_RATE) or 11025
        start = rd16(d, PCM_START)
        length = rd16(d, PCM_LEN)
        pos = rd16(d, PCM_POS)
        if length == 0 or start >= PCM_BUF_SIZE:
            d[PCM_CTRL] = ctrl & ~PCM_PLAY & 0xFF
            return
        length = min(length, PCM_BUF_SIZE - start)
        vol = d[PCM_VOLUME] / 255
        step = rate / RATE
        frac = self.pcm_frac
        base = PCM_BUF + start
        for k in range(n):
            if pos >= length:
                if ctrl & PCM_LOOP:
                    pos = 0
                else:
                    d[PCM_CTRL] = ctrl & ~PCM_PLAY & 0xFF
                    pos = 0
                    break
            if mix is not None:
                mix[k] += (d[base + pos] - 128) / 128 * vol * 1.5
            frac += step
            adv = int(frac)
            pos += adv
            frac -= adv
        self.pcm_frac = frac
        wr16(d, PCM_POS, min(pos, 0xFFFF))
