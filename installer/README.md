# Установщик Virtual Computer для Windows

Собственный установщик: анализирует систему, ставит свой переносимый Python (с tkinter и IDLE) или
использует уже установленный, кладёт всё нужное для работы без интернета и создаёт одну основную
точку входа в локальный учебный помощник. IDLE, VS Code, программы, примеры и уроки доступны отдельно.
Описание и решения — в [docs/installer.md](../docs/installer.md).

## Сборка

Нужны: Windows, Python 3.10+, git, MSBuild из Visual Studio 2022 (или Build Tools) с .NET Framework 4.7.2.

```powershell
python -m pip install -r installer/build/requirements.txt pygame-ce
```

```powershell
python installer/build/build.py
```

Результат в `installer/dist/` (в git не попадает):

| Файл | Что это |
|---|---|
| `VirtualComputerSetup-<версия>-x64.exe` | Полный установщик (≈ 100 МБ), интернет не нужен |
| `VirtualComputerSetup-<версия>-x64-web.exe` | Lite-установщик (≈ 0,2 МБ), качает Python и колёса |
| `mirror/` | Файлы для зеркала: выложить в релиз `<версия>` на GitHub |
| `SHA256SUMS.txt` | Контрольные суммы |

Версия берётся из последнего тега git (`build/version.py`): на чистом коммите с тегом — `0.1.0`, после — `0.1.0-3-gabc1234`; локальная сборка из изменённого дерева получает суффикс `-dirty`.
Выпуск собирают с коммита, на котором стоит тег; файлы зеркала и установщики выкладывают в релиз с тем же именем,
иначе запасные адреса lite-установщика не сработают.

## Проверка

```powershell
python -m pytest installer/tests -v
```

Тесты ставят во временную папку в тихом режиме с `/startmenu` и `/noarp` — меню «Пуск» и реестр не трогаются.
Lite-тест качает около 60 МБ и включается переменной `VC_TEST_LITE=1`.

Из Git Bash параметры вида `/quiet` превращаются в пути — запускайте установщик из PowerShell или cmd
(или с `MSYS_NO_PATHCONV=1`).

## Устройство

```
payload.toml          закреплённые артефакты: Python, колёса, SHA-256, адреса, зеркало
build/
  build.py            сборка всего одной командой
  version.py          версия из git describe -> VERSION -> unknown
  fetch.py            скачать артефакты в кэш (.cache/) с проверкой SHA-256
  make_docs.py        Markdown -> HTML для ярлыков документации
  make_icon.py        значок
  make_payload.py     комплект: payload-full.zip / payload-lite.zip
  probe.py            проверка найденного Python (встраивается в установщик)
windows/
  Directory.Build.*   общие настройки и генерация Version.g.cs перед каждой сборкой
  Shared/             общий код: install.json, запуск Python с чистым окружением, данные пользователя, удаление
  Launcher/           launcher.exe — через него работают ярлыки и удаление
  Setup/              установщик: анализ, загрузка, распаковка tar.gz, установка, мастер, тихий режим
tests/                проверка скриптов сборки и собранных установщиков
```

## Параметры установщика

```
VirtualComputerSetup.exe [/quiet | /passive] [/mode=own|existing] [/python=путь\python.exe]
    [/dir=папка] [/user=папка] [/allusers] [/desktop=0|1] [/vscode=0|1]
    [/mirror=адрес|папка] [/fallback=full] [/log=файл]
```

Коды возврата: 0 — готово, 1 — ошибка, 2 — неверные параметры, 3 — не удалось скачать (lite),
4 — нет подходящего Python, 5 — отменено, 6 — нужны права администратора.

По умолчанию создаётся один ярлык в меню «Пуск». Дополнительный ярлык на рабочем столе выключен;
его можно включить через `/desktop=1`. VS Code не получает отдельного ярлыка. Удаление выполняется
через «Установленные приложения» или `uninstall.exe [/quiet]` в папке программы. Папка с работами
пользователя остаётся.
