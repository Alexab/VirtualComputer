import { $ } from "./dom.js";

const field = key => $(`lab-${key}`);
const digital = new Set(["gpio", "source", "sink"]);
const special = {
  A0: "analog", UART_RX: "uart_tx", UART_TX: "uart_rx", SPI_MOSI: "spi_mosi", SPI_MISO: "spi_miso",
  SPI_SCK: "spi_sck", SPI_CS0: "spi_cs", SPI_CS1: "spi_cs", I2C_SCL: "i2c_scl", I2C_SDA: "i2c_sda",
};
const signalNames = {
  analog: "к АЦП", uart_tx: "от терминала", uart_rx: "к терминалу",
  spi_mosi: "данные к индикаторам", spi_miso: "ответ индикатора",
  spi_sck: "общие тактовые импульсы", spi_cs: "выбор одного индикатора",
  i2c_scl: "общие тактовые импульсы", i2c_sda: "общие данные в обе стороны",
};

export function node(tag, value = "") {
  const part = document.createElement(tag);
  part.textContent = value;
  return part;
}

function button(label, fn) {
  const control = node("button", label);
  control.type = "button";
  control.className = "button quiet";
  control.addEventListener("click", fn);
  return control;
}

export function connections(circuit, board, catalog) {
  const pins = new Map(board.map(name => [name, special[name] || "gpio"]));
  for (const module of circuit.modules) {
    for (const { name, role } of catalog.find(item => item.type === module.type).ports) {
      pins.set(`${module.id}.${name}`, role);
    }
  }
  return pins;
}

export function wireProblem(wires, roles, first, second) {
  if (!roles.has(first) || !roles.has(second)) return "Выберите два контакта.";
  if (first === second) return "Выберите другой контакт для второго конца.";
  if (wires.some(wire => wire.includes(first) && wire.includes(second))) return "Этот провод уже есть.";
  if (wires.length >= 256) return "На панели уже 256 проводов.";
  const a = roles.get(first), b = roles.get(second);
  if (!digital.has(a) || !digital.has(b)) {
    if (a !== b || Boolean(special[first]) === Boolean(special[second])) {
      return "Эти контакты передают разные сигналы. Сверьте названия линий.";
    }
    const [pin, terminal] = special[first] ? [first, second] : [second, first];
    if (wires.some(w => w.includes(terminal) || (["A0", "UART_RX", "UART_TX"].includes(pin) && w.includes(pin)))) {
      return "Один из контактов уже занят. Сначала снимите прежний провод.";
    }
    return "";
  }
  // Два источника могут оказаться на одной линии и через промежуточный контакт.
  const network = new Set([first, second]);
  for (const name of network) {
    for (const wire of wires) if (wire.includes(name)) wire.forEach(pin => network.add(pin));
  }
  const sources = [...network].filter(pin => roles.get(pin) === "source");
  return sources.length > 1 ? `Два источника на одной линии — ${sources.join(", ")}.` : "";
}

export function digitalPin(pin) {
  return /^P[0-7]$/.test(pin);
}

export function pinLabel(pin, role, snapshot, wired) {
  const gpio = role === "gpio";
  const direction = gpio ? snapshot ? snapshot.dir & (1 << Number(pin[1])) ? "выход" : "вход" : "ввод/вывод"
    : role === "source" ? "выход" : role === "sink" ? "вход" : signalNames[role] || "";
  const level = snapshot?.pins?.[pin];
  const value = !wired ? "разрыв" : level === null ? "конфликт" : level;
  return [direction, value].filter(x => x !== undefined && x !== "").join(" · ");
}

export function moduleInfo(module, snapshot) {
  const { type, id } = module;
  if (!snapshot) return "Ожидает запуска";
  const level = snapshot.modules[id];
  const value = snapshot.values[id];
  if (type === "led") {
    const average = snapshot.brightness?.[id];
    return (level ? "Горит" : "Погашен") +
      (snapshot.pwm?.enabled && average != null ? ` · яркость ${average}/255` : "");
  }
  if (type === "traffic") return ["Красный", "Жёлтый", "Зелёный"].filter((color, i) => level & (1 << i)).join(", ") || "Все погашены";
  if (type === "door") return value ? "Дверь открыта" : "Дверь закрыта";
  if (type === "button") return value ? "Нажата" : "Отпущена";
  if (type === "switch") return value ? "Включён" : "Выключен";
  if (type === "knob") return `${value}/1000 · АЦП ${snapshot.adc}`;
  if (type === "uart") return `Полученные байты — ${snapshot.uart?.sent.join(", ") || "нет"}`;
  return String(level ?? value ?? "Нет данных");
}

export class LabBoard {
  constructor(callbacks) {
    this.callbacks = callbacks;
    this.held = new Set();
    this.positions = new Map();
    this.cards = new Map();
    this.selected = null;
    this.enabled = false;
    field("add").addEventListener("click", () => this.addModule());
    field("undo").addEventListener("click", () => {
      if (this.enabled && this.undo.length) this.replace(this.undo.pop());
    });
    field("clear").addEventListener("click", () => this.edit(board => {
      board.modules = [];
      board.wires = [];
    }));
    field("cancel-wire").addEventListener("click", () => this.pick(null));
    field("more").addEventListener("change", () => this.draw());
    new ResizeObserver(() => this.drawWires()).observe(field("board"));
    window.addEventListener("blur", () => this.release());
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) this.release();
    });
  }

  load({ circuit, catalog, ports }) {
    this.catalog = catalog;
    this.ports = ports;
    this.undo = [];
    this.selected = null;
    this.held.clear();
    this.snapshot = null;
    field("module-type").replaceChildren(...catalog.map(item => new Option(item.title, item.type)));
    field("module-name").value = "";
    field("more").checked = false;
    field("more").parentElement.hidden = !ports.some(p => special[p]);
    this.replace(structuredClone(circuit), false);
  }

  replace(circuit, changed = true) {
    this.circuit = circuit;
    this.first = null;
    this.selected = circuit.wires.length ? 0 : null;
    this.roles = connections(circuit, this.ports, this.catalog);
    this.wired = new Set(circuit.wires.flat());
    this.draw();
    if (changed) this.callbacks.change();
  }

  edit(change) {
    if (!this.enabled) return;
    this.undo.push(this.circuit);
    if (this.undo.length > 32) this.undo.shift();
    const next = structuredClone(this.circuit);
    change(next);
    this.replace(next);
  }

  addModule() {
    const type = field("module-type").value;
    const ids = new Set([...this.ports, ...this.circuit.modules.map(item => item.id)]);
    let id = field("module-name").value.trim();
    if (!id) {
      let i = 1;
      while (ids.has(type + i)) i++;
      id = type + i;
    }
    if (!/^[\p{L}\p{N}_-]{1,48}$/u.test(id) || ids.has(id)) {
      return this.callbacks.error("Выберите свободное имя. Подойдут буквы, цифры, дефис и подчёркивание.");
    }
    if (this.circuit.modules.length >= 64) return this.callbacks.error("На панели уже 64 модуля.");
    this.edit(board => board.modules.push({ id, type, version: 1, params: {} }));
    field("module-name").value = "";
  }

  pick(name) {
    if (!this.enabled) return;
    if (!name || !this.first) {
      this.first = name;
      for (const [pin, el] of this.positions) el.setAttribute("aria-pressed", String(pin === name && Boolean(name)));
      this.prompt();
      return;
    }
    const reason = wireProblem(this.circuit.wires, this.roles, this.first, name);
    if (reason) return this.callbacks.error(reason);
    this.edit(board => board.wires.push([this.first, name]));
    this.inspect(this.circuit.wires.length - 1);
  }

  prompt() {
    field("cancel-wire").hidden = !this.first || !this.enabled;
    field("wire-instruction").textContent = !this.enabled ? "Чтобы изменить схему, остановите программу."
      : this.first ? `Начало провода — ${this.first}. Выберите второй контакт.`
        : "Нажмите два контакта по очереди, чтобы соединить их проводом.";
  }

  pin(name, short) {
    const control = button("", () => this.pick(name));
    control.dataset.pin = name;
    control.append(node("strong", short), node("small"));
    control.setAttribute("aria-pressed", String(name === this.first));
    this.positions.set(name, control);
    return control;
  }

  parameter(card, module, key, label, defaultValue, max = 1) {
    const caption = node("label", label + " ");
    const input = node("input");
    input.type = "number";
    input.dataset.param = key;
    input.min = "0";
    input.max = String(max);
    input.value = String(module.params?.[key] ?? defaultValue);
    input.addEventListener("change", () => {
      if (!input.value || !input.checkValidity()) {
        input.value = String(module.params?.[key] ?? defaultValue);
        return this.callbacks.error(`Допустимы целые числа от 0 до ${max}.`);
      }
      this.edit(board => {
        const m = board.modules.find(m => m.id === module.id);
        m.params = { ...m.params, [key]: Number(input.value) };
      });
    });
    caption.append(input);
    card.append(caption);
  }

  moduleCard(module) {
    const { id, type } = module;
    const definition = this.catalog.find(item => item.type === type);
    const card = node("section");
    card.dataset.module = id;
    card.dataset.type = type;
    const title = node("h4", `${definition.title} · ${id}`);
    const remove = button("Убрать", () => this.edit(board => {
      board.modules = board.modules.filter(m => m.id !== id);
      board.wires = board.wires.filter(pair => !pair.some(pin => pin.startsWith(id + ".")));
    }));
    remove.setAttribute("aria-label", `Убрать модуль ${id} и его провода`);
    const ports = node("div");
    for (const port of definition.ports) ports.append(this.pin(`${id}.${port.name}`, port.name));
    const state = node("div");
    const lights = node("div");
    lights.className = "lab-lights";
    lights.setAttribute("aria-hidden", "true");
    const count = type === "traffic" ? 3 : type === "led" ? 1 : 0;
    for (let i = 0; i < count; i++) lights.append(node("i"));
    const parameters = node("details");
    parameters.append(node("summary", "Параметры"));
    if (["button", "switch", "door"].includes(type)) {
      this.parameter(parameters, module, "active", "Активный уровень", type === "door" ? 0 : 1);
      this.parameter(parameters, module, "initial", "Стартовое состояние", 0);
    }
    if (type === "i2c") {
      this.parameter(parameters, module, "address", "Адрес", 64, 127);
      this.parameter(parameters, module, "initial", "Значение", 0, 255);
    }
    if (type === "knob") this.parameter(parameters, module, "initial", "Начальное положение", 0, 1000);
    parameters.hidden = parameters.childElementCount < 2;
    const controls = node("fieldset");
    controls.className = "lab-controls";
    controls.setAttribute("aria-label", `Ввод · ${id}`);
    if (type === "button") {
      const press = button("Удерживать", () => {});
      const down = () => {
        if (this.held.has(id)) return;
        this.held.add(id);
        this.callbacks.event({ [id]: 1 });
      };
      const up = () => this.release(id);
      press.addEventListener("pointerdown", event => {
        if (event.button !== 0) return;
        press.setPointerCapture(event.pointerId);
        down();
      });
      for (const event of ["pointerup", "pointercancel", "lostpointercapture", "blur"]) press.addEventListener(event, up);
      for (const event of ["keydown", "keyup"]) press.addEventListener(event, e => {
        if (e.key === " " || e.key === "Enter") {
          e.preventDefault();
          if (!e.repeat) (event === "keydown" ? down : up)();
        }
      });
      controls.append(press);
    }
    if (type === "door" || type === "switch") {
      controls.append(button(type === "door" ? "Открыть / закрыть" : "Переключить",
        () => this.callbacks.event({ [id]: this.snapshot?.values[id] ? 0 : 1 })));
    }
    if (type === "knob") {
      const slider = node("input");
      slider.type = "range";
      slider.max = "1000";
      slider.setAttribute("aria-label", `Положение ручки ${id}`);
      slider.addEventListener("change", () => this.callbacks.event({ [id]: Number(slider.value) }));
      controls.append(slider);
    }
    if (type === "uart" || type === "i2c") {
      const input = node("input");
      input.type = "number";
      input.min = "0";
      input.max = "255";
      input.value = type === "uart" ? "65" : String(module.params?.initial ?? 0);
      input.setAttribute("aria-label", `Байт для ${id}`);
      controls.append(input, button(type === "uart" ? "Отправить" : "Задать", () => {
        if (input.value && input.reportValidity()) this.callbacks.event({ [id]: Number(input.value) });
      }));
    }
    controls.hidden = !controls.childElementCount;
    const meter = node("meter");
    meter.max = 255;
    meter.setAttribute("aria-label", `Средняя яркость ${id}`);
    meter.hidden = true;
    card.append(title, ports, lights, state, meter, controls, parameters, remove);
    this.cards.set(id, { module, card, state, lights, meter, remove, controls, parameters });
    return card;
  }

  release(id) {
    const released = id ? [id].filter(key => this.held.has(key)) : [...this.held];
    released.forEach(key => this.held.delete(key));
    if (released.length) this.callbacks.event(Object.fromEntries(released.map(k => [k, 0])));
  }

  draw() {
    this.positions.clear();
    this.cards.clear();
    const roles = new Set([...this.roles].filter(([pin]) => pin.includes(".")).map(([,role]) => role));
    const relevant = pin => !digitalPin(pin) && (roles.has(special[pin]) || this.wired.has(pin));
    const pins = this.ports.filter(pin => field("more").checked || digitalPin(pin) || relevant(pin));
    pins.sort((a, b) => Number(relevant(b)) - Number(relevant(a)));
    field("ports").replaceChildren(...pins.map(pin => this.pin(pin, pin)));
    field("modules").replaceChildren(...this.circuit.modules.map(module => this.moduleCard(module)));
    if (!this.cards.size) field("modules").append(node("p", "Выберите модуль и нажмите «Добавить»."));
    field("wires").replaceChildren(...this.circuit.wires.map(([a, b], i) => {
      const tr = node("tr");
      const title = node("th");
      title.scope = "row";
      title.append(button(`${a} — ${b}`, () => this.inspect(i)));
      const action = node("td");
      const remove = button("Снять", () => this.edit(board => board.wires.splice(i, 1)));
      remove.setAttribute("aria-label", `Снять провод ${a} — ${b}`);
      action.append(remove);
      tr.append(title, node("td"), action);
      return tr;
    }));
    field("wire-table").hidden = !this.circuit.wires.length;
    this.update(this.snapshot, this.enabled, this.active);
  }

  inspect(index) {
    this.selected = index;
    this.callbacks.inspect(this.circuit.wires[index]);
  }

  update(snapshot, editable, active) {
    this.active = active;
    this.enabled = editable;
    this.snapshot = snapshot;
    this.prompt();
    field("tools").disabled = !editable;
    field("undo").disabled = !this.undo.length;
    for (const [pin, el] of this.positions) {
      el.disabled = !editable;
      const label = pinLabel(pin, this.roles.get(pin), snapshot, this.wired.has(pin));
      el.lastElementChild.textContent = label;
      el.setAttribute("aria-label", `${pin} ${label}`);
      el.dataset.level = snapshot?.pins[pin] ?? "";
      el.classList.toggle("selected", Boolean(this.circuit.wires[this.selected]?.includes(pin)));
    }
    for (const [id, info] of this.cards) {
      info.controls.disabled = !active;
      info.remove.disabled = !editable;
      info.parameters.querySelectorAll("input").forEach(input => { input.disabled = !editable; });
      info.state.textContent = moduleInfo(info.module, snapshot);
      info.meter.hidden = !snapshot?.pwm?.enabled || info.module.type !== "led";
      if (!info.meter.hidden) info.meter.value = snapshot.brightness[id] ?? 0;
      const slider = info.controls.querySelector("input[type=range]");
      if (slider && document.activeElement !== slider) slider.value = snapshot?.values[id] ?? info.module.params?.initial ?? 0;
      for (const [i, lamp] of [...info.lights.children].entries()) {
        lamp.classList.toggle("lit", Boolean(snapshot?.modules[id] & (1 << i)));
      }
    }
    for (const [i, row] of [...field("wires").rows].entries()) {
      const [a, b] = this.circuit.wires[i];
      row.setAttribute("aria-current", String(i === this.selected));
      row.cells[1].textContent = [a, b].map(pin => pin + " " + pinLabel(pin, this.roles.get(pin), snapshot, true)).join(" · ");
      row.cells[2].firstChild.disabled = !editable;
    }
    this.drawWires();
  }

  drawWires() {
    if (!this.circuit || !field("board").clientWidth) return;
    const root = field("board").getBoundingClientRect();
    const point = name => {
      const el = this.positions.get(name).getBoundingClientRect();
      return [name.includes(".") ? el.left - root.left : el.right - root.left, el.top + el.height/2 - root.top];
    };
    const paths = this.circuit.wires.map(([a, b], i) => {
      const [x, y] = point(a), [u, v] = point(b);
      const mid = Math.abs(x-u) < 10 ? x + (a.includes(".") ? -26 : 26) : (x+u)/2;
      const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      path.setAttribute("d", `M ${x} ${y} C ${mid} ${y}, ${mid} ${v}, ${u} ${v}`);
      path.classList.toggle("selected", i === this.selected);
      path.classList.toggle("high", Boolean(this.snapshot?.pins[a]));
      path.classList.toggle("conflict", this.snapshot?.pins[a] === null);
      return path;
    });
    field("lines").replaceChildren(...paths);
  }
}
