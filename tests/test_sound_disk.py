import os
import struct
import wave

import pytest

from vcomputer import memmap, sfx
from vcomputer.disk import BAD_NAME, NO_FILE, Disk, DiskError
from vcomputer.memory import Memory, rd16
from vcomputer.sound import RATE, SoundChip


# --- звук ----------------------------------------------------------------------

def make_chip():
    m = Memory()
    chip = SoundChip(m.data, fps=60)
    chip.channel = object()          # «есть устройство»: synth возвращает сэмплы
    m.data[memmap.SND_MASTER_VOL] = 255
    return m.data, chip


def set_tone(d, ch, freq, ms=0, wave=0, vol=255, attack=0, release=0, slide=0):
    b = memmap.SND_CH + 16 * ch
    d[b:b + 2] = freq.to_bytes(2, "little")
    d[b + 2], d[b + 3], d[b + 4] = vol, wave, 128
    d[b + 6:b + 8] = ms.to_bytes(2, "little")
    d[b + 8], d[b + 9] = attack, release
    d[b + 10:b + 12] = (slide & 0xFFFF).to_bytes(2, "little")
    d[b + 5] = 3


def zero_crossings(samples):
    return sum(1 for a, b in zip(samples, samples[1:]) if (a < 0) != (b < 0))


@pytest.mark.parametrize("wave", [0, 1, 2, 3])
def test_frequency_accuracy(wave):
    d, chip = make_chip()
    set_tone(d, 0, 441, wave=wave)
    samples = []
    for _ in range(60):                       # 1 секунда
        samples += list(chip.synth(RATE // 60))
    # 441 период = 882 перехода через ноль (±1 %)
    assert abs(zero_crossings(samples) - 882) <= 9


def test_duration_switches_off():
    d, chip = make_chip()
    set_tone(d, 1, 440, ms=100)
    for _ in range(10):
        chip.synth(RATE // 60)
    b = memmap.SND_CH + 16
    assert d[b + 5] & 1 == 0 and rd16(d, b + 6) == 0
    out = chip.synth(RATE // 60)
    assert max(abs(s) for s in out) == 0


def test_silent_without_device_counts_duration():
    m = Memory()
    chip = SoundChip(m.data, fps=60, enabled=False)
    chip.open()
    assert m.data[memmap.SND_STATUS] == 0
    set_tone(m.data, 0, 440, ms=50)
    for _ in range(5):
        chip.tick()
    assert m.data[memmap.SND_CH + 5] & 1 == 0


def test_mix_clipping_four_channels_and_pcm():
    d, chip = make_chip()
    for ch in range(4):
        set_tone(d, ch, 220 * (ch + 1))
    d[memmap.PCM_BUF:memmap.PCM_BUF + 1000] = bytes([255]) * 1000
    d[memmap.PCM_START:memmap.PCM_START + 2] = (0).to_bytes(2, "little")
    d[memmap.PCM_LEN:memmap.PCM_LEN + 2] = (1000).to_bytes(2, "little")
    d[memmap.PCM_RATE:memmap.PCM_RATE + 2] = (11025).to_bytes(2, "little")
    d[memmap.PCM_VOLUME] = 255
    d[memmap.PCM_CTRL] = 1
    out = chip.synth(RATE // 60)
    assert max(out) <= 32767 and min(out) >= -32767
    assert rd16(d, memmap.PCM_POS) > 0


def test_pcm_loop_and_end():
    d, chip = make_chip()
    d[memmap.PCM_LEN:memmap.PCM_LEN + 2] = (100).to_bytes(2, "little")
    d[memmap.PCM_RATE:memmap.PCM_RATE + 2] = (22050).to_bytes(2, "little")
    d[memmap.PCM_CTRL] = 1 | 2
    chip.synth(367)
    assert d[memmap.PCM_CTRL] & 1                  # зациклено — играет
    d[memmap.PCM_CTRL] = 1
    chip.synth(367)
    assert d[memmap.PCM_CTRL] & 1 == 0             # без цикла — остановилось


def test_notes():
    assert sfx.freq("A4") == 440
    assert sfx.freq("C4") == 262
    assert sfx.freq("A#4") == 466 and sfx.freq("Bb4") == 466
    assert sfx.freq("Ля4") == 440
    with pytest.raises(ValueError):
        sfx.freq("X4")


def test_tone_api(vc):
    vc.tone(2, 880, 200, wave=vc.TRIANGLE)
    b = vc.SND_CH + 32
    assert rd16(vc.mem, b) == 880 and vc.mem[b + 3] == vc.TRIANGLE
    vc.stop(2)
    assert vc.mem[b + 5] & 1 == 0
    with pytest.raises(ValueError):
        vc.tone(4, 440)


# --- диск ----------------------------------------------------------------------

def test_disk_sandbox(tmp_path):
    disk = Disk(tmp_path / "disk")
    disk.save_text("рекорды.txt", "Петя 100")
    assert disk.load_text("рекорды.txt") == "Петя 100"
    disk.save_bytes("уровни/1.map", b"\x01\x02")
    assert disk.files() == ["рекорды.txt", "уровни/1.map"]
    for bad in ("../x", "/etc/passwd", "C:x", "a\\b", "..", "CON", "nul.txt", "", "a/../../b"):
        with pytest.raises(DiskError) as e:
            disk.path(bad)
        assert e.value.status == BAD_NAME, bad
    with pytest.raises(DiskError) as e:
        disk.load_text("нет.txt")
    assert e.value.status == NO_FILE


def test_disk_symlink_outside(tmp_path):
    disk = Disk(tmp_path / "disk")
    disk.root.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("x")
    try:
        (disk.root / "link.txt").symlink_to(outside)
    except OSError:
        pytest.skip("нет прав на символические ссылки")
    with pytest.raises(DiskError):
        disk.load_text("link.txt")


@pytest.mark.skipif(os.name != "nt", reason="NTFS junction")
def test_disk_rejects_external_windows_junction(tmp_path):
    import _winapi

    disk = Disk(tmp_path / "disk")
    disk.root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    original = outside / "note.txt"
    original.write_text("original")
    link = disk.root / "link"
    _winapi.CreateJunction(str(outside), str(link))
    try:
        with pytest.raises(DiskError) as error:
            disk.load_text("link/note.txt")
        assert error.value.status == BAD_NAME
        with pytest.raises(DiskError) as error:
            disk.save_text("link/note.txt", "changed")
        assert error.value.status == BAD_NAME
        assert original.read_text() == "original"
    finally:
        link.rmdir()


def test_disk_limits(tmp_path):
    disk = Disk(tmp_path / "disk", max_file_kib=1, max_total_kib=2, max_files=2)
    with pytest.raises(DiskError):
        disk.save_bytes("big", bytes(2000))
    disk.save_bytes("a", bytes(1000))
    disk.save_bytes("b", bytes(1000))
    with pytest.raises(DiskError):
        disk.save_bytes("c", bytes(10))          # третий файл
    disk.save_bytes("a", bytes(500))             # перезапись своего — можно


def test_disk_api_and_wav(vc, tmp_path):
    vc.api._machine.disk.root = tmp_path / "disk"
    vc.disk.save_text("x.txt", "привет")
    assert vc.disk.exists("x.txt") and vc.disk.load_text("x.txt") == "привет"
    # WAV 16 бит стерео
    path = tmp_path / "disk" / "s.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"".join(struct.pack("<hh", 32767, 32767) for _ in range(100)))
    n = vc.disk.load_wav("s.wav")
    assert n == 100 and rd16(vc.mem, vc.PCM_RATE) == 8000
    assert vc.mem[vc.PCM_BUF] == 255
    vc.disk.delete("x.txt")
    assert not vc.disk.exists("x.txt")


def test_disk_controller(vc, tmp_path):
    vc.api._machine.disk.root = tmp_path / "disk"
    d = vc.mem
    name = "регистры.bin".encode("utf-8")
    d[vc.DISK_NAME:vc.DISK_NAME + len(name) + 1] = name + b"\0"
    d[vc.DISK_BUF:vc.DISK_BUF + 3] = b"abc"
    vc.poke32(vc.DISK_OFFSET, 0)
    vc.poke16(vc.DISK_LEN, 3)
    d[vc.DISK_CMD] = 2                        # WRITE
    vc.vsync()
    assert d[vc.DISK_CMD] == 0 and d[vc.DISK_STATUS] == 0
    d[vc.DISK_CMD] = 5                        # SIZE
    vc.vsync()
    assert vc.peek32(vc.DISK_FILE_SIZE) == 3
    d[vc.DISK_BUF:vc.DISK_BUF + 3] = b"\0\0\0"
    d[vc.DISK_CMD] = 1                        # READ
    vc.vsync()
    assert bytes(d[vc.DISK_BUF:vc.DISK_BUF + 3]) == b"abc"
    bad = b"../x\0"
    d[vc.DISK_NAME:vc.DISK_NAME + len(bad)] = bad
    d[vc.DISK_CMD] = 1
    vc.vsync()
    assert d[vc.DISK_STATUS] == BAD_NAME
