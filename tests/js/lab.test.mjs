import assert from "node:assert/strict";
import test from "node:test";

import { connections, moduleInfo, pinLabel, wireProblem } from "../../src/vcomputer/learn_ui/js/lab-board.js";
import { compareRuns, firstReading, irqLabel, labControls, labRoute, plotPath, pulsePath, replayStatus, transactionText, uartStatus } from "../../src/vcomputer/learn_ui/js/lab.js";

const circuit = { modules: [{ id: "key", type: "button" }, { id: "door", type: "button" },
  { id: "bulb", type: "led" }, { id: "knob", type: "analog" }, { id: "second", type: "analog" }] };
const catalog = [{ type: "button", ports: [{ name: "out", role: "source" }] },
  { type: "led", ports: [{ name: "in", role: "sink" }] },
  { type: "analog", ports: [{ name: "out", role: "analog" }] }];
const roles = connections(circuit, ["P0","P1","P2","A0","I2C_SDA"], catalog);

test("wires allow fan-out, reject duplicate, type conflicts and indirect driver collisions", () => {
  const links = [["key.out","P0"], ["P0","P1"], ["door.out","P2"], ["knob.out","A0"]];
  assert.equal(wireProblem(links, roles, "P1", "bulb.in"), "");
  assert.match(wireProblem(links, roles, "P1", "P2"), /источника/);
  assert.match(wireProblem(links, roles, "P1", "P0"), /уже есть/);
  assert.match(wireProblem(links, roles, "P1", "P1"), /другой/);
  assert.match(wireProblem(links, roles, "P1", "knob.out"), /разные/);
  assert.match(wireProblem(links, roles, "second.out", "A0"), /занят/);
});

test("zero and a disconnected or conflicting pin have distinct labels, independent of colour", () => {
  const snap = { dir: 1, pins: { P0: 0, P1: null }, modules: { bulb: 0 }, values: { door: 1 } };
  assert.equal(pinLabel("P0", "gpio", snap, true), "выход · 0");
  assert.equal(pinLabel("P1", "gpio", snap, true), "вход · конфликт");
  assert.equal(pinLabel("P2", "gpio", snap, false), "вход · разрыв");
  assert.match(pinLabel("SPI_MISO", "spi_miso", null, true), /ответ/);
  assert.match(pinLabel("SPI_CS1", "spi_cs", null, true), /одного индикатора/);
  assert.match(pinLabel("I2C_SDA", "i2c_sda", null, true), /обе стороны/);
  assert.equal(moduleInfo({ type: "door", id: "door" }, snap), "Дверь открыта");
  assert.equal(moduleInfo({ type: "led", id: "bulb" }, snap), "Погашен");
});

test("a missing observation breaks the trace instead of drawing a zero level", () => {
  const history = [0,1,null,0].map(v => ({ pins: { P0: v } }));
  assert.equal(plotPath(history, "P0"), "M26,74H172V18M464,74");
  assert.equal(plotPath(history, "P1"), "");
});

test("PWM uses microsecond edges even when both sampled pin levels are high", () => {
  const history = [10, 20].map(t => ({ time_ms: t, pins: { P0:1 },
    pwm: { enabled:true, pin:0, period:10, start_level:1, edges:[[t*1000-5000,0]] } }));
  assert.deepEqual(pulsePath(history, 1, "P0"), {
    d:"M26,18H135.5V74H245M245,18H354.5V74H464", start:0, end:20000,
  });
  assert.equal(pulsePath(history, 1, "P1"), null);
  history[1].pwm.edges = [];
  assert.ok(pulsePath(history, 1, "P0").d.endsWith("M245,18H464"));
});

test("serial diagnostics preserve zero values and identify overflow separately", () => {
  assert.equal(uartStatus(5), "Есть входной байт · Переполнение приёма");
  assert.match(transactionText({ time_ms:0, bus:"uart_rx", value:0, status:"ok" }), /0 мс.*RX.*байт 0.*Готово/);
  assert.match(transactionText({ time_ms:10, bus:"spi", select:1, reply:0, value:2 }), /SPI.*выбор 1.*байт 2.*ответ 0/);
  assert.match(transactionText({ time_ms:20, bus:"i2c", address:64, field:0, status:"error" }), /I²C.*0x40.*поле 0.*Ошибка/);
});

test("unsupported stages and languages are not offered", () => {
  assert.deepEqual(labRoute("free","transfer","asm"), { id:"free", stage:"practice", language:"asm" });
  assert.equal(labRoute("timer","transfer","python",[{ id:"timer", has_transfer:false }]).stage, "practice");
  assert.equal(labRoute("irq","practice","python").language, "asm");
  assert.equal(labRoute("button","transfer","python").stage, "transfer");
});

test("interrupt trace distinguishes return, entry, and unacknowledged re-entry", () => {
  assert.match(irqLabel({ irq:"enter", interrupted_pc:0x20004 }), /Вход.+0x20004/);
  assert.match(irqLabel({ irq:"repeat", interrupted_pc:0x20008 }), /Повторный вход.+0x20008/);
  assert.match(irqLabel({ name:"IRET", next_pc:0x20004 }), /Возврат.+0x20004/);
  assert.equal(irqLabel({ name:"WAIT" }), "—");
  assert.ok(labControls({ language:"asm", debug:{ status:"paused" } }, "1", false).step);
  assert.ok(!labControls({ language:"python", debug:{ status:"paused" } }, "1", false).step);
});

test("a forecast is required before starting, wiring is locked until halt or error", () => {
  const controls = (status, choice = "unknown") => labControls({ id:"lamp", debug: { status } }, choice, true);
  assert.ok(!controls(null, null).run);
  for (const status of ["halted","stopped","error"]) {
    assert.ok(controls(status,"0").run && controls(status).check && controls(status).save && !controls(status).active);
  }
  assert.ok(controls("paused").frame && controls("paused").stop && !controls("paused").save);
  assert.ok(!controls("running").frame && controls("running").pause && !controls("running").check);
  const own = labControls({ id:"free" }, null, true);
  assert.ok(own.run && !own.check);
});

test("no observed tick is distinct from a measured zero", () => {
  assert.equal(firstReading(null), "");
  const measured = firstReading({ tick: 1, time_ms: 10, direction: 1, inputs: 0, outputs: 0, modules: { lamp: 0 } });
  assert.match(measured, /такт 1.*10 мс.*DIR = 1.*IN = 0.*OUT = 0.*lamp = 0/);
  const opened = firstReading({ tick: 2, inputs: 0, outputs: 0, values: {door: 1}, modules: {door: 0} });
  assert.match(opened, /Задали door = 1.*IN = 0.*На модулях door = 0/);
});

test("comparison aligns retained ticks and distinguishes previous wiring", () => {
  const previous = [{tick: 2, pins: {P0: 1}}, {tick: 3, pins: {P0: 0}}];
  const history = [{tick: 3, pins: {P0: 1}}];
  const debug = { previous, history, previous_circuit: {wires: [["P0", "lamp.in"]]} };
  assert.match(compareRuns(debug, 3, "P0"), /прошлый уровень 0, текущий 1.*P0 ↔ lamp.in/);
  assert.match(compareRuns(debug, 2, "P0"), /только у одного запуска/);
});

test("a replay displays the next input, an input already applied inside a tick, and completion separately", () => {
  const message = (changes, used = 0, status = "paused") => replayStatus({
    status, tick: 1, cpu: { used }, replay: {label: "Кнопка", ticks: 2, changes},
  });
  assert.match(message({button: 0}), /Такт 2.*будет подано button = 0/);
  assert.match(message({button: 0}, 1), /Такт 2.*уже подано button = 0/);
  assert.match(message({}), /без новых событий/);
  assert.match(message({}, 0, "halted"), /до конца ряда/);
  assert.match(message(null, 0, "stopped"), /Все входы поданы/);
});
