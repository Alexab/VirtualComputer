# Third-Party Notices — Virtual Computer

Virtual Computer (`vcomputer`) is licensed under the MIT License (see [LICENSE](LICENSE)).

The Python package and Windows installers distribute or rely on the following third-party software.
All bundled wheels are redistributed unmodified from their upstream releases; their embedded license
files are also extracted into `docs/notices/` during installer builds.

## 1. CPython & python-build-standalone

- **Component:** CPython 3.13 portable distribution (`python-build-standalone`)
- **Upstream:** <https://github.com/astral-sh/python-build-standalone> and <https://www.python.org/>
- **License:** Python Software Foundation License Version 2 (PSF-2.0)
- **Bundled runtime libraries inside CPython:** OpenSSL (Apache-2.0), Tcl/Tk (Tcl/Tk License),
  SQLite (Public Domain), libffi (MIT), zlib (zlib License), bzip2, xz/liblzma, expat (MIT).
  Complete upstream license files remain inside the unpacked `python/` directory (`LICENSE.txt` and
  `DLLs/`/`tcl/` notices).

## 2. pygame-ce & SDL

- **Component:** `pygame-ce` (Community Edition, unmodified PyPI wheel)
- **Upstream & source code:** <https://github.com/pygame-community/pygame-ce> and <https://pypi.org/project/pygame-ce/>
- **License:** GNU Lesser General Public License v2.1 (LGPL-2.1-or-later)
- **Bundled native libraries inside `pygame-ce` wheels:** SDL2, SDL2_image, SDL2_mixer, SDL2_ttf,
  libpng, libjpeg-turbo, libogg, libvorbis, FreeType, HarfBuzz, zlib — primarily under zlib, BSD,
  MIT, and FTL licenses; see the `pygame_ce-*.dist-info/licenses/` directory inside the wheel and
  `docs/notices/` in the installed documentation.
- **LGPL-2.1 compliance:** `pygame-ce` is distributed as an unmodified standard Python wheel installed
  into a normal `site-packages` directory; users may replace or relink `pygame-ce` freely using `pip`.

## 3. Python-Markdown

- **Component:** `Markdown` (unmodified PyPI wheel)
- **Upstream:** <https://github.com/Python-Markdown/markdown>
- **License:** BSD-3-Clause

## 4. tomli

- **Component:** `tomli` (unmodified PyPI wheel, used on Python 3.10)
- **Upstream:** <https://github.com/hukkin/tomli>
- **License:** MIT License

## 5. Microsoft Visual C++ Redistributable (x64)

- **Component:** `vc_redist.x64.exe` (when bundled or verified by the Windows installer)
- **Upstream:** Microsoft Visual Studio Redistributable Packages (<https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist>)
- **License:** Microsoft Software License Terms — Microsoft Visual C++ Redistributable. Redistributed
  unmodified and verified by SHA-256.

## 6. Optional dependencies (not bundled by default)

- `pystray` (LGPL-3.0) and `Pillow` (MIT-CMU / HPND) — optional Linux tray support (`vcomputer[tray]`).
- `pytest` (MIT) and `playwright` (Apache-2.0) — development and testing only.
