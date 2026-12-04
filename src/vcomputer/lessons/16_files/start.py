"""Урок 16. Запись и загрузка файла виртуального диска."""

import vcomputer as vc

score = 120
vc.disk.save_text("record.txt", f"Рекорд: {score}\n")
loaded = vc.disk.load_text("record.txt")
vc.write(loaded)
vc.vsync(60)
