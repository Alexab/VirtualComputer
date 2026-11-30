"""Урок 3. Консоль: игра «Угадай число»."""

import random

import vcomputer as vc

secret = random.randint(1, 100)
vc.set_text_color(vc.YELLOW)
vc.write("Я загадал число от 1 до 100.\n")
vc.set_text_color(vc.WHITE)
while True:
    text = vc.read_line("Твой вариант: ")
    if not text.isdigit():
        vc.write("Нужно число!\n")
        continue
    n = int(text)
    if n < secret:
        vc.write("Больше\n")
    elif n > secret:
        vc.write("Меньше\n")
    else:
        vc.set_text_color(vc.GREEN)
        vc.write("Угадал! ★\n")
        break
