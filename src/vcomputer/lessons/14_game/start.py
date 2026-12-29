"""Урок 14. Сначала соберите сцену, затем включите игру."""

import vcomputer as vc

vc.set_mode(vc.MODE_GFX)
# Шаг 2. Для игры установите True. Добавьте ходы вверх и вниз.
play = False
moves = {
    vc.KEY_LEFT: (-1, 0), vc.KEY_RIGHT: (1, 0),
}


def reset():
    return [(20, 20), (19, 20), (18, 20)], (50, 30), 0, True  # В игре передвиньте первую цель.


def draw():
    vc.gfx.clear(vc.BLACK)
    vc.gfx.rect(5, 5, 110, 80, vc.LIGHT_GRAY)
    for x, y in snake:
        vc.gfx.pixel(x, y, vc.YELLOW)  # Шаг 1. Исправьте цвет змейки.
    vc.gfx.pixel(*food, vc.RED)
    for i in range(score):
        vc.gfx.pixel(5 + i, 3, vc.YELLOW)
    if not alive:
        vc.gfx.text(5, 92, "Enter", vc.WHITE)


snake, food, score, alive = reset()
while vc.running():
    if not play:
        draw()
        vc.vsync(60)
        break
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
                        score += 0  # Шаг 2. За каждую еду прибавьте одно очко.
                        food = (24, 22) if score % 2 else (21, 20)
                    else:
                        snake.pop()
    draw()
    vc.vsync()
