"""Двухпроходный сборщик учебного процессора. Исходный текст не исполняется Python."""

from dataclasses import dataclass
import re

from . import keyboard, lab, memmap, palette
from .memmap import MEM_SIZE, USER_RAM, VIDEO0

ISA_VERSION = 3
SIZE = 4


@dataclass(frozen=True)
class Operation:
    opcode: int
    name: str
    operand: str
    description: str
    version: int = 1
    length: int = SIZE


TABLE = (
    Operation(1, "LDI", "byte", "Записать число в A"),
    Operation(2, "LOAD", "address", "Прочитать байт из памяти в A"),
    Operation(3, "STORE", "address", "Записать A в память, сохранив значение A"),
    Operation(4, "ADD", "address", "Прибавить байт памяти к A, оставить младшие 8 бит"),
    Operation(5, "SUB", "address", "Вычесть байт из A, оставить младшие 8 бит"),
    Operation(6, "JMP", "label", "Перейти к команде"),
    Operation(7, "JZ", "label", "Перейти к команде при A = 0"),
    Operation(8, "WAIT", "", "Завершить кадр, затем продолжить"),
    Operation(9, "HALT", "", "Остановиться и сохранить результат"),
    Operation(10, "ANDI", "byte", "Оставить биты A, выбранные маской", 2),
    Operation(11, "ORI", "byte", "Установить указанные биты A", 2),
    Operation(12, "XORI", "byte", "Инвертировать указанные биты A", 2),
    Operation(13, "IRET", "", "Вернуться из обработчика таймера", 3),
)
OPS = {op.name: op for op in TABLE}
DECODE = {op.opcode: op for op in TABLE}
SYMBOLS = {key: value for module in (memmap, palette, keyboard, lab)
           for key, value in vars(module).items() if key.isupper() and type(value) is int}
_NAME = r"[^\W\d]\w*"
_NUM = r"(?:0[xX][\da-fA-F]+|0[bB][01]+|[0-9]+)"
_EXPR = re.compile(rf"({_NUM}|{_NAME})(?:\s*([+-])\s*({_NUM}|{_NAME}))?")


class AssemblyError(ValueError):
    def __init__(self, message, line=1, column=1):
        self.detail = {"message": message, "line": line, "column": column}
        super().__init__(f"Строка {line}, столбец {column}. {message}")


@dataclass(frozen=True)
class Program:
    image: bytes
    end: int
    lines: dict
    labels: dict
    isa: int


def check_operand(op, n, end, line=1, column=1):
    if not op.operand and n:
        raise AssemblyError(f"{op.name} не принимает операнд.", line, column)
    if op.operand == "byte" and not 0 <= n <= 255:
        raise AssemblyError("Нужно целое число от 0 до 255.", line, column)
    if op.operand in ("address", "label") and not 0 <= n < MEM_SIZE:
        raise AssemblyError("Адрес вне памяти 0x000000–0x4FFFFF.", line, column)
    if op.operand == "label" and not (USER_RAM <= n < end and n % SIZE == 0):
        raise AssemblyError("Переход разрешён только на начало команды.", line, column)
    if op.name == "STORE" and USER_RAM <= n < end:
        raise AssemblyError("Нельзя записывать данные поверх команд.", line, column)


def _number(s, line, col):
    if len(s) > 16:
        raise AssemblyError("Слишком длинное число.", line, col)
    return int(s, 0 if s.lower().startswith(("0x", "0b")) else 10)


def assemble(source, isa=ISA_VERSION):
    if type(isa) is not int or not 1 <= isa <= ISA_VERSION:
        raise AssemblyError("Неподдерживаемая версия команд процессора.")
    if not isinstance(source, str) or len(source.encode("utf-8")) > 2 * 1024 * 1024:
        raise AssemblyError("Размер программы должен быть не больше 2 МиБ.")
    names, constants, records, lines = {}, {}, [], {}
    address = USER_RAM
    end = None

    def reserve(key, lineno):
        if key in names or key in constants or key in OPS or key in SYMBOLS:
            raise AssemblyError(f"Имя «{key}» уже занято.", lineno)

    for lineno, raw in enumerate(source.removeprefix("\ufeff").splitlines(), 1):
        text = re.split("[;#]", raw, maxsplit=1)[0].rstrip()
        if not text:
            continue
        label = re.match(rf"\s*({_NAME})\s*:", text)
        if label:
            key = label[1].upper()
            reserve(key, lineno)
            names[key] = address
            text = " " * label.end() + text[label.end():]
            if not text.strip():
                continue
        definition = re.fullmatch(rf"\s*(?:\.const\s+)?({_NAME})\s*=\s*(.+)", text, re.I)
        if definition:
            key = definition[1].upper()
            reserve(key, lineno)
            constants[key] = (definition[2], lineno, definition.start(2) + 1)
            continue
        word, *rest = text.split(maxsplit=1)
        arg = rest[0] if rest else ""
        column = len(text) - len(arg) + 1
        if word.lower() == ".byte":
            if end is None:
                end = address
            for value in arg.split(","):
                records.append((None, value.strip(), lineno, column))
                address += 1
                column += len(value) + 1
        else:
            op = OPS.get(word.upper())
            if not op or op.version > isa:
                raise AssemblyError(f"Неизвестная команда «{word}» для версии {isa}.", lineno, text.index(word)+1)
            if end is not None:
                raise AssemblyError("Поместите данные .byte после всех команд.", lineno)
            if bool(arg) != bool(op.operand):
                raise AssemblyError(f"{op.name} ожидает один операнд." if op.operand else
                                    f"{op.name} не принимает операнд.", lineno, column)
            lines[address] = lineno
            records.append((op, arg, lineno, column))
            address += SIZE
        if address > VIDEO0:
            raise AssemblyError("Для программы и данных не хватает пользовательской памяти.", lineno)
    if not lines:
        raise AssemblyError("Напишите хотя бы одну команду.")
    end = address if end is None else end
    symbols = {**SYMBOLS, **names}
    resolving = set()

    def resolve(expr, line, col, depth=0):
        byte = re.fullmatch(r"(lo|hi|bank)\(([^()]+)\)", expr, re.I)
        if byte and isa >= 3:
            address = resolve(byte[2].strip(), line, col + byte.start(2), depth)
            if not 0 <= address < 1 << 24:
                raise AssemblyError("Адрес должен помещаться в три байта.", line, col)
            return (address >> {"lo": 0, "hi": 8, "bank": 16}[byte[1].lower()]) & 255
        match = _EXPR.fullmatch(expr)
        if not match:
            raise AssemblyError("Ожидается число, имя или имя со смещением.", line, col)
        key = match[1].upper()
        if key[0].isdigit():
            value = _number(key, line, col)
        else:
            if key not in symbols:
                if key not in constants:
                    raise AssemblyError(f"Не определено имя «{key}».", line, col)
                if key in resolving:
                    raise AssemblyError(f"Цикл в определении «{key}».", constants[key][1])
                if depth >= 64:
                    raise AssemblyError("Слишком длинная цепочка констант.", line, col)
                resolving.add(key)
                symbols[key] = resolve(*constants[key], depth + 1)
                resolving.remove(key)
            value = symbols[key]
        if match[2]:
            value += (1 if match[2] == "+" else -1) * resolve(match[3], line, col + match.start(3), depth)
        return value

    for key in constants:
        resolve(key, constants[key][1], 1)
    image = bytearray()
    for op, expr, line, col in records:
        n = resolve(expr, line, col) if expr or op is None else 0
        if op is None:
            if not 0 <= n <= 255:
                raise AssemblyError("Значение .byte должно быть от 0 до 255.", line, col)
            image.append(n)
        else:
            check_operand(op, n, end, line, col)
            image.append(op.opcode)
            image.extend(n.to_bytes(SIZE - 1, "little"))
    return Program(bytes(image), end, lines, names, isa)
