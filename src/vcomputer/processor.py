"""Учебный CPU. Отладчик, обычный запуск и проверка используют один метод step."""

from collections import deque
import secrets

from .assembly import AssemblyError, DECODE, SIZE, check_operand
from .lab import TIMER_ACK, TIMER_MASK, TIMER_VECTOR
from .memmap import KEY_STATE, MEM_SIZE, PALETTE, USER_RAM, VIDEO0
from .palette import default_palette_bytes

QUANTUM = 256
TRACE_SIZE = 256


def init_cells(memory):
    for index, character in enumerate("АБ"):
        ptr = VIDEO0 + index * 4
        memory[ptr:ptr + 4] = ord(character).to_bytes(2, "little") + b"\x07\x00"


def blank_memory():
    memory = bytearray(MEM_SIZE)
    memory[PALETTE:PALETTE + 768] = default_palette_bytes()
    init_cells(memory)
    return memory


class Processor:
    def __init__(self, program, memory=None, tick=None, board=None):
        self.program = program
        self.memory = blank_memory() if memory is None else memory
        self.memory[USER_RAM:USER_RAM + len(program.image)] = program.image
        self.tick = tick
        self.board = board
        self.context = None
        # Накопленные события остаются видны и после вытеснения строк трассы.
        self.interrupt = {"enter": 0, "repeat": 0, "ack": 0, "iret": 0, "vector": None, "pc": None, "a": None}
        self._repeat = False
        self._ack = False
        self.run_id = secrets.token_hex(12)
        self.pc = USER_RAM
        self.steps = self.frame = self.used = self.a = self.seq = 0
        self.trace = deque(maxlen=TRACE_SIZE)
        self.status = "paused"
        self.error = None
        self.keys = set()

    def set_keys(self, keys):
        current = set(keys)
        for key in self.keys | current:
            self.memory[KEY_STATE + key] = int(key in current)
        self.keys = current

    def step(self):
        if self.status not in ("running", "paused"):
            return False
        pc = self.pc
        data = self.memory
        irq = interrupted_pc = None
        if (self.board and self.program.isa >= 3 and self.context is None
                and self.board.interrupt_pending()):
            vector = int.from_bytes(data[TIMER_VECTOR:TIMER_VECTOR + 3], "little")
            if vector not in self.program.lines or pc not in self.program.lines:
                self.status = "error"
                self.error = AssemblyError(
                    "Адрес обработчика TIMER_VECTOR или адрес возврата вне кода.",
                    self.program.lines.get(pc, 1)).detail
                return False
            irq = "repeat" if self._repeat else "enter"
            interrupted_pc = pc
            self.context = dict(pc=pc, a=self.a, mask=data[TIMER_MASK])
            self.interrupt[irq] += 1
            self.interrupt.update(vector=vector, pc=pc, a=self.a)
            self._ack = False
            data[TIMER_MASK] &= 0xfe
            pc = self.pc = vector
        line = self.program.lines.get(pc, 0)
        encoded = data[pc:pc + SIZE]
        op = DECODE.get(encoded[0]) if encoded else None
        value = int.from_bytes(encoded[1:], "little")
        try:
            if not line:
                last = self.trace[-1]["line"] if self.trace else 1
                raise AssemblyError("Счётчик вышел за пределы кода. Добавьте HALT или переход.", last)
            if op is None or op.version > self.program.isa:
                raise AssemblyError("Неизвестный код операции.", line)
            check_operand(op, value, self.program.end, line)
            if op.name == "IRET" and self.context is None:
                raise AssemblyError("IRET вне обработчика прерывания.", line)
        except AssemblyError as exc:
            self.status, self.error = "error", exc.detail
            return False
        before = self.a
        next_pc = pc + SIZE
        name = op.name
        address = value if op.operand == "address" else None
        read = data[address] if address is not None else None
        write = None
        if name == "LDI":
            self.a = value
        elif name == "LOAD":
            self.a = read
        elif name == "STORE":
            data[value] = write = self.a
            if self.context is not None and value == TIMER_ACK and self.board.acknowledge():
                self._ack = True
                self.interrupt["ack"] += 1
        elif name == "ADD":
            self.a = (self.a + read) & 255
        elif name == "SUB":
            self.a = (self.a - read) & 255
        elif name == "ANDI":
            self.a &= value
        elif name == "ORI":
            self.a |= value
        elif name == "XORI":
            self.a ^= value
        elif name == "JMP" or (name == "JZ" and self.a == 0):
            next_pc = value
        elif name == "IRET":
            self.interrupt["iret"] += 1
            next_pc = self.context["pc"]
            self.a = self.context["a"]
            data[TIMER_MASK] = self.context["mask"]
            self._repeat = not self._ack
            self.context = None
        elif name == "HALT":
            self.status = "halted"
        self.pc = next_pc
        self.steps += 1
        self.used += 1
        reason = name if name in ("HALT", "WAIT") else "budget" if self.used >= QUANTUM else "step"
        self.trace.append(dict(step=self.steps, frame=self.frame, line=line, pc=pc, next_pc=next_pc,
                               a=before, next_a=self.a, name=name, bytes=list(encoded), address=address,
                               read=read, write=write, reason=reason, irq=irq,
                               interrupted_pc=interrupted_pc))
        if reason != "step":
            self.used = 0
            self.frame += 1
            if self.tick:
                self.tick()
            return True
        return False

    def advance(self):
        """До ближайшего обновления устройств, включая HALT."""
        while self.status in ("paused", "running"):
            if self.step():
                break

    def snapshot(self):
        memory = self.memory

        def rgb(index):
            p = PALETTE + index * 3
            return "#" + memory[p:p+3].hex()

        cells = []
        for p in (VIDEO0, VIDEO0 + 4):
            fg, bg = memory[p+2:p+4]
            char = int.from_bytes(memory[p:p+2], "little")
            cells.append(dict(char=chr(char) if not 0xD800 <= char <= 0xDFFF else "�",
                              fg=fg, bg=bg, color=rgb(fg), background=rgb(bg), address=p))
        watch = [dict(name=name, address=addr, value=memory[addr])
                 for name, addr in self.program.labels.items() if self.program.end <= addr < MEM_SIZE][:32]
        return dict(run_id=self.run_id, seq=self.seq, status=self.status, a=self.a, pc=self.pc,
                    frame=self.frame, steps=self.steps, evicted=max(0, self.steps - TRACE_SIZE),
                    line=self.program.lines.get(self.pc, 0),
                    bytes=list(memory[self.pc:self.pc+SIZE]) if self.pc in self.program.lines else [],
                    trace=list(self.trace), cells=cells, watch=watch, keys=sorted(self.keys), error=self.error)
