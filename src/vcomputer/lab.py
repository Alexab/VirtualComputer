"""Учебный стенд профиля 3. Все устройства работают от виртуальных тактов по 10 мс.

apply меняет входы до исполнения программы. Записи в DIR, OUT и регистры
команд принимаются на tick, в том числе после прямой записи среза памяти.
Чтение snapshot не опрашивает аппаратуру и не продвигает часы.
"""

from collections import deque
import re


TICK_MS = 10
GPIO_DIR, GPIO_OUT, GPIO_IN, GPIO_CONNECTED, GPIO_ERROR = range(0x70, 0x75)
TIMER_PERIOD = 0x80  # 2 байта, младший первым
TIMER_CTRL, TIMER_PENDING, TIMER_ACK, TIMER_MASK = range(0x82, 0x86)
TIMER_VECTOR = 0x86  # 3 байта
TIMER_STATUS = 0x89
ADC_VALUE, ADC_STATUS, PWM_DUTY, PWM_PIN, PWM_CTRL, PWM_PERIOD = range(0x90, 0x96)
UART_RX, UART_TX, UART_CTRL, UART_STATUS, UART_RX_COUNT, UART_TX_COUNT = range(0xA0, 0xA6)
SPI_SELECT, SPI_TX, SPI_CTRL, SPI_RX, SPI_STATUS = range(0xB0, 0xB5)
I2C_ADDR, I2C_FIELD, I2C_CTRL, I2C_DATA, I2C_STATUS = range(0xC0, 0xC5)

DEVICES = {
    "button": {"out": "source"},
    "switch": {"out": "source"},
    "door": {"out": "source"},
    "led": {"in": "sink"},
    "traffic": {"red": "sink", "yellow": "sink", "green": "sink"},
    "knob": {"out": "analog"},
    "uart": {"tx": "uart_tx", "rx": "uart_rx"},
    "spi": {"mosi": "spi_mosi", "miso": "spi_miso", "sck": "spi_sck", "cs": "spi_cs"},
    "i2c": {"sda": "i2c_sda", "scl": "i2c_scl"},
}
_GPIO = tuple(f"P{i}" for i in range(8))
_DIGITAL = {"source", "sink", "gpio"}
_INPUTS = {"button", "switch", "door"}
_MAX_VALUE = {**dict.fromkeys(_INPUTS, 1), "knob": 1000, "uart": 255, "i2c": 255}
_PORTS = {
    "A0": "analog", "UART_RX": "uart_tx", "UART_TX": "uart_rx",
    "SPI_MOSI": "spi_mosi", "SPI_MISO": "spi_miso", "SPI_SCK": "spi_sck",
    "SPI_CS0": "spi_cs", "SPI_CS1": "spi_cs",
    "I2C_SDA": "i2c_sda", "I2C_SCL": "i2c_scl",
}
PORT_NAMES = (*_GPIO, *_PORTS)


class LabError(ValueError):
    """Неверное описание схемы или воздействие на модуль."""


def _integer(name, number, limit):
    if type(number) is not int or not 0 <= number <= limit:
        raise LabError(f"{name} принимает целые значения от 0 до {limit}.")
    return number


def _layout(circuit):
    """Проверить описание и собрать связные группы цифровых контактов."""
    if not isinstance(circuit, dict) or type(circuit.get("version")) is not int or circuit["version"] != 1:
        raise LabError("Нужна схема версии 1.")
    modules, wires = circuit.get("modules"), circuit.get("wires")
    if not isinstance(modules, list) or not isinstance(wires, list) or len(modules) > 64 or len(wires) > 256:
        raise LabError("Нужны списки modules (до 64 устройств) и wires (до 256 проводов).")
    roles = dict.fromkeys(_GPIO, "gpio")
    roles.update(_PORTS)
    kinds, settings = {}, {}
    for spec in modules:
        name = spec.get("id") if isinstance(spec, dict) else None
        if (not isinstance(name, str) or not re.fullmatch(r"[\w-]{1,48}", name)
                or name in kinds or name in roles):
            raise LabError(f"Модулю нужно уникальное имя длиной до 48 знаков. Проверьте {name!r}.")
        kind = spec.get("type")
        if not isinstance(kind, str) or kind not in DEVICES:
            raise LabError(f"Неизвестный тип устройства {kind!r}.")
        if type(spec.get("version")) is not int or spec["version"] != 1:
            raise LabError(f"Для модуля {name} нужна версия 1.")
        params = spec.get("params", {})
        if not isinstance(params, dict):
            raise LabError(f"Параметры модуля {name} нужно записать в объект params.")
        clean = {}
        if kind in _INPUTS:
            active = params.get("active", 0 if kind == "door" else 1)
            clean["active"] = _integer(f"{name}.active", active, 1)
        if kind in _MAX_VALUE and kind != "uart":
            clean["initial"] = _integer(f"{name}.initial", params.get("initial", 0), _MAX_VALUE[kind])
        if kind == "i2c":
            clean["address"] = _integer(f"{name}.address", params.get("address", 0x40), 127)
        if params.keys() - clean.keys():
            raise LabError(f"Неизвестный параметр в описании модуля {name}.")
        kinds[name], settings[name] = kind, clean
        for contact, role in DEVICES[kind].items():
            roles[f"{name}.{contact}"] = role

    nodes = {pin: {pin} for pin, role in roles.items() if role in _DIGITAL}
    ports = {pin: set() for pin in _PORTS}
    connected = set()
    seen = set()
    for wire in wires:
        if (not isinstance(wire, list) or len(wire) != 2
                or not all(isinstance(p, str) and p in roles for p in wire)):
            raise LabError(f"Проверьте оба контакта провода {wire!r}.")
        a, b = wire
        pair = frozenset(wire)
        if a == b or pair in seen:
            raise LabError(f"Повтор провода или соединение контакта с собой: {a} и {b}.")
        seen.add(pair)
        if a in nodes and b in nodes:
            merged = nodes[a] | nodes[b]
            sources = sorted(p for p in merged if roles[p] == "source")
            if len(sources) > 1:
                raise LabError(f"На линии два источника: {sources[0]} и {sources[1]}.")
            for pin in merged:
                nodes[pin] = merged
        else:
            if b in ports:
                a, b = b, a
            if a not in ports or b in ports or roles[a] != roles[b]:
                raise LabError(f"Несовместимые контакты {a} и {b}.")
            if b in connected or (ports[a] and a in {"A0", "UART_RX", "UART_TX"}):
                raise LabError(f"Линия {a} или {b} уже занята.")
            ports[a].add(b.split(".")[0])
        connected.update(wire)
    lines = sorted({tuple(sorted(group)) for group in nodes.values()})
    return kinds, settings, ports, lines, connected


def validate_circuit(circuit):
    """Проверить модули и соединения до сохранения проекта или создания машины."""
    _layout(circuit)


class Board:
    """Входные события заданы логическими значениями, у двери 1 означает «открыта»."""

    def __init__(self, memory, circuit):
        if len(memory) <= I2C_STATUS:
            raise LabError("В памяти нет места для регистров лаборатории.")
        self.memory = memory
        self.kinds, self.params, self.ports, self.lines, self.connected = _layout(circuit)
        self._mask = sum(1 << i for i, pin in enumerate(_GPIO) if pin in self.connected)
        self.reset()

    def reset(self):
        for start, end in ((GPIO_DIR, GPIO_ERROR), (TIMER_PERIOD, TIMER_STATUS),
                           (ADC_VALUE, PWM_PERIOD), (UART_RX, UART_TX_COUNT),
                           (SPI_SELECT, SPI_STATUS), (I2C_ADDR, I2C_STATUS)):
            self.memory[start:end + 1] = bytes(end + 1 - start)
        self.time_ms = self._dir = self._out = 0
        self.values = {name: p["initial"] for name, p in self.params.items() if "initial" in p}
        self.modules = dict.fromkeys(self.kinds, 0)
        self.issues = []
        self._reset_timer()
        self.memory[PWM_PERIOD] = TICK_MS
        self._pwm = {"enabled": False, "period": TICK_MS, "pin": 0, "duty": 0, "edges": []}
        self._pwm_error = ""
        self._rx = deque()
        self._tx = deque()
        self._sent = deque(maxlen=64)
        self._received = self._uart_flags = 0
        self._selected = self._spi_rx = self._spi_status = 0
        self._i2c_data = self._i2c_status = 0
        self._bus_errors = {}
        self._history = deque(maxlen=32)
        self._signals()

    def apply(self, events):
        """Принять набор событий целиком. Уровни сохраняются до следующего изменения."""
        if not isinstance(events, dict):
            raise LabError("События задаются парами «имя модуля и значение».")
        for name, value in events.items():
            kind = self.kinds.get(name)
            if kind not in _MAX_VALUE:
                raise LabError(f"Нет управляемого входа {name!r}.")
            _integer(name, value, _MAX_VALUE[kind])
        for name, value in events.items():
            if self.kinds[name] == "uart":
                self._receive(name, value)
            else:
                self.values[name] = value
        self._signals()

    def release_buttons(self):
        self.apply({name: 0 for name, kind in self.kinds.items() if kind == "button"})

    def _reset_timer(self):
        self._period = self._pending = 0
        self._due = None
        self._periodic = self._overflow = False
        self._timer_error = ""

    def interrupt_pending(self):
        """На границе инструкций CPU проверяет также собственный запрет вложенного входа."""
        return bool(self._pending and self.memory[TIMER_MASK] & 1)

    def _timer_status(self):
        self.memory[TIMER_PENDING] = self._pending
        self.memory[TIMER_STATUS] = ((self._due is not None) | (self._periodic << 1)
                                     | (self._overflow << 2) | (bool(self._timer_error) << 3))

    def acknowledge(self):
        """Принять запись ACK=1 один раз, в том числе перед IRET внутри такта."""
        command = self.memory[TIMER_ACK]
        self.memory[TIMER_ACK] = 0
        taken = bool(command == 1 and self._pending)
        if taken:
            self._pending -= 1
        self._timer_status()
        return taken

    def _timer(self):
        self.acknowledge()
        command = self.memory[TIMER_CTRL]
        self.memory[TIMER_CTRL] = 0
        if command in (1, 2):
            period = int.from_bytes(self.memory[TIMER_PERIOD:TIMER_PERIOD + 2], "little")
            if not period or period % TICK_MS:
                self._timer_error = "Период таймера должен быть от 10 до 65530 мс с шагом 10 мс."
            else:
                self._period = period
                self._periodic = command == 2
                self._due = self.time_ms + period
                self._timer_error = ""
        elif command == 3:
            self._due = None
            self._periodic = False
            self._timer_error = ""
        elif command == 4:
            self._reset_timer()
        elif command:
            self._timer_error = "TIMER_CTRL принимает 1 (пуск), 2 (повтор), 3 (стоп) или 4 (сброс)."
        # Фиксируем новые события уже для следующего чтения программы.
        if self._due is not None and self._due <= self.time_ms + TICK_MS:
            if self._pending == 255:
                self._overflow = True
            else:
                self._pending += 1
            self._due = self._due + self._period if self._periodic else None

    def _analog(self):
        source = next(iter(self.ports["A0"]), None)
        position = self.values.get(source, 0)
        self._adc = (position * 255 + 500) // 1000  # ближайшее целое, половина вверх
        self.memory[ADC_VALUE] = self._adc
        self.memory[ADC_STATUS] = int(source is not None)
        self.pins["A0"] = position if source else None
        for name, kind in self.kinds.items():
            if kind == "knob":
                self.modules[name] = self.pins[f"{name}.out"] = self.values[name]

    def _pulse(self):
        """Фронты за [t, t+10 мс) в микросекундах, без опроса на каждом отсчёте."""
        duty, pin, enabled, period = self.memory[PWM_DUTY:PWM_PERIOD + 1]
        self._pwm_error = ""
        if enabled and (enabled != 1 or pin >= 8 or period == 0):
            self._pwm_error = "Для ШИМ укажите PWM_CTRL=1, номер вывода 0–7 и период 1–255 мс."
        elif enabled and not (self._dir & (1 << pin)):
            self._pwm_error = f"Для ШИМ настройте P{pin} на выход в GPIO_DIR."
        self._pwm = {"enabled": bool(enabled and not self._pwm_error),
                     "pin": pin, "duty": duty, "period": period, "edges": []}
        if not self._pwm["enabled"]:
            return
        start = self.time_ms * 1000
        stop = start + TICK_MS * 1000
        period_us = period * 1000
        high_us = (duty * period_us + 127) // 255
        self._pwm["level"] = int(stop % period_us < high_us)
        current = int(start % period_us < high_us)
        self._pwm["start_level"] = current
        if duty in (0, 255):
            return
        for cycle in range(start - start % period_us, stop, period_us):
            for when, level in ((cycle, 1), (cycle + high_us, 0)):
                if start <= when < stop:
                    self._pwm["edges"].append([when, level])

    def _record(self, bus, device, value, status, *, incoming=False, **extra):
        self._history.append({"time_ms": self.time_ms if incoming else self.time_ms + TICK_MS,
                              "bus": bus, "device": device, "value": value, "status": status, **extra})

    def _receive(self, name, value):
        if name not in self.ports["UART_RX"]:
            self._uart_flags |= 64
            self._bus_errors["uart"] = f"Соедините {name}.tx с UART_RX."
            status = "disconnected"
        elif len(self._rx) == 16:
            self._uart_flags |= 4
            status = "overflow"
        else:
            self._rx.append(value)
            status = "ok"
        self._record("uart_rx", name, value, status, incoming=True)

    def _uart(self):
        # Терминал забирает один байт каждые два такта. Очередь можно переполнить
        # даже при исправном подключении, если передавать на каждом такте.
        m = self.memory
        command = m[UART_CTRL]
        m[UART_CTRL] = 0
        if command & 4:
            self._uart_flags &= ~(4 | 8 | 64)
            self._bus_errors.pop("uart", None)
        if command & 2:
            self._uart_flags &= ~(16 | 32)
            if self._rx:
                self._received = self._rx.popleft()
                self._uart_flags |= 32
            else:
                self._received = 0
                self._uart_flags |= 16
        target = next(iter(self.ports["UART_TX"]), None)
        if command & 1:
            if target is None:
                self._uart_flags |= 64
                self._bus_errors["uart"] = "Подключите UART_TX к входу rx терминала."
                self._record("uart_tx", None, m[UART_TX], "disconnected")
            elif len(self._tx) == 16:
                self._uart_flags |= 8
                self._record("uart_tx", target, m[UART_TX], "overflow")
            else:
                self._tx.append(m[UART_TX])
        if self._tx and (self.time_ms + TICK_MS) % (2 * TICK_MS) == 0:
            byte = self._tx.popleft()
            self.modules[target] = byte
            self._sent.append(byte)
            self._record("uart_tx", target, byte, "ok")

    def _spi(self):
        m = self.memory
        select, value, command = m[SPI_SELECT], m[SPI_TX], m[SPI_CTRL]
        m[SPI_CTRL] = 0
        previous = self._selected
        self._selected = select
        if not command and previous == select:
            return
        self._spi_status = self._spi_rx = 0
        self._bus_errors.pop("spi", None)
        devices = self.ports["SPI_CS0"] if select == 1 else self.ports["SPI_CS1"]
        target = None
        if select not in (0, 1, 2):
            problem = "Для SPI выберите один индикатор маской 1 или 2."
        elif previous and select and previous != select:
            problem = "Сначала снимите выбор предыдущего индикатора записью SPI_SELECT=0."
        elif not command:
            return
        elif command != 1 or not select or previous != select:
            problem = "Выберите индикатор за такт до передачи, затем запишите SPI_CTRL=1."
        elif len(devices) != 1:
            problem = f"Подключите один индикатор к SPI_CS{select - 1}."
        else:
            target = next(iter(devices))
            if target not in self.ports["SPI_MOSI"] or target not in self.ports["SPI_SCK"]:
                problem = f"Проверьте линии MOSI и SCK индикатора {target}."
            else:
                self._spi_status = 1
                if target in self.ports["SPI_MISO"]:
                    self._spi_rx = self.modules[target]
                    self._spi_status |= 4
                self.modules[target] = value
                self._record("spi", target, value, "ok", select=select, reply=self._spi_rx)
                return
        self._spi_status = 2
        self._bus_errors["spi"] = problem
        self._record("spi", target, value, "error", select=select)

    def _i2c(self):
        m = self.memory
        command = m[I2C_CTRL]
        if not command:
            return
        m[I2C_CTRL] = 0
        address, field = m[I2C_ADDR], m[I2C_FIELD]
        sensors = self.ports["I2C_SDA"] & self.ports["I2C_SCL"]
        matches = [name for name in sensors if self.params[name]["address"] == address]
        self._bus_errors.pop("i2c", None)
        self._i2c_data = 0
        target = None
        if command != 1 or address > 127 or field not in (0, 1):
            self._i2c_status = 8
            self._bus_errors["i2c"] = "Проверьте I2C_CTRL=1, адрес 0–127 и номер поля 0 или 1."
        elif not matches:
            self._i2c_status = 2
            self._bus_errors["i2c"] = f"Нет подтверждения I²C по адресу {address:#04x}. Проверьте SDA и SCL."
        elif len(matches) > 1:
            self._i2c_status = 4
            self._bus_errors["i2c"] = f"Конфликт адреса {address:#04x} у датчиков {', '.join(sorted(matches))}."
        else:
            self._i2c_status = 1
            target = matches[0]
            self._i2c_data = self.values[target] if field == 0 else 1
        self._record("i2c", target, self._i2c_data if target else None, "ok" if target else "error",
                     address=address, field=field)

    def _bus_status(self):
        self.issues.extend(self._bus_errors.values())
        self._uart_status = self._uart_flags | int(bool(self._rx)) | ((len(self._tx) < 16) << 1)
        m = self.memory
        m[UART_RX] = self._received
        m[UART_STATUS:UART_TX_COUNT + 1] = bytes((self._uart_status, len(self._rx), len(self._tx)))
        m[SPI_RX:SPI_STATUS + 1] = bytes((self._spi_rx, self._spi_status))
        m[I2C_DATA:I2C_STATUS + 1] = bytes((self._i2c_data, self._i2c_status))
        for name, kind in self.kinds.items():
            if kind == "i2c":
                self.modules[name] = self.values[name]

    def _signals(self):
        levels = {}
        self.issues = []
        self._timer_status()
        if self._timer_error:
            self.issues.append(self._timer_error)
        if self._pwm_error:
            self.issues.append(self._pwm_error)
        for name, kind in self.kinds.items():
            if kind in _INPUTS:
                level = self.values[name] ^ (1 - self.params[name]["active"])
                self.modules[name] = levels[f"{name}.out"] = level
        for i, pin in enumerate(_GPIO):
            if self._dir & (1 << i):
                levels[pin] = (self._out >> i) & 1
        pwm_pin = _GPIO[self._pwm["pin"]] if self._pwm["enabled"] else None
        if pwm_pin:
            levels[pwm_pin] = self._pwm["level"]
        self.pins = {}
        self._brightness = {}
        self._error = 0
        for line in self.lines:
            drivers = [p for p in line if p in levels]
            if len(drivers) > 1:
                self.issues.append(f"Такт {self.time_ms // TICK_MS}: конфликт выходов {', '.join(drivers)}.")
                self._error |= sum(1 << i for i, pin in enumerate(_GPIO) if pin in line)
                level = None  # при конфликте сигнал к нагрузкам не проходит
            else:
                level = levels[drivers[0]] if drivers else 0
            self.pins.update(dict.fromkeys(line, level))
            for contact in line:
                if contact.endswith(".in"):
                    self._brightness[contact[:-3]] = (self._pwm["duty"] if pwm_pin in line and level is not None
                                                       else 255 if level else 0)
        self._in = sum(1 << i for i, pin in enumerate(_GPIO) if self.pins[pin])
        self.memory[GPIO_IN:GPIO_ERROR + 1] = bytes((self._in, self._mask, self._error))
        for name, kind in self.kinds.items():
            if kind in {"led", "traffic"}:
                self.modules[name] = sum(1 << i for i, key in enumerate(DEVICES[kind])
                                         if self.pins[f"{name}.{key}"])
        self._analog()
        self._bus_status()

    def tick(self):
        self._dir, self._out = self.memory[GPIO_DIR], self.memory[GPIO_OUT]
        self._timer()
        self._pulse()
        self._uart()
        self._spi()
        self._i2c()
        self.time_ms += TICK_MS
        self._signals()
        return self.snapshot()

    def snapshot(self):
        return {
            "tick": self.time_ms // TICK_MS, "time_ms": self.time_ms,
            "dir": self._dir, "out": self._out, "in": self._in,
            "connected": self._mask, "error": self._error,
            "modules": dict(self.modules), "values": dict(self.values),
            "pins": dict(self.pins), "issues": self.issues.copy(),
            "adc": self._adc, "brightness": dict(self._brightness),
            "pwm": {**self._pwm, "edges": [edge.copy() for edge in self._pwm["edges"]]},
            "uart": {"status": self._uart_status, "rx": self._received, "rx_count": len(self._rx),
                     "rx_queue": list(self._rx), "tx_queue": list(self._tx),
                     "tx_count": len(self._tx), "sent": list(self._sent)},
            "spi": {"status": self._spi_status, "select": self._selected, "rx": self._spi_rx},
            "i2c": {"status": self._i2c_status, "data": self._i2c_data},
            "transactions": [event.copy() for event in self._history],
            "timer": {
                "period": self._period, "pending": self._pending, "running": self._due is not None,
                "periodic": self._periodic, "overflow": self._overflow, "irq": self.interrupt_pending(),
                "remaining": self._due - self.time_ms if self._due is not None else 0,
            },
        }
