"""Змейка в текстовом режиме: стрелки или WASD, Esc — выход."""

import random

import vcomputer as vc

COLS, ROWS = vc.cols(), vc.rows()
vc.text_cursor(False)


def draw_frame():
    vc.set_text_color(vc.BLUE, vc.BLACK)
    vc.clear()
    vc.write_at(0, 1, "╔" + "═" * (COLS - 2) + "╗")
    for r in range(2, ROWS - 1):
        vc.write_at(0, r, "║")
        vc.write_at(COLS - 1, r, "║")
    vc.write_at(0, ROWS - 1, "╚" + "═" * (COLS - 2) + "╝")


def free_cell(snake):
    while True:
        c = (random.randint(1, COLS - 2), random.randint(2, ROWS - 2))
        if c not in snake:
            return c


def game():
    draw_frame()
    snake = [(COLS // 2, ROWS // 2)]
    dx, dy = 1, 0
    food = free_cell(snake)
    score = 0
    delay = 8
    while True:
        vc.write_at(1, 0, f"Счёт: {score}   ", vc.YELLOW, vc.BLACK)
        vc.put_char(*food, "♥", vc.RED, vc.BLACK)
        for _ in range(delay):
            key = vc.read_key()
            while key is not None:
                code, pressed = key
                if pressed:
                    if code in (vc.KEY_LEFT, vc.KEY_A) and dx == 0:
                        dx, dy = -1, 0
                    elif code in (vc.KEY_RIGHT, vc.KEY_D) and dx == 0:
                        dx, dy = 1, 0
                    elif code in (vc.KEY_UP, vc.KEY_W) and dy == 0:
                        dx, dy = 0, -1
                    elif code in (vc.KEY_DOWN, vc.KEY_S) and dy == 0:
                        dx, dy = 0, 1
                    elif code == vc.KEY_ESC:
                        return None
                key = vc.read_key()
            vc.vsync()
        hx, hy = snake[0]
        head = (hx + dx, hy + dy)
        if head in snake or not (1 <= head[0] <= COLS - 2 and 2 <= head[1] <= ROWS - 2):
            vc.sfx.explosion()
            return score
        snake.insert(0, head)
        if head == food:
            score += 1
            vc.sfx.coin()
            food = free_cell(snake)
            delay = max(3, 8 - score // 4)
        else:
            vc.put_char(*snake.pop(), " ", bg=vc.BLACK)
        if len(snake) > 1:
            vc.put_char(*snake[1], "■", vc.GREEN, vc.BLACK)
        vc.put_char(*head, "●", vc.YELLOW, vc.BLACK)


while True:
    result = game()
    if result is None:
        break
    vc.write_at(COLS // 2 - 6, ROWS // 2, " GAME OVER ", vc.WHITE, vc.RED)
    vc.write_at(COLS // 2 - 9, ROWS // 2 + 1, " Enter - ещё раз ", vc.WHITE, vc.RED)
    while True:
        key = vc.read_key()
        if key and key[1] and key[0] == vc.KEY_ENTER:
            break
        if key and key[1] and key[0] == vc.KEY_ESC:
            raise SystemExit
        vc.vsync()
