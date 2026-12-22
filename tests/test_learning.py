import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from urllib.error import HTTPError
import base64
from pathlib import Path

import pytest

from vcomputer import cli
from vcomputer.checking import check_task
from vcomputer.learning import LearningError, LearningService, LearningWorkspace, RunSession
from vcomputer.machine import _InspectorTrace
from vcomputer.memmap import (
    FRAME_COUNTER, KEY_STATE, MEM_SIZE, MODE_GFX, PALETTE, PAGES, SND_CH,
    VID_HEIGHT, VID_MODE, VID_SHOW, VID_WIDTH,
)
from vcomputer.memory import wr16, wr32
from vcomputer.keyboard import KEY_SPACE


def new_pc(tmp_path):
    root = tmp_path / "учебная папка"
    assert cli.main(["init", str(root)]) == 0
    return root


def test_catalog_and_route_share_units(tmp_path):
    workspace = LearningWorkspace(tmp_path / "course")
    junior = workspace.list_units("junior")
    adult = workspace.list_units("adult")
    assert len(junior) == 29
    assert [u["id"] for u in junior] == [u["id"] for u in adult]
    assert junior[0]["id"] == "python_01_start"
    assert junior[22]["id"] == "lesson_17_project"
    assert junior[-1]["id"] == "lab_06_vm"


def test_project_copy_keeps_user_file_and_creates_computer(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    folder, created = workspace.create_project("python_01_start", "junior")
    assert created and (folder / "main.py").is_file()
    assert (folder / "vcomputer.toml").is_file()
    assert (folder / "disk").is_dir()
    (folder / "main.py").write_text("print('мой код')\n", encoding="utf-8")
    same, created = workspace.create_project("python_01_start", "junior")
    assert not created and same == folder
    assert "мой код" in (same / "main.py").read_text(encoding="utf-8")


def test_new_attempt_preserves_previous_work(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    first, _ = workspace.create_project("python_01_start", "junior")
    (first / "main.py").write_text("print('first')\n", encoding="utf-8")
    second, created = workspace.create_project("python_01_start", "junior", fresh=True)
    assert created and first != second
    assert "first" in (first / "main.py").read_text(encoding="utf-8")
    assert "Измени" in (second / "main.py").read_text(encoding="utf-8")


def test_progress_round_trip_and_award(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    workspace.set_track("adult")
    workspace.record_check("lesson_04_pixel", {"passed": True})
    reloaded = LearningWorkspace(tmp_path / "learn")
    progress = reloaded.load_progress()
    assert progress["track"] == "adult"
    assert "lesson_04_pixel" in progress["completed"]
    assert "pixel_artist" in progress["achievements"]
    assert "lesson_04_pixel" not in progress["mastered"]


def test_current_unit_and_viewed_state_survive_reload(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    workspace.unit_view("lesson_02_symbols", "adult")
    progress = LearningWorkspace(tmp_path / "learn").load_progress()
    assert progress["track"] == "adult"
    assert progress["current_unit"] == "lesson_02_symbols"
    assert "lesson_02_symbols" in progress["viewed"]


def test_hints_reveal_in_order_and_survive_reload(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    view = workspace.unit_view("python_03_conditions", "junior")
    assert len(view["hints"]) == 3
    assert "Подсказки" not in view["content_html"]
    first = workspace.record_hint("python_03_conditions", "junior")
    assert first["index"] == 1 and first["text"]
    reloaded = LearningWorkspace(tmp_path / "learn").unit_view("python_03_conditions", "junior")
    assert reloaded["hints_used"] == 1
    assert len(reloaded["hints"]) == 3


def test_unit_view_explains_first_edit_and_where_output_appears(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    unit = workspace.unit_view("python_01_start", "junior")
    assert unit["category"] == "python"
    assert unit["first_step"].startswith("Выполните это задание в редакторе main.py")
    assert "«Привет, Виртуальный компьютер!»" in unit["first_step"]
    assert "**" not in unit["first_step"]
    assert unit["result_location"] and "print()" in unit["result_location"]
    lab = workspace.unit_view("lab_01_line", "adult")
    assert lab["category"] == "lab"
    project = workspace.unit_view("lesson_17_project", "adult")
    assert project["category"] == "project"


def test_file_change_after_successful_check_is_visible(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    folder, _ = workspace.create_project("lesson_04_pixel", "junior")
    script = folder / "main.py"
    workspace.record_check("lesson_04_pixel", {"passed": True}, "junior", script)
    unit = lambda: next(item for item in workspace.list_units("junior") if item["id"] == "lesson_04_pixel")
    assert not unit()["changed_after_check"]
    script.write_text("# changed after passing\n", encoding="utf-8")
    assert unit()["changed_after_check"]


def test_run_session_captures_output_and_survives_status_poll(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    folder, _ = workspace.create_project("python_01_start", "junior")
    (folder / "main.py").write_text('print("saved program output")\n', encoding="utf-8")
    session = RunSession()
    session.start(folder)
    for _ in range(100):
        status = session.status()
        if not status["running"]:
            break
        import time
        time.sleep(0.05)
    assert not status["running"]
    assert "saved program output" in status["output"]
    assert status["returncode"] == 0


def test_run_session_accepts_input_and_ignores_exit_override(tmp_path, monkeypatch):
    workspace = LearningWorkspace(tmp_path / "learn")
    folder, _ = workspace.create_project("python_01_start", "junior")
    (folder / "main.py").write_text(
        "import os\n"
        "print('exit override:', os.getenv('VCOMPUTER_EXIT', 'unset'), flush=True)\n"
        "name = input('Name? ')\n"
        "print('Hello', name, flush=True)\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("VCOMPUTER_EXIT", "1")
    session = RunSession()
    try:
        session.start(folder)
        for _ in range(100):
            status = session.status()
            if "Name?" in status["output"] or not status["running"]:
                break
            time.sleep(0.05)
        assert status["running"]
        assert "exit override: unset" in status["output"]
        session.send_input("Ada")
        for _ in range(100):
            status = session.status()
            if not status["running"]:
                break
            time.sleep(0.05)
        assert not status["running"]
        assert "Hello Ada" in status["output"]
    finally:
        session.stop()


def test_run_session_enables_inspector_only_when_requested(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    folder, _ = workspace.create_project("python_01_start", "junior")
    script = folder / "main.py"
    script.write_text(
        "import os\n"
        "print(os.getenv('VCOMPUTER_INSPECTOR_PATH', ''))\n"
        "print(os.getenv('VCOMPUTER_INSPECTOR_RUN_ID', ''))\n"
        "print(os.getenv('VCOMPUTER_INSPECTOR_SCRIPT', ''))\n",
        encoding="utf-8",
    )
    session = RunSession(tmp_path / "learn" / ".vcomputer" / "inspector.json")

    session.start(folder)
    for _ in range(100):
        status = session.status()
        if not status["running"]:
            break
        import time
        time.sleep(0.05)
    assert not status["running"]
    assert status["output"].splitlines()[:3] == ["", "", ""]

    session.start(folder, inspector=True)
    for _ in range(100):
        status = session.status()
        if not status["running"]:
            break
        import time
        time.sleep(0.05)
    assert not status["running"]
    trace_path, run_id, script_path = status["output"].splitlines()[:3]
    assert Path(trace_path) == session.trace_path
    assert run_id
    assert Path(script_path) == script.resolve()


def test_run_session_stops_child_process(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    folder, _ = workspace.create_project("python_01_start", "junior")
    (folder / "main.py").write_text("import time\nwhile True: time.sleep(0.1)\n", encoding="utf-8")
    session = RunSession()
    session.start(folder)
    assert session.stop()
    assert not session.status()["running"]
    assert session.status()["stopped_by_user"]


def test_progress_restores_backup_after_invalid_json(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    workspace.set_track("adult")
    workspace.set_track("junior")
    workspace.progress_path.write_text("{broken", encoding="utf-8")
    assert workspace.load_progress()["track"] == "adult"
    assert json.loads(workspace.progress_path.read_text(encoding="utf-8"))["track"] == "adult"


def test_check_reads_direct_pixel_memory_write(tmp_path):
    root = new_pc(tmp_path)
    script = root / "main.py"
    script.write_text(
        "import vcomputer as vc\n"
        "vc.set_mode(vc.MODE_GFX)\n"
        "vc.mem[vc.VIDEO0 + 10 * vc.width() + 10] = vc.GREEN\n",
        encoding="utf-8",
    )
    result = check_task("lesson_04_pixel", script, root, timeout=10)
    assert result["passed"], result
    assert result["code"] == 0


def test_check_rejects_wrong_pixel(tmp_path):
    root = new_pc(tmp_path)
    script = root / "main.py"
    script.write_text(
        "import vcomputer as vc\n"
        "vc.set_mode(vc.MODE_GFX)\n"
        "vc.poke(vc.VIDEO0 + 10 * vc.width() + 10, vc.RED)\n",
        encoding="utf-8",
    )
    result = check_task("lesson_04_pixel", script, root, timeout=10)
    assert not result["passed"]
    assert result["code"] == 1
    assert "цвет" in result["details"]


def test_sprite_check_returns_structured_diagnostics(tmp_path):
    root = new_pc(tmp_path)
    script = root / "main.py"
    script.write_text(
        "import vcomputer as vc\n"
        "vc.set_mode(vc.MODE_GFX)\n"
        "for x, y in [(21, 20), (20, 21), (21, 21), (22, 21), (20, 20), (22, 20), (21, 22)]:\n"
        "    vc.poke(vc.VIDEO0 + y * vc.width() + x, 1)\n",
        encoding="utf-8",
    )
    result = check_task("lesson_08_sprite", script, root, timeout=10)
    assert not result["passed"]
    assert result["total_mismatches"] == 7
    assert len(result["diagnostics"]) == 7
    assert result["diagnostics"][0] == {
        "group": "Цветные точки спрайта", "location": "(21, 20)",
        "expected": "цвет 11", "actual": "цвет 1",
    }
    assert any(item["group"] == "Прозрачный фон" for item in result["diagnostics"])


def test_check_runner_captures_python_output(tmp_path):
    root = new_pc(tmp_path)
    script = root / "main.py"
    script.write_text('print("Привет, Виртуальный компьютер!")\n', encoding="utf-8")
    result = check_task("python_01_greeting", script, root, timeout=10)
    assert result["passed"], result


@pytest.mark.parametrize("unit,unfinished,solution", [
    ("python_01_start", 'print("Привет! Измени это сообщение.")\n',
     'print("Привет, Виртуальный компьютер!")\n'),
    ("python_02_values", "price = 5\ncount = 4\ntotal = price * count\nprint(total)\n",
     "price = 6\ncount = 4\ntotal = price * count\nprint(total)\n"),
    ("python_03_conditions", 'answer=input("?")\nif answer=="да": print("Продолжаем")\nelse: print("Попробуй ещё раз")\n',
     'answer=input("?")\nif answer=="да": print("Продолжаем")\nelif answer=="может быть": print("Выбрали неопределённый ответ")\nelse: print("Попробуй ещё раз")\n'),
    ("python_04_loops", 'for step in range(5): print("Шаг", step)\n',
     'for step in range(8): print("Шаг", step)\n'),
    ("python_05_functions", 'def greet(name): print("Привет,", name)\ngreet("Мир")\n',
     'def double(number): return number * 2\nprint(double(12))\n'),
    ("python_06_lists", 'items=["ключ", "карта", "фонарик"]\nfor item in items: print(item)\n',
     'items=["ключ", "карта", "фонарик", "компас"]\nfor item in items: print(item)\n'),
])
def test_intro_checks_reject_starter_and_accept_solution(tmp_path, unit, unfinished, solution):
    workspace = LearningWorkspace(tmp_path / "learn")
    folder, _ = workspace.create_project(unit, "adult")
    script = folder / "main.py"
    script.write_text(unfinished, encoding="utf-8")
    task = workspace.units[unit]["task"]
    rejected = check_task(task, script, folder, timeout=10)
    assert not rejected["passed"], (unit, rejected)
    script.write_text(solution, encoding="utf-8")
    accepted = check_task(task, script, folder, timeout=10)
    assert accepted["passed"], (unit, accepted)


def test_memory_and_frame_checks_accept_direct_api_writes(tmp_path):
    root = new_pc(tmp_path)
    script = root / "main.py"
    script.write_text(
        "import vcomputer as vc\n"
        "vc.put_char(0, 0, 'Ж', vc.GREEN)\n",
        encoding="utf-8",
    )
    result = check_task("lesson_01_symbol", script, root, timeout=10)
    assert result["passed"], result
    script.write_text(
        "import vcomputer as vc\n"
        "for x in range(2, 14):\n"
        "    vc.put_char(x, 2, '─')\n"
        "    vc.put_char(x, 6, '─')\n"
        "for y in range(3, 6):\n"
        "    vc.put_char(2, y, '│')\n"
        "    vc.put_char(13, y, '│')\n"
        "for x, y, ch in [(2,2,'┌'),(13,2,'┐'),(2,6,'└'),(13,6,'┘')]:\n"
        "    vc.put_char(x, y, ch)\n",
        encoding="utf-8",
    )
    result = check_task("lesson_02_frame", script, root, timeout=10)
    assert result["passed"], result


@pytest.mark.parametrize("unit,code", [
    ("lesson_05_palette", "import vcomputer as vc\nvc.set_color(12, 20, 180, 240)\n"),
    ("lesson_06_functions", "def pixel_address(x, y, width):\n    return y * width + x\n"),
    ("lesson_07_shapes", "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\nvc.gfx.line(10, 10, 14, 12, vc.RED)\n"),
    ("lesson_08_sprites", "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\nvc.gfx.sprite(20, 20, ['.#.', '###', '#.#'], {'#': vc.GREEN})\n"),
    ("lesson_09_animation", "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\nfor frame in range(60):\n    vc.gfx.clear(vc.BLACK)\n    vc.gfx.pixel(10 + frame, 20, vc.YELLOW)\n    vc.vsync()\n"),
    ("lesson_10_pages", "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\nvc.gfx.pixel(20, 20, vc.RED)\nvc.flip()\nvc.gfx.pixel(20, 20, vc.BLUE)\nvc.flip()\n"),
    ("lesson_11_keyboard", "import vcomputer as vc\nevent = vc.read_key()\nif event and event[0] == vc.KEY_SPACE and event[1]:\n    vc.write('Прыжок!')\n"),
    ("lesson_12_mouse", "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\nif vc.mouse_down(vc.BTN_LEFT) and vc.mouse_inside():\n    x, y = vc.mouse_pos()\n    vc.gfx.pixel(x, y, vc.BLUE)\n"),
    ("lesson_13_sound", "import vcomputer as vc\nvc.tone(0, 660, 200, wave=vc.SINE)\n"),
    ("lesson_14_game", "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\nvc.gfx.fill_rect(20, 20, 1, 1, vc.GREEN)\nvc.gfx.fill_rect(19, 20, 1, 1, vc.GREEN)\nvc.gfx.fill_rect(18, 20, 1, 1, vc.GREEN)\nvc.gfx.fill_rect(50, 30, 1, 1, vc.RED)\n"),
    ("lesson_15_font", "import vcomputer as vc\nvc.mem[vc.FONT8 + ord('A') * 8] = 0x7C\n"),
    ("lesson_16_files", "import vcomputer as vc\nvc.disk.save_text('record.txt', 'рекорд=120')\n"),
    ("lesson_17_project", "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\nvc.gfx.pixel(10, 10, vc.GREEN)\nwhile True: vc.vsync()\n"),
    ("lab_01_line", "def bresenham_line(x0, y0, x1, y1):\n    dx=abs(x1-x0); sx=1 if x0<x1 else -1\n    dy=-abs(y1-y0); sy=1 if y0<y1 else -1\n    err=dx+dy; points=[]\n    while True:\n        points.append([x0,y0])\n        if x0==x1 and y0==y1: break\n        twice=2*err\n        if twice>=dy: err+=dy; x0+=sx\n        if twice<=dx: err+=dx; y0+=sy\n    return points\n"),
    ("lab_02_ring_buffer", "class RingBuffer:\n    def __init__(self, capacity): self.data=[None]*capacity; self.head=0; self.size=0\n    def push(self, value):\n        if self.size==len(self.data): return False\n        self.data[(self.head+self.size)%len(self.data)]=value; self.size+=1; return True\n    def pop(self):\n        if not self.size: return None\n        value=self.data[self.head]; self.head=(self.head+1)%len(self.data); self.size-=1; return value\ndef ring_trace(values, capacity):\n    q=RingBuffer(capacity); accepted=[q.push(v) for v in values[:capacity]]\n    overflow=q.push(values[capacity]) if len(values)>capacity else None\n    first=q.pop()\n    if len(values)>capacity: accepted.extend([overflow,q.push(values[capacity])])\n    rest=[q.pop() for _ in range(capacity)]\n    drained=[first]+[v for v in rest if v is not None]\n    return [accepted, drained, q.pop() is None]\n"),
    ("lab_03_rle", "def encode_runs(values):\n    out=[]\n    for value in values:\n        if out and out[-1]==value: out[-2]+=1\n        else: out.extend([1,value])\n    return out\ndef decode_runs(encoded):\n    out=[]\n    for i in range(0,len(encoded),2): out.extend([encoded[i+1]]*encoded[i])\n    return out\ndef round_trip(values):\n    encoded=encode_runs(values)\n    return [encoded, decode_runs(encoded)]\n"),
    ("lab_04_time_step", "def distance_after_frames(speed, frames, fps):\n    return speed * frames / fps\n"),
    ("lab_05_pcm", "import math\ndef make_samples(frequency, sample_rate, count):\n    return [round(127*math.sin(2*math.pi*frequency*i/sample_rate)) for i in range(count)]\n"),
    ("lab_06_vm", "def run(program, memory):\n    memory=list(memory); acc=0; pc=0; halted=False\n    for _ in range(100):\n        if not 0<=pc<len(program): break\n        instruction=program[pc]; op=instruction[0]; args=instruction[1:]; pc+=1\n        if op=='LOAD': acc=memory[args[0]]\n        elif op=='STORE': memory[args[0]]=acc\n        elif op=='ADD': acc+=memory[args[0]]\n        elif op=='JMP': pc=args[0]\n        elif op=='JZ' and acc==0: pc=args[0]\n        elif op=='HALT': halted=True; break\n    return {'acc':acc,'memory':memory,'pc':pc,'halted':halted}\n"),
])
def test_advanced_course_task_examples_pass(tmp_path, unit, code):
    workspace = LearningWorkspace(tmp_path / "learn")
    folder, _ = workspace.create_project(unit, "adult")
    script = folder / "main.py"
    script.write_text(code, encoding="utf-8")
    if unit == "lesson_17_project":
        (folder / "project.md").write_text(
            "# Моя игра\n## Как играть\nУправляй героем.\n"
            "## Что происходит в памяти\nПиксель меняет байт.\n"
            "## Моё изменение\nДобавил цветную точку.\n",
            encoding="utf-8",
        )
    result = check_task(workspace.units[unit]["task"], script, folder, timeout=15)
    assert result["passed"], (unit, result)


def test_project_review_rejects_empty_self_review_sections(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    folder, _ = workspace.create_project("lesson_17_project", "adult")
    (folder / "main.py").write_text(
        "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\nvc.gfx.pixel(10, 10, vc.GREEN)\n",
        encoding="utf-8",
    )
    (folder / "project.md").write_text(
        "## Как играть\n\n## Что происходит в памяти\n\n## Моё изменение\n",
        encoding="utf-8",
    )
    result = check_task("lesson_17_project", folder / "main.py", folder, timeout=15)
    assert not result["passed"]
    assert "предложения" in result["details"]


def test_project_review_requires_visible_screen_output(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    folder, _ = workspace.create_project("lesson_17_project", "adult")
    (folder / "main.py").write_text(
        "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\nvc.gfx.clear(vc.BLACK)\nvc.vsync()\n",
        encoding="utf-8",
    )
    (folder / "project.md").write_text(
        "## Как играть\nУправляй героем и доберись до выхода.\n"
        "## Что происходит в памяти\nКоординаты героя задают пиксель на экране.\n"
        "## Моё изменение\nДобавил новый выход и изменил правила победы.\n",
        encoding="utf-8",
    )
    result = check_task("lesson_17_project", folder / "main.py", folder, timeout=15)
    assert not result["passed"]
    assert "видимый текст или цветной пиксель" in result["details"]


def test_console_check_replays_keyboard_input(tmp_path):
    root = new_pc(tmp_path)
    script = root / "main.py"
    script.write_text(
        "import random\n"
        "import vcomputer as vc\n"
        "secret = random.randint(1, 100)\n"
        "while True:\n"
        "    guess = int(vc.read_line('Число: '))\n"
        "    if guess == secret:\n"
        "        vc.write('Попыток: 1')\n"
        "        break\n",
        encoding="utf-8",
    )
    result = check_task("lesson_03_guess", script, root, timeout=10)
    assert result["passed"], result


def test_check_returns_timeout_code_for_non_yielding_program(tmp_path):
    root = new_pc(tmp_path)
    script = root / "main.py"
    script.write_text("while True:\n    pass\n", encoding="utf-8")
    result = check_task("lesson_04_pixel", script, root, timeout=0.2)
    assert result["code"] == 3


def test_check_requires_project_local_script(tmp_path):
    root = new_pc(tmp_path)
    outside = tmp_path / "outside.py"
    outside.write_text("print('x')", encoding="utf-8")
    with pytest.raises(LearningError, match="внутри папки проекта"):
        check_task("python_01_greeting", outside, root)


def test_learning_http_api_uses_token_and_origin(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    service = LearningService(workspace)
    server = __import__("http.server").server.ThreadingHTTPServer(("127.0.0.1", 0), service.handler())
    host, port = server.server_address
    server.expected_host = f"127.0.0.1:{port}"
    server.origin = f"http://{server.expected_host}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = server.origin + "/"
        with urllib.request.urlopen(url) as response:
            page = response.read().decode("utf-8")
        assert service.token in page
        req = urllib.request.Request(server.origin + "/api/catalog?track=junior",
                                     headers={"X-VC-Token": service.token})
        with urllib.request.urlopen(req) as response:
            data = json.loads(response.read().decode("utf-8"))
        assert len(data["units"]) == 29
        post = urllib.request.Request(server.origin + "/api/track", data=b'{"track":"adult"}',
                                      headers={"X-VC-Token": service.token,
                                               "Origin": server.origin,
                                               "Content-Type": "application/json"})
        with urllib.request.urlopen(post) as response:
            assert json.loads(response.read().decode("utf-8"))["track"] == "adult"
        create_learning = urllib.request.Request(
            server.origin + "/api/workspace",
            data=b'{"id":"python_01_start","track":"adult"}',
            headers={"X-VC-Token": service.token, "Origin": server.origin,
                     "Content-Type": "application/json"})
        with urllib.request.urlopen(create_learning) as response:
            work = json.loads(response.read().decode("utf-8"))
        script = Path(work["script"])
        read_code = urllib.request.Request(
            server.origin + "/api/code?id=python_01_start&track=adult",
            headers={"X-VC-Token": service.token})
        with urllib.request.urlopen(read_code) as response:
            code_data = json.loads(response.read().decode("utf-8"))
        assert code_data["script"] == str(script)
        assert "print(" in code_data["content"] and code_data["sha256"]
        save_body = json.dumps({
            "id": "python_01_start", "track": "adult", "content": "print('saved')\n",
            "expected_sha256": code_data["sha256"],
        }).encode("utf-8")
        save_code = urllib.request.Request(server.origin + "/api/code/save", data=save_body,
                                           headers={"X-VC-Token": service.token, "Origin": server.origin,
                                                    "Content-Type": "application/json"})
        with urllib.request.urlopen(save_code) as response:
            saved_code = json.loads(response.read().decode("utf-8"))
        assert not saved_code["conflict"] and saved_code["sha256"]
        script.write_text("print('external edit')\n", encoding="utf-8")
        stale_save = urllib.request.Request(server.origin + "/api/code/save", data=save_body,
                                            headers={"X-VC-Token": service.token, "Origin": server.origin,
                                                     "Content-Type": "application/json"})
        with pytest.raises(HTTPError) as error:
            urllib.request.urlopen(stale_save)
        assert error.value.code == 409
        conflict = json.loads(error.value.read().decode("utf-8"))
        assert conflict["conflict"]
        assert conflict["current_content"].replace("\r\n", "\n") == "print('external edit')\n"
        assert script.read_text(encoding="utf-8") == "print('external edit')\n"
        script.write_text('print("Привет, Виртуальный компьютер!")\n', encoding="utf-8")
        check_body = json.dumps({"id": "python_01_start", "track": "adult"}).encode("utf-8")
        check_headers = {"X-VC-Token": service.token, "Origin": server.origin,
                         "Content-Type": "application/json"}
        practice_check = urllib.request.Request(server.origin + "/api/check", data=check_body,
                                               headers=check_headers)
        with urllib.request.urlopen(practice_check) as response:
            assert json.loads(response.read().decode("utf-8"))["task_id"] == "python_01_greeting"
        script.write_text('print("Сегодня я написал свою программу!")\n', encoding="utf-8")
        transfer_check = urllib.request.Request(server.origin + "/api/check", data=check_body,
                                                headers=check_headers)
        with urllib.request.urlopen(transfer_check) as response:
            assert json.loads(response.read().decode("utf-8"))["task_id"] == "python_01_greeting_transfer"
        assert "python_01_start" in service.workspace.load_progress()["mastered"]
        create = urllib.request.Request(server.origin + "/api/portfolio/create",
                                        data=json.dumps({"title": "Локальная игра", "description": "Тест"}).encode("utf-8"),
                                        headers={"X-VC-Token": service.token, "Origin": server.origin,
                                                 "Content-Type": "application/json"})
        with urllib.request.urlopen(create) as response:
            project = json.loads(response.read().decode("utf-8"))
        listed = urllib.request.Request(server.origin + "/api/portfolio", headers={"X-VC-Token": service.token})
        with urllib.request.urlopen(listed) as response:
            assert json.loads(response.read().decode("utf-8"))["projects"][0]["id"] == project["id"]
        samples = urllib.request.Request(server.origin + "/api/portfolio/samples",
                                         headers={"X-VC-Token": service.token})
        with urllib.request.urlopen(samples) as response:
            assert {item["id"] for item in json.loads(response.read().decode("utf-8"))["samples"]} == {
                "snake", "ball", "paint"}
        sample_import = urllib.request.Request(server.origin + "/api/portfolio/sample",
                                               data=b'{"id":"snake"}',
                                               headers={"X-VC-Token": service.token,
                                                        "Origin": server.origin,
                                                        "Content-Type": "application/json"})
        with urllib.request.urlopen(sample_import) as response:
            sample_project = json.loads(response.read().decode("utf-8"))
        sample_folder = service.workspace.portfolio.folder(sample_project["id"])
        assert (sample_folder / "LICENSE").is_file()
        assert (sample_folder / "main.py").is_file()
        service.run_session.trace_run_id = "test-run"
        service.run_session.trace_path.write_text(json.dumps({
            "version": 1, "run_id": "test-run", "script": str(tmp_path / "main.py"),
            "snapshots": [{"frame": 2}, {"frame": 8}],
        }), encoding="utf-8")
        inspector = urllib.request.Request(server.origin + "/api/inspector?after=2",
                                           headers={"X-VC-Token": service.token})
        with urllib.request.urlopen(inspector) as response:
            assert [item["frame"] for item in json.loads(response.read().decode("utf-8"))["snapshots"]] == [8]
        shutdown = urllib.request.Request(
            server.origin + "/api/session/shutdown", data=b"{}",
            headers={"X-VC-Token": service.token, "Origin": server.origin,
                     "Content-Type": "application/json"})
        with urllib.request.urlopen(shutdown) as response:
            assert json.loads(response.read().decode("utf-8"))["stopping"] is True
        thread.join(timeout=2)
        assert not thread.is_alive()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_workspace_folder_endpoint_opens_only_the_current_workspace(tmp_path, monkeypatch):
    workspace = LearningWorkspace(tmp_path / "учебная папка")
    service = LearningService(workspace)
    opened = []
    monkeypatch.setattr("vcomputer.learning._open_workspace_folder", lambda folder: opened.append(Path(folder)))
    server = __import__("http.server").server.ThreadingHTTPServer(("127.0.0.1", 0), service.handler())
    _, port = server.server_address
    server.expected_host = f"127.0.0.1:{port}"
    server.origin = f"http://{server.expected_host}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        progress = urllib.request.Request(server.origin + "/api/progress",
                                         headers={"X-VC-Token": service.token})
        with urllib.request.urlopen(progress) as response:
            data = json.loads(response.read().decode("utf-8"))
        assert data["workspace_path"] == str(workspace.root)

        body = json.dumps({"path": str(tmp_path.parent)}).encode("utf-8")
        headers = {"X-VC-Token": service.token, "Origin": server.origin,
                   "Content-Type": "application/json"}
        request = urllib.request.Request(server.origin + "/api/workspace/open", data=body, headers=headers)
        with urllib.request.urlopen(request) as response:
            result = json.loads(response.read().decode("utf-8"))
        assert result["path"] == str(workspace.root)
        assert opened == [workspace.root]

        unauthorized = urllib.request.Request(
            server.origin + "/api/workspace/open", data=body,
            headers={"Origin": server.origin, "Content-Type": "application/json"})
        with pytest.raises(HTTPError) as error:
            urllib.request.urlopen(unauthorized)
        assert error.value.code == 403
        assert opened == [workspace.root]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_inspector_trace_captures_visible_memory_and_stays_bounded(tmp_path):
    data = bytearray(MEM_SIZE)
    data[VID_MODE] = MODE_GFX
    wr16(data, VID_WIDTH, 160)
    wr16(data, VID_HEIGHT, 120)
    data[VID_SHOW] = 0
    data[PAGES[0] + 20 * 160 + 10] = 9
    data[PALETTE + 9 * 3:PALETTE + 9 * 3 + 3] = bytes((20, 180, 240))
    data[KEY_STATE + KEY_SPACE] = 1
    wr16(data, SND_CH, 660)
    data[SND_CH + 3] = 3
    wr16(data, SND_CH + 6, 200)
    wr32(data, FRAME_COUNTER, 6)
    trace = _InspectorTrace(tmp_path / "inspector.json")
    machine = type("TestMachine", (), {"data": data})()
    for frame in range(20):
        wr32(data, FRAME_COUNTER, frame)
        trace.capture(machine)
    payload = json.loads((tmp_path / "inspector.json").read_text(encoding="utf-8"))
    assert len(payload["snapshots"]) == trace.MAX_FRAMES
    assert (tmp_path / "inspector.json").stat().st_size <= trace.MAX_BYTES
    latest = payload["snapshots"][-1]
    pixels = base64.b64decode(latest["pixels"])
    assert pixels[20 * 160 + 10] == 9
    assert base64.b64decode(latest["palette"])[27:30] == bytes((20, 180, 240))
    assert base64.b64decode(latest["keys"])[KEY_SPACE] == 1
    assert base64.b64decode(latest["sound"])[0:2] == bytes((148, 2))
