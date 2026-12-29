# Кнопка и свет на NUCLEO-F401RE

Кандидат для преподавателя. Физические испытания пока не проводились.
Сначала прочитайте [карту контактов, задания и порядок подготовки платы](../../docs/board-practice.md).
Рабочий вариант рассчитан на MB1136 C04 и MicroPython v1.26.1.

- `button.py` управляет LD2 по уровню синей кнопки B1.
- `timer.py` включает LD2 на две секунды после подтверждённого нажатия и продолжает
  опрашивать кнопку. Повторное нажатие начинает новый отсчёт.
- `test_logic.py` проверяет оба исходника и самостоятельные изменения на программных входах в CPython.

## Проверка без платы

Откройте терминал в **папке с этими тремя файлами**. Для семи проверок логики
достаточно обычного Python 3.10 или новее. Тесты не обращаются к USB.

Windows PowerShell

```powershell
py -3 -m unittest -v test_logic
```

Linux

```sh
python3 -m unittest -v test_logic
```

Для своей попытки вызовите `python3 test_logic.py --prepare attempt1` и редактируйте
копии в новой папке. В Windows используйте `py -3` вместо `python3`.
После правок по карточке запустите обе проверки по отдельности.

```sh
python3 test_logic.py --check attempt1/button.py
python3 test_logic.py --check attempt1/timer.py
```

Каждая команда выполняет именно выбранную программу. Сверьте вывод с прогнозом.
Эти прогоны не обращаются к USB. Оригиналы останутся в папке с проверками.

### Дополнительная сборка в байт-код

Следующие команды создают локальное окружение и требуют сети только для загрузки
пакетов. Используйте свежую копию примеров без существующей папки `.board-env`.
Уроки на самой плате запускают исходные файлы. Компиляция здесь нужна для проверки
синтаксиса MicroPython. Файлы `.mpy` не являются прошивкой.

Windows PowerShell

```powershell
py -3 -m venv .board-env
.\.board-env\Scripts\python.exe -m pip install mpy-cross==1.26.1.post2 mpremote==1.26.1
.\.board-env\Scripts\python.exe -m mpy_cross --version
.\.board-env\Scripts\python.exe -m mpy_cross -o .board-env/button.mpy button.py
.\.board-env\Scripts\python.exe -m mpy_cross -o .board-env/timer.mpy timer.py
Get-FileHash .board-env/button.mpy, .board-env/timer.mpy
```

Linux

```sh
python3 -m venv .board-env
.board-env/bin/python -m pip install mpy-cross==1.26.1.post2 mpremote==1.26.1
.board-env/bin/python -m mpy_cross --version
.board-env/bin/python -m mpy_cross -o .board-env/button.mpy button.py
.board-env/bin/python -m mpy_cross -o .board-env/timer.mpy timer.py
sha256sum .board-env/button.mpy .board-env/timer.mpy
```

## Запуск на подготовленной учебной плате

Ниже — порядок будущей проверки с преподавателем. Понадобится настроенное выше
окружение с `mpremote`. Используйте только свою выделенную учебную плату.
Сравните список портов до и после подключения и подставьте имя появившегося порта
вместо примера `COM7` или `/dev/ttyACM0`. Если порт определить не удалось, остановитесь
на проверке без платы и обратитесь к преподавателю.

Windows PowerShell

```powershell
$python = ".\.board-env\Scripts\python.exe"
& $python -m mpremote connect list
& $python -m mpremote connect COM7 exec "import sys; print(sys.implementation)"
& $python -m mpremote connect COM7 run button.py
```

Linux

```sh
.board-env/bin/python -m mpremote connect list
.board-env/bin/python -m mpremote connect /dev/ttyACM0 exec "import sys; print(sys.implementation)"
.board-env/bin/python -m mpremote connect /dev/ttyACM0 run button.py
```

Перед запуском проверьте ответ на `exec`. В нём должны быть MicroPython и версия
прошивки. Нажмите и отпустите B1. В терминале ожидаются изменения уровня PC13 и состояния
LD2. Прервите пример сочетанием **Ctrl+C**. Для второго опыта повторите последнюю
команду, заменив `button.py` на `timer.py`. При каждом новом нажатии ожидается
`START`, а при выключении — `STOP` с отметкой времени.

Команда `run` исполняет файл в оперативной памяти платы. По умолчанию `mpremote`
перед действием останавливает прежнюю программу и выполняет программный сброс.
После переподключения заново проверьте порт и повторите команду запуска.
[Руководство MicroPython по mpremote](https://docs.micropython.org/en/v1.26.0/reference/mpremote.html).
