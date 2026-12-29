"""Урок 16. Что осталось с предыдущего запуска?"""

import vcomputer as vc

if vc.disk.exists("record.txt"):
    vc.write("Было: " + vc.disk.load_text("record.txt") + "\n")

score = 120
vc.disk.save_text("record.txt", f"Рекорд: {score}\n")
vc.write(vc.disk.load_text("record.txt"))
vc.vsync(60)
