import pytest

from vcomputer import memmap
from vcomputer.memory import Memory


def test_size_and_map():
    m = Memory()
    assert len(m.data) == memmap.MEM_SIZE == 5 * 1024 * 1024
    assert memmap.VIDEO1 + memmap.PAGE_SIZE == memmap.MEM_SIZE
    assert memmap.PAGE_SIZE >= 1920 * 1080
    assert memmap.USER_RAM_SIZE == 896 * 1024


def test_peek_poke():
    m = Memory()
    m.poke(10, 200)
    assert m.peek(10) == 200 and m.data[10] == 200


def test_little_endian():
    m = Memory()
    m.poke16(100, 0x1234)
    assert m.data[100:102] == b"\x34\x12"
    assert m.peek16(100) == 0x1234
    m.poke32(200, 0x11223344)
    assert m.data[200:204] == b"\x44\x33\x22\x11"
    assert m.peek32(200) == 0x11223344


def test_errors_in_russian():
    m = Memory()
    with pytest.raises(IndexError, match="вне памяти"):
        m.poke(memmap.MEM_SIZE, 1)
    with pytest.raises(IndexError):
        m.peek16(memmap.MEM_SIZE - 1)
    with pytest.raises(ValueError, match="не помещается"):
        m.poke(0, 256)
    with pytest.raises(TypeError, match="целым"):
        m.poke(1.5, 1)


def test_fill_copy_overlap():
    m = Memory()
    m.fill(0x20000, 4, 7)
    assert m.data[0x20000:0x20005] == bytes([7, 7, 7, 7, 0])
    m.data[0x20000:0x20004] = b"abcd"
    m.copy(0x20000, 0x20002, 4)
    assert m.data[0x20000:0x20006] == b"ababcd"
