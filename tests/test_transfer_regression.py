"""Регрессионная проверка честности переноса (аналог test_learn_transfer_regression в SmarTrain):
эталонное решение практики обязано пройти практику и НЕ пройти проверку переноса без правок."""

import pytest

from vcomputer.checking import check_task
from vcomputer.learning import LearningWorkspace

PRACTICE_SOLUTIONS = {
    "python_01_start": 'print("Привет, Виртуальный компьютер!")\n',
    "python_02_values": "price = 6\ncount = 4\ntotal = price * count\nprint(total)\n",
    "python_03_conditions": (
        'answer = input("?")\n'
        'if answer == "да":\n    print("Продолжаем")\n'
        'elif answer == "может быть":\n    print("Подумаем")\n'
        'else:\n    print("Попробуйте ещё раз")\n'
    ),
    "python_04_loops": 'for step in range(8):\n    print("Шаг", step)\n',
    "python_05_functions": "def double(number):\n    return number * 2\nprint(double(12))\n",
    "python_06_lists": 'items = ["ключ", "карта", "фонарик", "компас"]\nfor item in items:\n    print(item)\n',
    "lesson_01_memory": "import vcomputer as vc\nvc.put_char(0, 0, 'Ж', vc.GREEN)\n",
    "lesson_02_symbols": """import vcomputer as vc
for x in range(3, 13):
    vc.put_char(x, 2, '─')
    vc.put_char(x, 6, '─')
for y in range(3, 6):
    vc.put_char(2, y, '│')
    vc.put_char(13, y, '│')
for x, y, ch in [(2, 2, '┌'), (13, 2, '┐'), (2, 6, '└'), (13, 6, '┘')]:
    vc.put_char(x, y, ch)
""",
    "lesson_03_console": """import random
import vcomputer as vc
secret = random.randint(1, 100)
guess = int(vc.read_line())
if guess == secret:
    vc.write('Попыток: 1')
""",
    "lesson_04_pixel": "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\nvc.gfx.pixel(10, 10, vc.GREEN)\n",
    "lesson_05_palette": "import vcomputer as vc\nvc.set_color(12, 20, 180, 240)\n",
    "lesson_06_functions": "def pixel_address(x, y, width):\n    return y * width + x\n",
    "lesson_07_shapes": "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\nvc.gfx.line(10, 10, 14, 12, vc.RED)\n",
    "lesson_08_sprites": "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\nvc.gfx.sprite(20, 20, ['.#.', '###', '#.#'], {'#': vc.GREEN})\n",
    "lesson_09_animation": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
for frame in range(60):
    vc.gfx.clear(vc.BLACK)
    vc.gfx.pixel(10 + frame, 20, vc.YELLOW)
    vc.vsync()
""",
    "lesson_10_pages": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
vc.gfx.pixel(20, 20, vc.RED)
vc.flip()
vc.gfx.pixel(20, 20, vc.BLUE)
vc.flip()
""",
    "lesson_11_keyboard": """import vcomputer as vc
event = vc.read_key()
if event and event[0] == vc.KEY_SPACE and event[1]:
    vc.write('Прыжок!')
""",
    "lesson_12_mouse": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
if vc.mouse_down(vc.BTN_LEFT) and vc.mouse_inside():
    x, y = vc.mouse_pos()
    vc.gfx.pixel(x, y, vc.BLUE)
""",
    "lesson_13_sound": "import vcomputer as vc\nvc.tone(0, 660, 200, wave=vc.SINE)\n",
    "lesson_14_game": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
for x in (20, 19, 18):
    vc.gfx.fill_rect(x, 20, 1, 1, vc.GREEN)
vc.gfx.fill_rect(50, 30, 1, 1, vc.RED)
""",
    "lesson_15_font": "import vcomputer as vc\nvc.mem[vc.FONT8 + ord('A') * 8] = 0x7C\n",
    "lesson_16_files": "import vcomputer as vc\nvc.disk.save_text('record.txt', 'рекорд=120')\n",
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
""",
    "lab_02_ring_buffer": """class RingBuffer:
    def __init__(self, capacity): self.data=[None]*capacity; self.head=0; self.size=0
    def push(self, value):
        if self.size==len(self.data): return False
        self.data[(self.head+self.size)%len(self.data)]=value; self.size+=1; return True
    def pop(self):
        if not self.size: return None
        value=self.data[self.head]; self.head=(self.head+1)%len(self.data); self.size-=1; return value
def ring_trace(values, capacity):
    q=RingBuffer(capacity); accepted=[q.push(v) for v in values[:capacity]]
    overflow=q.push(values[capacity]) if len(values)>capacity else None
    first=q.pop()
    if len(values)>capacity: accepted.extend([overflow,q.push(values[capacity])])
    rest=[q.pop() for _ in range(capacity)]
    drained=[first]+[v for v in rest if v is not None]
    return [accepted, drained, q.pop() is None]
""",
    "lab_03_rle": """def encode_runs(values):
    out=[]
    for value in values:
        if out and out[-1]==value: out[-2]+=1
        else: out.extend([1,value])
    return out
def decode_runs(encoded):
    out=[]
    for i in range(0,len(encoded),2): out.extend([encoded[i+1]]*encoded[i])
    return out
def round_trip(values):
    encoded=encode_runs(values)
    return [encoded, decode_runs(encoded)]
""",
    "lab_04_time_step": "def distance_after_frames(speed, frames, fps):\n    return speed * frames / fps\n",
    "lab_05_pcm": "import math\ndef make_samples(frequency, sample_rate, count):\n    return [round(127*math.sin(2*math.pi*frequency*i/sample_rate)) for i in range(count)]\n",
    "lab_06_vm": """def run(program, memory):
    memory=list(memory); acc=0; pc=0; halted=False
    for _ in range(100):
        if not 0<=pc<len(program): break
        instruction=program[pc]; op=instruction[0]; args=instruction[1:]; pc+=1
        if op=='LOAD': acc=memory[args[0]]
        elif op=='STORE': memory[args[0]]=acc
        elif op=='ADD': acc+=memory[args[0]]
        elif op=='JMP': pc=args[0]
        elif op=='JZ' and acc==0: pc=args[0]
        elif op=='HALT': halted=True; break
    return {'acc':acc,'memory':memory,'pc':pc,'halted':halted}
""",
}


@pytest.mark.parametrize("unit_id, code", PRACTICE_SOLUTIONS.items())
def test_practice_solution_passes_practice_and_fails_transfer(tmp_path, unit_id, code):
    ws = LearningWorkspace(tmp_path / unit_id)
    unit = ws.units[unit_id]
    folder, _ = ws.create_project(unit_id, "adult")
    script = folder / "main.py"
    script.write_text(code, encoding="utf-8")

    practice = check_task(unit["task"], script, folder, timeout=15)
    assert practice["passed"], f"{unit_id} practice failed: {practice}"

    transfer = check_task(unit["transfer_task"], script, folder, timeout=15)
    assert not transfer["passed"], (
        f"{unit_id}: решение практики прошло перенос {unit['transfer_task']} без правок!"
    )
