"""Скачать артефакты из payload.toml в кэш и проверить их SHA-256.

    python installer/build/fetch.py

Уже скачанные файлы с верной суммой не качаются заново.
"""

import shutil
import sys
import urllib.request

from common import CACHE, artifacts, fail, load_manifest, say, sha256


def fetch(item):
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / item["file"]
    if path.exists() and sha256(path) == item["sha256"]:
        say(f"  есть      {item['file']}")
        return path
    say(f"  скачиваю  {item['file']}")
    tmp = path.with_suffix(path.suffix + ".part")
    req = urllib.request.Request(item["url"], headers={"User-Agent": "vcomputer-installer-build"})
    with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    got = sha256(tmp)
    if got != item["sha256"]:
        tmp.unlink()
        fail(f"{item['file']}: SHA-256 {got} не совпадает с payload.toml ({item['sha256']})")
    tmp.replace(path)
    return path


def main():
    manifest = load_manifest()
    say("Артефакты:")
    for item in artifacts(manifest):
        fetch(item)
    return 0


if __name__ == "__main__":
    sys.exit(main())
