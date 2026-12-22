import pytest

from vcomputer.checking import check_task
from vcomputer.learning import LearningWorkspace


TRANSFER_SOLUTIONS = {
    "python_01_start": 'print("Сегодня я написал свою программу!")\n',
    "python_02_values": "price = 6\ncount = 7\ntotal = price * count\n",
    "python_03_conditions": 'answer = input()\nif answer == "да":\n    print("Запускаем игру")\n',
    "python_04_loops": 'for step in range(3, 6):\n    print("Шаг", step)\n',
    "python_05_functions": "def triple(number):\n    return number * 3\n",
    "python_06_lists": 'items = ["ключ", "фонарь"]\nfor item in items:\n    print(item)\n',
    "lesson_01_memory": "import vcomputer as vc\nvc.put_char(4, 3, 'К', vc.YELLOW)\n",
    "lesson_02_symbols": """import vcomputer as vc
x, y, width, height = 5, 3, 8, 6
for col in range(x + 1, x + width - 1):
    vc.put_char(col, y, '─')
    vc.put_char(col, y + height - 1, '─')
for row in range(y + 1, y + height - 1):
    vc.put_char(x, row, '│')
    vc.put_char(x + width - 1, row, '│')
for col, row, char in [(x,y,'┌'), (x+width-1,y,'┐'), (x,y+height-1,'└'), (x+width-1,y+height-1,'┘')]:
    vc.put_char(col, row, char)
""",
    "lesson_03_console": """import random
import vcomputer as vc
secret = random.randint(1, 100)
attempts = 0
while True:
    guess = int(vc.read_line())
    attempts += 1
    if guess == secret:
        vc.write(f'Попыток: {attempts}')
        break
""",
    "lesson_04_pixel": "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\nvc.gfx.pixel(25, 19, vc.RED)\n",
    "lesson_05_palette": "import vcomputer as vc\nvc.set_color(5, 240, 80, 40)\n",
    "lesson_06_functions": "def in_bounds(x, y, width, height):\n    return 0 <= x < width and 0 <= y < height\n",
    "lesson_07_shapes": "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\nvc.gfx.line(4, 5, 8, 7, vc.RED)\n",
    "lesson_08_sprites": "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\nvc.gfx.sprite(30, 40, ['.#.', '###', '#.#'], {'#': vc.BLUE})\n",
    "lesson_09_animation": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
for frame in range(60):
    vc.gfx.clear(vc.BLACK)
    vc.gfx.pixel(10 + frame * 2, 20, vc.GREEN)
    vc.vsync()
""",
    "lesson_10_pages": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
for frame in range(4):
    color = vc.GREEN if frame % 2 == 0 else vc.YELLOW
    vc.gfx.pixel(25, 22, color)
    vc.flip()
""",
    "lesson_11_keyboard": """import vcomputer as vc
event = vc.read_key()
if event and event[0] == vc.KEY_A and event[1]:
    vc.write('Выбран левый ход')
""",
    "lesson_12_mouse": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
if vc.mouse_down(vc.BTN_LEFT) and vc.mouse_inside():
    x, y = vc.mouse_pos()
    vc.gfx.pixel(x, y, vc.RED)
""",
    "lesson_13_sound": "import vcomputer as vc\nvc.tone(1, 440, 350, wave=vc.SINE)\n",
    "lesson_14_game": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
for x in (60, 59, 58):
    vc.gfx.fill_rect(x, 40, 1, 1, vc.BLUE)
vc.gfx.fill_rect(70, 50, 1, 1, vc.RED)
""",
    "lesson_15_font": "import vcomputer as vc\nvc.mem[vc.FONT8 + ord('B') * 8 + 4] = 0x38\n",
    "lesson_16_files": "import vcomputer as vc\nvc.disk.save_text('best.txt', 'лучший=300')\n",
    "lab_01_line": """def bresenham_line(x0, y0, x1, y1):
    dx=abs(x1-x0); sx=1 if x0<x1 else -1
    dy=-abs(y1-y0); sy=1 if y0<y1 else -1
    err=dx+dy; points=[]
    while True:
        points.append([x0,y0])
        if x0==x1 and y0==y1: break
        twice=2*err
        if twice>=dy: err+=dy; x0+=sx
        if twice<=dx: err+=dx; y0+=sy
    return points
def clipped_line(x0, y0, x1, y1, width, height):
    return [p for p in bresenham_line(x0, y0, x1, y1) if 0 <= p[0] < width and 0 <= p[1] < height]
""",
    "lab_02_ring_buffer": """def ring_overwrite_trace(values, capacity):
    buf = [None] * capacity
    head = 0
    size = 0
    for v in values:
        if size == capacity:
            buf[head] = v
            head = (head + 1) % capacity
        else:
            buf[(head + size) % capacity] = v
            size += 1
    return [buf[(head + i) % capacity] for i in range(size)]
""",
    "lab_03_rle": """def encode_limited(values, max_run):
    out = []
    for v in values:
        if out and out[-1] == v and out[-2] < max_run:
            out[-2] += 1
        else:
            out.extend([1, v])
    return out
""",
    "lab_04_time_step": """def simulate_steps(speed, dt, total_time):
    steps = int(total_time // dt + 1e-9)
    return [steps, round(steps * speed * dt, 4)]
""",
    "lab_05_pcm": """import math
def make_samples(frequency, sample_rate, count):
    return [round(127*math.sin(2*math.pi*frequency*i/sample_rate)) for i in range(count)]
def mix_waves(freq1, freq2, sample_rate, count):
    a = make_samples(freq1, sample_rate, count)
    b = make_samples(freq2, sample_rate, count)
    return [max(-127, min(127, round((x + y) / 2))) for x, y in zip(a, b)]
""",
    "lab_06_vm": """def run(program, memory):
    memory=list(memory); acc=0; pc=0; halted=False
    for _ in range(100):
        if not 0<=pc<len(program): break
        instruction=program[pc]; op=instruction[0]; args=instruction[1:]; pc+=1
        if op=='LOAD': acc=memory[args[0]]
        elif op=='STORE': memory[args[0]]=acc
        elif op=='ADD': acc+=memory[args[0]]
        elif op=='SUB': acc-=memory[args[0]]
        elif op=='JMP': pc=args[0]
        elif op=='JZ' and acc==0: pc=args[0]
        elif op=='HALT': halted=True; break
    return {'acc':acc,'memory':memory,'pc':pc,'halted':halted}
""",
}


@pytest.mark.parametrize("unit_id, solution", TRANSFER_SOLUTIONS.items())
def test_transfer_task_accepts_new_conditions(tmp_path, unit_id, solution):
    workspace = LearningWorkspace(tmp_path / unit_id)
    unit = workspace.units[unit_id]
    folder, _ = workspace.create_project(unit_id, "adult")
    script = folder / "main.py"
    script.write_text(solution, encoding="utf-8")
    result = check_task(unit["transfer_task"], script, folder, timeout=15)
    assert result["passed"], (unit_id, result)


@pytest.mark.parametrize("unit_id", TRANSFER_SOLUTIONS)
def test_transfer_task_rejects_untouched_starter(tmp_path, unit_id):
    workspace = LearningWorkspace(tmp_path / unit_id)
    unit = workspace.units[unit_id]
    folder, _ = workspace.create_project(unit_id, "adult")
    result = check_task(unit["transfer_task"], folder / "main.py", folder, timeout=15)
    assert not result["passed"], (unit_id, result)


def test_each_practice_unit_has_a_separate_transfer_check(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    from vcomputer.checking import _check_catalog
    from vcomputer.learning import _course_resource
    checks = _check_catalog()
    for unit in workspace.units.values():
        assert unit.get("version", 0) >= 1, unit["id"]
        assert unit.get("skills"), unit["id"]
        assert len(workspace.unit_view(unit["id"], "adult")["hints"]) == 3, unit["id"]
        assert unit.get("junior_intro") and unit.get("adult_intro"), unit["id"]
        _course_resource(unit["source"])
        _course_resource(unit["starter"])
        assert unit.get("task") in checks, unit["id"]
        if unit.get("check_level") == "transfer":
            assert unit["id"] == "lesson_17_project"
            assert unit.get("check_prompt"), unit["id"]
            continue
        assert unit.get("transfer_task"), unit["id"]
        assert unit.get("transfer_prompt"), unit["id"]
        assert unit["transfer_task"] in checks, unit["id"]


def test_practice_completes_before_transfer_and_only_transfer_confirms_mastery(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    unit = workspace.units["python_01_start"]
    folder, _ = workspace.create_project(unit["id"], "adult")
    script = folder / "main.py"
    script.write_text('print("Привет, Виртуальный компьютер!")\n', encoding="utf-8")
    practice = check_task(unit["task"], script, folder)
    workspace.record_check(unit["id"], practice, "adult", script)

    progress = workspace.load_progress()
    assert unit["id"] in progress["completed"]
    assert unit["id"] not in progress["mastered"]
    view = workspace.unit_view(unit["id"], "adult")
    assert view["task"] == unit["transfer_task"]
    assert view["check_level"] == "transfer"

    script.write_text(TRANSFER_SOLUTIONS[unit["id"]], encoding="utf-8")
    transfer = check_task(view["task"], script, folder)
    workspace.record_check(unit["id"], transfer, "adult", script)
    progress = workspace.load_progress()
    assert unit["id"] in progress["mastered"]
    assert "python_run" in progress["mastered_skills"]
