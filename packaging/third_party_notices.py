"""Pakete giren üçüncü taraf dağıtımların lisans metinlerini tek dosyada toplar.

Kullanım: python third_party_notices.py <çıktı.txt> <dağıtım> [<dağıtım> ...] [--ek <lisans-dosyası> ...]
Bağımlılıkları da (extra olmayan Requires-Dist) dolaşır. --ek ile verilen dosyalar (ör. Vite'ın arayüz için
ürettiği THIRD-PARTY-LICENSES.md) olduğu gibi sona eklenir.
"""
import re
import sys
from importlib.metadata import distribution
from pathlib import Path


def closure(names):
    seen, pending = {}, list(names)
    while pending:
        dist = distribution(pending.pop())
        key = dist.metadata["Name"].lower()
        if key in seen:
            continue
        seen[key] = dist
        for requirement in dist.requires or ():
            if "extra ==" not in requirement:
                pending.append(re.split(r"[\s<>=!~;\[(]", requirement, maxsplit=1)[0])
    return [seen[k] for k in sorted(seen)]


def main(output, names, extras=()):
    parts = ["Floem SAP Aktarım içinde dağıtılan üçüncü taraf bileşenler ve lisansları.",
             "Python çalışma zamanı: Python Software Foundation License (https://docs.python.org/3/license.html).",
             "Derleme aracı PyInstaller'ın önyükleyicisi GPL istisnasıyla dağıtılır (https://pyinstaller.org/en/stable/license.html).",
             ""]
    for dist in closure(names):
        meta = dist.metadata
        license = meta.get("License-Expression") or meta.get("License") or ""
        parts += ["=" * 78, f"{meta['Name']} {dist.version}", f"Lisans: {license.splitlines()[0] if license else '-'}",
                  f"Kaynak: {meta.get('Home-page') or next(iter(meta.get_all('Project-URL') or []), '-')}", ""]
        files = [f for f in dist.files or () if re.search(r"(LICEN[CS]E|NOTICE|COPYING)", f.name, re.I)]
        for file in files:
            parts += [f"--- {file.name}", Path(dist.locate_file(file)).read_text("utf-8", errors="replace").strip(), ""]
    for extra in extras:
        parts += ["=" * 78, f"Arayüz bileşenleri ({Path(extra).name})", "",
                  Path(extra).read_text("utf-8", errors="replace").strip(), ""]
    Path(output).write_text("\n".join(parts) + "\n", "utf-8")


if __name__ == "__main__":
    args = sys.argv[2:]
    extras = [args[i + 1] for i, a in enumerate(args) if a == "--ek"]
    names = [a for i, a in enumerate(args) if a != "--ek" and (i == 0 or args[i - 1] != "--ek")]
    main(sys.argv[1], names, extras)
