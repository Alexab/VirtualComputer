"""Эталонные программы для проверки курса. В учебный пакет не входят."""

PRACTICE_SOLUTIONS = {
    "python_01_start": 'print("Привет, Виртуальный компьютер!")\n',
    "python_02_values": "price = int(input())\ncount = 4\ntotal = price * count\nprint(total)\n",
    "python_03_conditions": (
        'answer = input("?")\n'
        'if answer == "да":\n    print("Продолжаем")\n'
        'elif answer == "может быть":\n    print("Подумаем ещё немного")\n'
        'else:\n    print("Попробуйте ещё раз")\n'
    ),
    "python_04_loops": 'stop = int(input())\nfor step in range(stop):\n    print("Шаг", step)\n',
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
attempts = 0
while True:
    guess = vc.read_line()
    attempts += 1
    if guess == str(secret):
        vc.write(f'Попыток: {attempts}')
        break
""",
    "lesson_04_pixel": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX, 320, 240)
vc.gfx.pixel(vc.width() // 2, 120, vc.RED)
vc.gfx.hline(0, 100, vc.width(), vc.YELLOW)
vc.gfx.pixel(10, 12, vc.GREEN)
""",
    "lesson_05_palette": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
vc.mem[vc.VIDEO0 + 10*vc.width()+10:vc.VIDEO0 + 10*vc.width()+13] = bytes([12, 8, 12])
vc.set_color(12, 20, 180, 240)
""",
    "lesson_06_functions": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
def pixel_address(x, y, width):
    return y * width + x
for x, color in enumerate([vc.RED, vc.ORANGE, vc.YELLOW], 10):
    vc.poke(vc.VIDEO0 + pixel_address(x, 10, vc.width()), color)
""",
    "lesson_07_shapes": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
vc.gfx.line(10, 10, 14, 12, vc.RED)
""",
    "lesson_08_sprites": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
vc.gfx.clear(vc.DARK_BLUE)
vc.gfx.pixel(21, 22, vc.WHITE)
vc.vsync()
vc.gfx.sprite(20, 20, ['.#.', '###', '#.#'], {'#': vc.GREEN})
""",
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
while vc.running():
    event = vc.read_key()
    if event and event[0] == vc.KEY_SPACE and event[1]:
        vc.write('Прыжок!\\n')
    vc.vsync()
""",
    "lesson_12_mouse": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
while vc.running():
    if vc.mouse_down(vc.BTN_LEFT) and vc.mouse_inside():
        x, y = vc.mouse_pos()
        vc.gfx.pixel(x, y, vc.BLUE)
    vc.vsync()
""",
    "lesson_13_sound": "import vcomputer as vc\nvc.tone(0, 660, 200, wave=vc.SINE)\n",
    "lesson_14_game": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
vc.gfx.rect(5, 5, 110, 80, vc.LIGHT_GRAY)
for x in (20, 19, 18):
    vc.gfx.pixel(x, 20, vc.GREEN)
vc.gfx.pixel(50, 30, vc.RED)
""",
    "lesson_15_font": """import vcomputer as vc
vc.set_font(8)
vc.write_at(0, 0, 'AAB', vc.WHITE, vc.BLACK)
vc.mem[vc.FONT8 + ord('A') * 8] = 0x7C
""",
    "lesson_16_files": """import vcomputer as vc
vc.disk.save_text('record.txt', 'рекорд=120')
""",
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
    q=RingBuffer(capacity)
    accepted, drained = [], []
    for value in values:
        accepted.append(q.push(value))
        if not accepted[-1]:
            drained.append(q.pop())
            accepted.append(q.push(value))
    while q.size:
        drained.append(q.pop())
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

TRANSFER_SOLUTIONS = {
    "python_01_start": 'print("Сегодня я написал свою программу!")\n',
    "python_02_values": "price = int(input())\ncount = int(input())\ntotal = price * count\nprint(total)\n",
    "python_03_conditions": """answer = input()
if answer == "да":
    print("Запускаем игру")
elif answer == "нет":
    print("Выход")
else:
    print("Повторите ответ")
""",
    "python_04_loops": 'start = int(input())\nstop = int(input())\nfor step in range(start, stop):\n    print("Шаг", step)\n',
    "python_05_functions": "def triple(number):\n    return number * 3\n",
    "python_06_lists": """items = ["ключ", "карта", "фонарик", "компас"]
items.append("фонарь")
def show(values):
    for item in values:
        print(item)
show(items)
""",
    "lesson_01_memory": "import vcomputer as vc\nvc.put_char(4, 3, 'К', vc.YELLOW)\n",
    "lesson_02_symbols": """import vcomputer as vc
def frame(x, y, width, height):
    for col in range(x + 1, x + width - 1):
        vc.put_char(col, y, '─')
        vc.put_char(col, y + height - 1, '─')
    for row in range(y + 1, y + height - 1):
        vc.put_char(x, row, '│')
        vc.put_char(x + width - 1, row, '│')
    for col, row, char in [(x,y,'┌'), (x+width-1,y,'┐'), (x,y+height-1,'└'), (x+width-1,y+height-1,'┘')]:
        vc.put_char(col, row, char)
frame(5, 3, 8, 6)
""",
    "lesson_03_console": """import random
import vcomputer as vc
secret = random.randint(1, 100)
attempts = 0
while True:
    text = vc.read_line()
    if not text.isdecimal():
        continue
    guess = int(text)
    attempts += 1
    if guess == secret:
        vc.write(f'Попыток: {attempts}')
        break
""",
    "lesson_04_pixel": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX, 256, 240)
vc.gfx.pixel(vc.width() // 2, 120, vc.RED)
vc.gfx.hline(0, 100, vc.width(), vc.YELLOW)
vc.gfx.pixel(25, 19, vc.RED)
""",
    "lesson_05_palette": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
for x, color in enumerate([5, 11, 5], 10):
    vc.gfx.pixel(x,10,color)
vc.set_color(5, 240, 80, 40)
""",
    "lesson_06_functions": "def in_bounds(x, y, width, height):\n    return 0 <= x < width and 0 <= y < height\n",
    "lesson_07_shapes": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
vc.gfx.line(8, 5, 6, 10, vc.RED)
vc.gfx.circle(100, 60, 20, vc.YELLOW)
""",
    "lesson_08_sprites": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
vc.gfx.clear(vc.DARK_BLUE)
x = vc.width() - 3
vc.gfx.pixel(x + 1, 42, vc.WHITE)
vc.gfx.sprite(x, 40, ['.#.#', '####', '#.##'], {'#': vc.BLUE})
""",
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
while vc.running():
    event = vc.read_key()
    if event and event[0] == vc.KEY_D and event[1]:
        vc.write('Шаг вправо\\n')
    vc.vsync()
""",
    "lesson_12_mouse": """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
vc.gfx.clear(vc.DARK_BLUE)
while vc.running():
    if vc.mouse_inside():
        x, y = vc.mouse_pos()
        if vc.mouse_down(vc.BTN_LEFT):
            vc.gfx.pixel(x, y, vc.RED)
        elif vc.mouse_down(vc.BTN_RIGHT):
            vc.gfx.pixel(x, y, vc.YELLOW)
    vc.vsync()
""",
    "lesson_13_sound": "import vcomputer as vc\nvc.tone(1, 440, 350, wave=vc.SINE)\n",
    "lesson_14_game": """import vcomputer as vc

vc.set_mode(vc.MODE_GFX)
moves = {
    vc.KEY_LEFT: (-1, 0), vc.KEY_RIGHT: (1, 0),
    vc.KEY_UP: (0, -1), vc.KEY_DOWN: (0, 1),
}


def reset():
    return [(20, 20), (19, 20), (18, 20)], (21, 20), 0, True


def draw():
    vc.gfx.clear(vc.BLACK)
    vc.gfx.rect(5, 5, 110, 80, vc.LIGHT_GRAY)
    for x, y in snake:
        vc.gfx.pixel(x, y, vc.GREEN)
    vc.gfx.pixel(*food, vc.RED)
    for i in range(score):
        vc.gfx.pixel(5 + i, 3, vc.YELLOW)
    if not alive:
        vc.gfx.text(5, 92, "Enter", vc.WHITE)


snake, food, score, alive = reset()
while vc.running():
    event = vc.read_key()
    if event and event[1]:
        key = event[0]
        if key == vc.KEY_ENTER:
            snake, food, score, alive = reset()
        elif alive and key in moves:
            dx, dy = moves[key]
            x, y = snake[0]
            head = (x + dx, y + dy)
            if head != snake[1]:
                if not (5 < head[0] < 114 and 5 < head[1] < 84) or head in snake[:-1]:
                    alive = False
                else:
                    snake.insert(0, head)
                    if head == food:
                        score += 1
                        food = (24, 22) if score % 2 else (21, 20)
                    else:
                        snake.pop()
    draw()
    vc.vsync()
""",
    "lesson_15_font": """import vcomputer as vc
vc.set_font(8)
vc.write_at(0, 0, 'AAB', vc.WHITE, vc.BLACK)
vc.mem[vc.FONT8 + ord('B') * 8 + 4] = 0b10000110
""",
    "lesson_16_files": """import vcomputer as vc
score = int(vc.read_line())
best = 0
if vc.disk.exists('score.txt'):
    text = vc.disk.load_text('score.txt').strip()
    if text.isdecimal():
        best = int(text)
vc.disk.save_text('score.txt', str(max(score, best)))
""",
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
    "lab_02_ring_buffer": """def ring_state(operations, capacity):
    buf = [-1] * capacity
    head = 0
    size = 0
    reads = []
    for v in operations:
        if v == -1:
            reads.append(buf[head])
            if size:
                buf[head] = -1
                head = (head + 1) % capacity
                size -= 1
        elif size == capacity:
            buf[head] = v
            head = (head + 1) % capacity
        else:
            buf[(head + size) % capacity] = v
            size += 1
    return [head, buf, [buf[(head + i) % capacity] for i in range(size)], reads]

def ring_overwrite_trace(values, capacity):
    return ring_state(values, capacity)[2]
""",
    "lab_03_rle": """def encode_limited(values, max_run):
    out = []
    for v in values:
        if out and out[-1] == v and out[-2] < max_run:
            out[-2] += 1
        else:
            out.extend([1, v])
    return out

def decode_runs(encoded):
    out = []
    for i in range(0, len(encoded), 2):
        out.extend([encoded[i+1]] * encoded[i])
    return out
""",
    "lab_04_time_step": """def accumulate_steps(frame_ms, step_ms):
    total = left = 0
    trace = []
    for delta in frame_ms:
        count, left = divmod(left + delta, step_ms)
        total += count
        trace.append([total, left])
    return trace
""",
    "lab_05_pcm": """import math
def make_samples(frequency, sample_rate, count):
    return [round(127*math.sin(2*math.pi*frequency*i/sample_rate)) for i in range(count)]
def mix_waves(freq1, freq2, sample_rate, count):
    a = make_samples(freq1, sample_rate, count)
    b = make_samples(freq2, sample_rate, count)
    return [max(-127, min(127, round((x + y) / 2))) for x, y in zip(a, b)]

def pcm_bytes(samples):
    return bytes(x + 128 for x in samples)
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
