"""Версия сборки из последнего тега git (как cmake/GenerateVersion.cmake в CVSPoolSafety).

1. git describe --tags --always --dirty  ->  "0.1.0", "0.1.0-3-g17f2bfe[-dirty]" или только хэш;
2. нет git или это не репозиторий  ->  файл VERSION в корне репозитория;
3. нет и его  ->  "unknown".

git запускается с временным HOME, где .gitconfig разрешает любую папку
([safe] directory = *): иначе он отказывается работать с репозиторием чужого
владельца (сборка в контейнере, смонтированный том).

    python version.py                 печатает строку версии
    python version.py --numeric       печатает числовую версию a.b.c.d
    python version.py --cs FILE       пишет C#-файл с константами и атрибутами сборки
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TAG_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:-(\d+)-g[0-9a-f]+)?(?:-dirty)?$")


def git_describe(root=ROOT):
    git = shutil.which("git")
    if not git:
        return None
    with tempfile.TemporaryDirectory(prefix="vc_git_home_") as home:
        Path(home, ".gitconfig").write_text("[safe]\n\tdirectory = *\n", encoding="utf-8")
        env = dict(os.environ, HOME=home)
        env.pop("GIT_DIR", None)
        try:
            r = subprocess.run([git, "-C", str(root), "describe", "--tags", "--always", "--dirty"],
                               capture_output=True, text=True, env=env, timeout=30)
            status = subprocess.run([git, "-C", str(root), "status", "--porcelain", "--untracked-files=normal"],
                                    capture_output=True, text=True, env=env, timeout=30)
        except OSError:
            return None
        except subprocess.SubprocessError:
            return None
    out = r.stdout.strip()
    if r.returncode != 0 or not out:
        return None
    if status.returncode == 0 and status.stdout.strip() and not out.endswith("-dirty"):
        out += "-dirty"
    return out


def version_string(root=ROOT):
    v = git_describe(root)
    # Ветка может готовить следующий выпуск до появления тега.
    # Установщик и wheel всегда используют один номер из _version.py.
    if Path(root, "src", "vcomputer", "_version.py").is_file():
        pkg = package_version(root)
        if pkg and re.fullmatch(r"\d+\.\d+\.\d+(?:\.dev\d+)?", pkg):
            return pkg + ("-dirty" if v and v.endswith("-dirty") else "")
    if v:
        return v
    f = Path(root, "VERSION")
    if f.is_file():
        text = f.read_text(encoding="utf-8").strip()
        if text:
            return text
    return "unknown"


def numeric(version):
    """'0.1.0-3-gabc[-dirty]' -> '0.1.0.3'; '0.1.0[-dirty]' -> '0.1.0.0'."""
    m = re.fullmatch(r"(\d+\.\d+\.\d+)\.dev\d+(?:-dirty)?", version)
    if m:
        return m.group(1) + ".0"
    m = TAG_RE.match(version)
    if not m:
        return "0.0.0.0"
    a, b, c, n = m.groups()
    return f"{int(a)}.{int(b)}.{int(c)}.{int(n or 0)}"


def package_version(root=ROOT):
    text = Path(root, "src", "vcomputer", "_version.py").read_text(encoding="utf-8")
    m = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    return m.group(1) if m else None


def check_package(version, root=ROOT):
    """Предупреждение, если сборка с тега, а тег не совпадает с версией пакета."""
    m = TAG_RE.match(version)
    if m and m.group(4) is None:
        tag = ".".join(m.groups()[:3])
        pkg = package_version(root)
        if pkg and pkg != tag:
            print(f"version.py: ВНИМАНИЕ: тег {version} не совпадает с версией пакета "
                  f"vcomputer {pkg} (src/vcomputer/_version.py)", file=sys.stderr)
            return False
    return True


CS_TEMPLATE = """// Сгенерировано installer/build/version.py при сборке. Не править.
using System.Reflection;

[assembly: AssemblyVersion("{numeric}")]
[assembly: AssemblyFileVersion("{numeric}")]
[assembly: AssemblyInformationalVersion("{version}")]

namespace VirtualComputer.Setup
{{
    internal static class BuildVersion
    {{
        public const string Text = "{version}";
        public const string Numeric = "{numeric}";
    }}
}}
"""


def write_cs(path, version):
    text = CS_TEMPLATE.format(version=version.replace('"', ""), numeric=numeric(version))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--numeric", action="store_true")
    p.add_argument("--cs", metavar="FILE")
    p.add_argument("--root", default=str(ROOT))
    args = p.parse_args(argv)
    v = version_string(args.root)
    check_package(v, args.root)
    if args.cs:
        write_cs(args.cs, v)
    print(numeric(v) if args.numeric else v)
    return 0


if __name__ == "__main__":
    sys.exit(main())
