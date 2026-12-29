"""Автономные опыты. Записи в регистры видны на границе виртуального такта."""

import json

import pytest

from vcomputer import lab


def _circuit(modules, wires, params=None):
    return {
        "version": 1,
        "modules": [{"id": name, "type": kind, "version": 1, "params": (params or {}).get(name, {})}
                    for name, kind in modules.items()],
        "wires": [list(wire) for wire in wires],
    }


def _board(modules=None, wires=(), params=None):
    return lab.Board(bytearray(256), _circuit(modules or {}, wires, params))


def test_reset_is_scoped_to_device_registers_and_inputs_cannot_be_forged():
    memory = bytearray([0xA5] * 256)
    board = lab.Board(memory, _circuit({}, []))
    assert all(memory[i] == 0xA5 for i in (0x69, 0x6F, 0x75, 0x8A, 0xCF, 0xF0, 0xF1))
    assert memory[lab.GPIO_DIR:lab.GPIO_ERROR + 1] == bytes(5)
    initial = board.snapshot()
    memory[lab.GPIO_IN:lab.GPIO_ERROR + 1] = b"\xff\xff\xff"
    board.apply({})
    assert board.snapshot() == initial and board.time_ms == 0
    assert memory[lab.GPIO_IN:lab.GPIO_ERROR + 1] == bytes(3)
    memory[lab.GPIO_DIR:lab.GPIO_OUT + 1] = b"\x01\x05"
    assert board.snapshot() == initial
    state = board.tick()
    assert state["in"] == 1 and state["out"] == 5 and state["connected"] == 0
    assert board.time_ms == 10 and state["tick"] == 1
    board.reset()
    assert board.snapshot() == initial


def test_button_control_is_different_from_a_direct_wire_and_two_consumers_share_output():
    board = _board({"button": "button", "lamp": "led", "other": "led"},
                   [("button.out", "P2"), ("P5", "lamp.in"), ("other.in", "P5")])
    mem = board.memory
    mem[lab.GPIO_DIR] = 0x20
    for i, pressed in enumerate([0, 1, 1, 0, 1]):
        board.apply({"button": pressed})
        assert board.time_ms == i * 10
        assert bool(mem[lab.GPIO_IN] & 4) == pressed
        mem[lab.GPIO_OUT] = 0x80 | (0x20 if mem[lab.GPIO_IN] & 4 else 0)
        state = board.tick()
        assert state["connected"] == 0x24 and state["error"] == 0
        assert state["out"] & 0x80 and state["in"] == pressed * 0x24
        assert state["modules"]["lamp"] == state["modules"]["other"] == pressed
    board.release_buttons()
    assert board.snapshot()["modules"] == {"button": 0, "lamp": 1, "other": 1}
    assert board.memory[lab.GPIO_IN] == 0x20
    assert board.tick()["modules"]["lamp"] == 1  # если программа не выключила выход
    state["modules"]["lamp"] = 0
    assert board.snapshot()["modules"]["lamp"] == 1


def test_traffic_swapped_contacts_and_preserving_other_outputs():
    board = _board({"lights": "traffic", "lamp": "led"},
                   [("P2", "lights.red"), ("P1", "lights.yellow"), ("P0", "lights.green"), ("P7", "lamp.in")])
    board.memory[lab.GPIO_DIR] = 0x87
    for bits, expected in [(1, 4), (2, 2), (4, 1), (3, 6)]:
        board.memory[lab.GPIO_OUT] = bits | 0x80
        assert board.tick()["modules"] == {"lights": expected, "lamp": 1}


@pytest.mark.parametrize("active", [0, 1])
def test_door_switch_and_momentary_button_on_focus_loss(active):
    board = _board({"key": "button", "switch": "switch", "door": "door"},
                   [("P0", "key.out"), ("P1", "switch.out"), ("P2", "door.out")],
                   {"door": {"active": active}})
    assert board.memory[lab.GPIO_IN] == (1 - active) << 2
    board.apply({"key": 1, "switch": 1, "door": 1})
    assert board.memory[lab.GPIO_IN] == 3 + (active << 2)
    board.release_buttons()
    assert board.memory[lab.GPIO_IN] == 2 + (active << 2)
    assert board.snapshot()["values"] == {"key": 0, "switch": 1, "door": 1}
    assert board.snapshot()["in"] == board.memory[lab.GPIO_IN]
    assert board.time_ms == 0


def test_conflicting_outputs_stop_propagation_until_direction_changes():
    board = _board({"btn": "button", "lamp": "led", "safe": "led"},
                   [("btn.out", "P2"), ("lamp.in", "P2"), ("P4", "safe.in")])
    board.apply({"btn": 1})
    assert board.snapshot()["modules"]["lamp"] == 1  # прямое соединение
    board.memory[lab.GPIO_DIR] = board.memory[lab.GPIO_OUT] = 0x14
    state = board.tick()
    assert state["error"] == 4 and state["in"] == 0x10
    assert state["pins"]["P2"] is None
    assert state["modules"]["lamp"] == 0 and state["modules"]["safe"] == 1
    assert all(text in state["issues"][0] for text in ("Такт 1", "P2", "btn.out"))
    board.memory[lab.GPIO_DIR] = 0x10
    state = board.tick()
    assert state["error"] == 0 and not state["issues"]
    assert state["modules"]["lamp"] == 1


@pytest.mark.parametrize("wires", [
    [("btn.out", "door.out")], [("btn.out", "P0"), ("P0", "door.out")],
    [("lamp.in", "P2"), ("P2", "lamp.in")], [("P0", "P0")], [("P8", "lamp.in")],
    [("btn.out", "A0")], [("btn.out", "lamp.out")], [("A0", "UART_TX")],
])
def test_invalid_or_duplicate_wires(wires):
    with pytest.raises(lab.LabError):
        _board({"btn": "button", "door": "door", "lamp": "led"}, wires)


@pytest.mark.parametrize("data", [
    None, [], {}, {"version": True, "modules": [], "wires": []},
    _circuit({"bad": "sensor"}, []), _circuit({"P1": "button"}, []),
    _circuit({"btn": "button"}, [], {"btn": {"active": 2}}),
    _circuit({"btn": "button"}, [], {"btn": {"unknown": 1}}),
    {"version": 1, "modules": [{"id": "l", "type": "led", "version": 2}], "wires": []},
])
def test_invalid_circuit_does_not_change_the_original_memory(data):
    memory = bytearray([0xFF] * 256)
    with pytest.raises(lab.LabError):
        lab.Board(memory, data)
    assert memory == b"\xff" * 256


@pytest.mark.parametrize("events", [None, [], {"lamp": 0}, {"btn": 2}, {"btn": 1, "missing": 0}])
def test_rejected_input_is_atomic(events):
    board = _board({"btn": "button", "lamp": "led"})
    before = board.snapshot()
    with pytest.raises(lab.LabError):
        board.apply(events)
    assert before == board.snapshot()
    assert json.loads(json.dumps(before)) == before


def _start(board, period, command=1):
    board.memory[lab.TIMER_PERIOD:lab.TIMER_CTRL + 1] = period.to_bytes(2, "little") + bytes([command])


def test_one_shot_records_event_without_turning_off_any_light():
    board = _board({"lamp": "led", "other": "button"}, [("P1", "lamp.in"), ("other.out", "P0")])
    m = board.memory
    m[lab.GPIO_DIR] = m[lab.GPIO_OUT] = 2
    _start(board, 2000)
    for now in range(10, 2020, 10):
        if board.time_ms == 700:
            board.apply({"other": 1})
            assert m[lab.GPIO_IN] & 1
        s = board.tick()
        assert board.time_ms == now and m[lab.TIMER_CTRL] == 0
        assert s["timer"]["running"] == (now < 2000)
        assert s["timer"]["remaining"] == max(0, 2000 - now)
        assert m[lab.TIMER_PENDING] == int(now >= 2000)
        assert s["modules"]["lamp"] == 1
    m[lab.TIMER_MASK] = 1
    assert board.interrupt_pending()
    m[lab.TIMER_ACK] = 1
    assert board.acknowledge()
    assert not board.acknowledge() and not board.interrupt_pending()
    assert m[lab.TIMER_ACK] == m[lab.TIMER_PENDING] == 0 and board.time_ms == 2010


@pytest.mark.parametrize("period", [100, 250, 500])
def test_periodic_uses_latched_period_independent_of_polling(period):
    board = _board()
    m = board.memory
    _start(board, period, 2)
    for now in range(10, 2010, 10):
        state = board.tick()
        assert state["timer"]["period"] == period and state["timer"]["periodic"]
        assert state["timer"]["pending"] == now // period == m[lab.TIMER_PENDING]
        assert m[lab.TIMER_STATUS] == 3 and not board.interrupt_pending()
        m[lab.TIMER_PERIOD:lab.TIMER_PERIOD + 2] = b"\x00\x00"
        for _ in range(now % 3):
            board.apply({})
            assert board.snapshot() == state
    m[lab.TIMER_CTRL] = 3
    m[lab.TIMER_ACK] = 1
    assert not board.tick()["timer"]["running"]
    assert board.tick()["timer"]["pending"] == 2000 // period - 1


def test_alarm_restarts_at_new_door_opening_not_while_held():
    board = _board({"door": "door", "alert": "led"}, [("door.out", "P2"), ("P5", "alert.in")])
    m = board.memory
    m[lab.GPIO_DIR] = 0x20
    was_open = False
    events = {0: 1, 400: 0, 1500: 1}
    for now in range(0, 3520, 10):
        if now in events:
            board.apply({"door": events[now]})
        opened = not (m[lab.GPIO_IN] & 4)
        if opened and not was_open:
            m[lab.GPIO_OUT] = 0x20
            _start(board, 2000)
        was_open = opened
        if m[lab.TIMER_PENDING]:
            assert now == 3500
            m[lab.TIMER_ACK] = 1
            m[lab.GPIO_OUT] = 0
        assert board.tick()["modules"]["alert"] == int(now < 3500)


def test_timer_saturates_and_overflow_is_sticky_until_reset():
    board = _board()
    m = board.memory
    m[lab.TIMER_PENDING] = 255
    m[lab.TIMER_MASK] = 1
    assert not board.interrupt_pending()
    _start(board, 10, 2)
    for _ in range(255):
        board.tick()
    assert m[lab.TIMER_PENDING] == 255 and not board.snapshot()["timer"]["overflow"]
    assert board.tick()["timer"]["overflow"] and m[lab.TIMER_STATUS] == 7
    m[lab.TIMER_CTRL] = 3
    m[lab.TIMER_ACK] = 1
    assert board.tick()["timer"]["pending"] == 254
    assert m[lab.TIMER_STATUS] == 4 and board.interrupt_pending()
    m[lab.TIMER_CTRL] = 4
    state = board.tick()
    assert not state["timer"]["overflow"] and m[lab.TIMER_PENDING] == 0
    assert not board.interrupt_pending()


@pytest.mark.parametrize("period", [0, 1, 25, 65535])
def test_invalid_timer_does_not_schedule_an_event(period):
    board = _board()
    _start(board, period)
    assert "Период" in board.tick()["issues"][0]
    assert board.memory[lab.TIMER_STATUS] == 8
    assert not board.snapshot()["timer"]["running"]
    _start(board, 10)
    assert not board.tick()["issues"]
    assert board.memory[lab.TIMER_PENDING] == 1


@pytest.mark.parametrize("position,expected", [(0, 0), (499, 127), (500, 128), (501, 128), (1000, 255)])
def test_adc_rounds_half_up_before_the_first_instruction(position, expected):
    board = _board({"handle": "knob"}, [("A0", "handle.out")])
    board.apply({"handle": position})
    assert board.time_ms == 0
    assert board.memory[lab.ADC_STATUS] == 1 and board.memory[lab.ADC_VALUE] == expected
    assert board.snapshot()["pins"]["A0"] == position
    board.memory[lab.ADC_VALUE] = expected ^ 255
    assert board.tick()["adc"] == expected
    with pytest.raises(lab.LabError):
        board.apply({"handle": 1001})
    other = _board({"handle": "knob"})
    assert other.snapshot()["pins"]["A0"] is None
    assert other.memory[lab.ADC_STATUS] == 0


@pytest.mark.parametrize("duty", [0, 128, 255])
def test_pwm_average_and_edges_are_not_samples_from_the_browser(duty):
    board = _board({"lamp": "led", "other": "led"}, [("lamp.in", "P1"), ("P0", "other.in")])
    m = board.memory
    m[lab.GPIO_DIR] = 3
    m[lab.GPIO_OUT] = 1
    m[lab.PWM_DUTY:lab.PWM_PERIOD + 1] = bytes([duty, 1, 1, 2])
    state = board.tick()
    assert state["pwm"]["enabled"] and state["pwm"]["duty"] == duty
    assert state["brightness"] == {"lamp": duty, "other": 255}
    assert state["out"] == 1 and state["in"] == (3 if duty else 1)
    if duty == 128:
        assert state["pwm"]["edges"] == [[t, level] for start in range(0, 10000, 2000)
                                         for t, level in [(start, 1), (start + 1004, 0)]]
        state["pwm"]["edges"].clear()
        assert len(board.snapshot()["pwm"]["edges"]) == 10
        assert board.tick()["pwm"]["edges"][0] == [10000, 1]
    else:
        assert not state["pwm"]["edges"]
    m[lab.PWM_CTRL] = 0
    assert board.tick()["brightness"]["lamp"] == 0


def test_pwm_cannot_drive_an_input_or_wrap_an_invalid_pin():
    board = _board()
    m = board.memory
    m[lab.PWM_CTRL] = 1
    m[lab.PWM_DUTY] = 255
    assert "GPIO_DIR" in board.tick()["issues"][0]
    m[lab.PWM_PIN] = 255
    assert "PWM_CTRL" in board.tick()["issues"][0]
    assert board.snapshot()["in"] == 0


def _terminal():
    return _board({"term": "uart"}, [("UART_TX", "term.rx"), ("term.tx", "UART_RX")])


def test_uart_distinguishes_empty_from_zero_and_discards_new_bytes_on_overflow():
    board = _terminal()
    m = board.memory
    for i in range(17):
        board.apply({"term": i})
    assert m[lab.UART_RX_COUNT] == 16 and m[lab.UART_STATUS] & 4
    for i in range(16):
        m[lab.UART_CTRL] = 2
        state = board.tick()
        assert m[lab.UART_CTRL] == 0 and state["uart"]["rx_count"] == 15 - i
        assert state["uart"]["rx"] == i == m[lab.UART_RX]
        assert m[lab.UART_STATUS] & 32 and not (m[lab.UART_STATUS] & 16)
    m[lab.UART_CTRL] = 2
    board.tick()
    assert m[lab.UART_RX] == 0 and m[lab.UART_STATUS] & 16 and not m[lab.UART_STATUS] & 32
    board.apply({"term": 0})
    m[lab.UART_CTRL] = 6
    board.tick()
    assert m[lab.UART_STATUS] == 34 and m[lab.UART_RX] == 0


def test_uart_tx_queue_remains_ordered_across_overflow_and_reset():
    board = _terminal()
    m = board.memory
    for i in range(32):
        m[lab.UART_CTRL] = 1
        m[lab.UART_TX] = i
        state = board.tick()
        if i == 30:
            assert state["uart"]["tx_count"] == 16 and not m[lab.UART_STATUS] & 2
    assert state["uart"]["status"] & 8 and state["uart"]["sent"] == list(range(16))
    for _ in range(30):
        state = board.tick()
    assert state["uart"]["sent"] == list(range(31)) and state["uart"]["tx_count"] == 0
    assert state["modules"]["term"] == 30
    assert state["transactions"][-1]["time_ms"] == 620
    for _ in range(2):
        m[lab.UART_CTRL] = 5
        m[lab.UART_TX] = 65
        board.tick()
    board.tick()
    state = board.tick()
    assert state["uart"]["sent"][-2:] == [65, 65] and not m[lab.UART_STATUS] & 8
    assert len(state["transactions"]) == 32
    state["transactions"][0]["bus"] = "changed"
    assert board.snapshot()["transactions"][0]["bus"] == "uart_tx"
    board.reset()
    assert board.snapshot()["uart"]["sent"] == [] and board.snapshot()["transactions"] == []


def test_uart_missing_wires_report_disconnection_and_drop_bytes():
    board = _board({"term": "uart"})
    board.apply({"term": 127})
    assert board.memory[lab.UART_STATUS] & 64 and board.memory[lab.UART_RX_COUNT] == 0
    board.memory[lab.UART_CTRL] = 1
    state = board.tick()
    assert "UART_TX" in state["issues"][0] and state["uart"]["tx_count"] == 0


def _displays():
    wires = [(port, name + "." + contact)
             for name in ("left", "right") for port, contact in (("SPI_MOSI", "mosi"), ("SPI_SCK", "sck"))]
    return _board({"left": "spi", "right": "spi"},
                  wires + [("SPI_CS0", "left.cs"), ("SPI_CS1", "right.cs"), ("SPI_MISO", "left.miso")])


def test_spi_select_transfer_and_release_affects_only_selected_device():
    board = _displays()
    m = board.memory
    for index, value in [(0, 40), (1, 41), (0, 42)]:
        m[lab.SPI_SELECT] = 1 << index
        board.tick()
        m[lab.SPI_TX] = value
        m[lab.SPI_CTRL] = 1
        state = board.tick()
        assert state["spi"]["status"] == (5 if index == 0 else 1)
        assert state["transactions"][-1]["device"] == ("left", "right")[index]
        assert state["spi"]["rx"] == (40 if value == 42 else 0)
        assert m[lab.SPI_CTRL] == 0
        m[lab.SPI_SELECT] = 0
        board.tick()
    assert board.snapshot()["modules"] == {"left": 42, "right": 41}


@pytest.mark.parametrize("select,early", [(0, False), (1, True), (3, False)])
def test_spi_bad_select_and_missing_clock(select, early):
    board = _displays()
    m = board.memory
    m[lab.SPI_SELECT] = select
    if not early:
        board.tick()
    m[lab.SPI_TX] = 250
    m[lab.SPI_CTRL] = 1
    state = board.tick()
    assert state["spi"]["status"] == 2 and state["issues"]
    assert state["modules"] == {"left": 0, "right": 0}
    missing = _board({"led": "spi"}, [("SPI_MOSI", "led.mosi"), ("SPI_CS0", "led.cs")])
    missing.memory[lab.SPI_SELECT] = 1
    missing.tick()
    missing.memory[lab.SPI_CTRL] = 1
    assert "SCK" in missing.tick()["issues"][0]


def _sensors(address=0x41):
    return _board({"first": "i2c", "second": "i2c"},
                  [("I2C_" + pin.upper(), name + "." + pin)
                   for name in ("first", "second") for pin in ("sda", "scl")],
                  {"second": {"address": address}})


def _read_sensor(board, addr, field=0):
    board.memory[lab.I2C_ADDR:lab.I2C_CTRL + 1] = bytes([addr, field, 1])
    state = board.tick()
    assert board.memory[lab.I2C_CTRL] == 0
    assert state["i2c"]["data"] == board.memory[lab.I2C_DATA]
    assert state["i2c"]["status"] == board.memory[lab.I2C_STATUS]
    return state


def test_i2c_shared_bus_selects_address_and_field_and_recovers_after_missing_ack():
    board = _sensors()
    board.apply({"first": 0, "second": 159})
    assert _read_sensor(board, 0x40)["i2c"] == {"status": 1, "data": 0}
    assert _read_sensor(board, 0x41)["i2c"] == {"status": 1, "data": 159}
    assert _read_sensor(board, 0x41, 1)["i2c"] == {"status": 1, "data": 1}
    assert _read_sensor(board, 0x41, 3)["i2c"]["status"] == 8
    state = _read_sensor(board, 0x42)
    assert state["i2c"]["status"] == 2 and state["transactions"][-1]["value"] is None
    assert "0x42" in state["issues"][0]
    assert not _read_sensor(board, 0x40)["issues"]
    state = _read_sensor(_sensors(0x40), 0x40)
    assert state["i2c"]["status"] == 4 and "Конфликт" in state["issues"][0]
    single_wire = _board({"a": "i2c"}, [("I2C_SDA", "a.sda")])
    assert _read_sensor(single_wire, 0x40)["i2c"]["status"] == 2


@pytest.mark.parametrize("wire", [("I2C_SDA", "s.scl"), ("SPI_SCK", "s.sda"), ("P0", "s.sda")])
def test_protocol_roles_cannot_be_substituted(wire):
    with pytest.raises(lab.LabError, match="Несовместимые"):
        _board({"s": "i2c"}, [wire])
