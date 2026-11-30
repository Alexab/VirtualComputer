"""Память компьютера: bytearray и операции peek/poke с понятными ошибками."""

from .memmap import MEM_SIZE


class Memory:
    """Вся память компьютера.

    ``data`` — сам ``bytearray``; прямой доступ ``data[addr] = v`` разрешён и
    работает быстрее всего. Методы ниже делают то же, но с проверками и
    сообщениями об ошибках на русском.
    """

    def __init__(self, size=MEM_SIZE):
        self.data = bytearray(size)
        self.size = size

    # --- проверки -------------------------------------------------------

    def _check_addr(self, addr, length=1):
        if not isinstance(addr, int) or isinstance(addr, bool):
            raise TypeError(f"Адрес должен быть целым числом, а получено: {addr!r}")
        if addr < 0 or addr + length > self.size:
            last = self.size - length
            raise IndexError(
                f"Адрес {addr:#x} вне памяти: допустимы адреса от 0 до {last:#x}"
            )

    @staticmethod
    def _check_value(value, bits):
        if not isinstance(value, int) or isinstance(value, bool):
            raise TypeError(f"Значение должно быть целым числом, а получено: {value!r}")
        top = (1 << bits) - 1
        if value < 0 or value > top:
            raise ValueError(
                f"Значение {value} не помещается в {bits // 8} байт(а): допустимо от 0 до {top}"
            )

    # --- 8 бит ----------------------------------------------------------

    def peek(self, addr):
        self._check_addr(addr)
        return self.data[addr]

    def poke(self, addr, value):
        self._check_addr(addr)
        self._check_value(value, 8)
        self.data[addr] = value

    # --- 16 и 32 бит (little-endian) ------------------------------------

    def peek16(self, addr):
        self._check_addr(addr, 2)
        d = self.data
        return d[addr] | d[addr + 1] << 8

    def poke16(self, addr, value):
        self._check_addr(addr, 2)
        self._check_value(value, 16)
        self.data[addr:addr + 2] = value.to_bytes(2, "little")

    def peek32(self, addr):
        self._check_addr(addr, 4)
        return int.from_bytes(self.data[addr:addr + 4], "little")

    def poke32(self, addr, value):
        self._check_addr(addr, 4)
        self._check_value(value, 32)
        self.data[addr:addr + 4] = value.to_bytes(4, "little")

    # --- блоки ----------------------------------------------------------

    def fill(self, addr, count, value):
        if count < 0:
            raise ValueError(f"Количество байт не может быть отрицательным: {count}")
        if count == 0:
            return
        self._check_addr(addr, count)
        self._check_value(value, 8)
        self.data[addr:addr + count] = bytes((value,)) * count

    def copy(self, src, dst, count):
        if count < 0:
            raise ValueError(f"Количество байт не может быть отрицательным: {count}")
        if count == 0:
            return
        self._check_addr(src, count)
        self._check_addr(dst, count)
        # срез — копия, поэтому перекрывающиеся области копируются верно
        self.data[dst:dst + count] = self.data[src:src + count]


# Быстрые помощники для внутреннего кода (без проверок).

def rd16(data, addr):
    return data[addr] | data[addr + 1] << 8


def wr16(data, addr, value):
    data[addr] = value & 0xFF
    data[addr + 1] = (value >> 8) & 0xFF


def rd32(data, addr):
    return int.from_bytes(data[addr:addr + 4], "little")


def wr32(data, addr, value):
    data[addr:addr + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")
