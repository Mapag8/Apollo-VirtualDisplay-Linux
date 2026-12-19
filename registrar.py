"""Registrar la app sin modificar los demás perfiles de Apollo."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

import avd

# Fixed application identifier shared by every installation, independent of client IDs.
UUID = "83AB3537-6034-4938-8A91-34985ACB3236"
APP = {
    "name": "Desktop virtual (Linux)",
    "uuid": UUID,
    "image-path": "virtual_desktop.png",
    "allow-client-commands": False,
    "exclude-global-prep-cmd": True,
    "terminate-on-pause": True,
    "prep-cmd": [{"do": f"{avd.HERE} start", "undo": f"{avd.HERE} stop"}],
}


def register(path, remove=False, preview=False):
    original = path.read_bytes()
    data = json.loads(original)
    if data.get("version") != 2 or not isinstance(data["apps"], list):
        raise ValueError("Se esperaba apps.json de Apollo versión 2")
    apps = data["apps"]
    if any(a.get("name") == APP["name"] and a.get("uuid") != UUID for a in apps) and not remove:
        raise ValueError("Ya existe otra app con el mismo nombre")
    data["apps"] = [a for a in apps if a.get("uuid") != UUID]
    if not remove:
        if any(c.isspace() for c in str(avd.HERE)):
            raise ValueError("Usá una ruta sin espacios para los comandos de Apollo")
        data["apps"].append(APP)
    if preview or apps == data["apps"]:
        return
    backup = path.with_name(f"apps.json.avd-{time.time_ns()}.bak")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w") as f:
        tmp = Path(f.name)
        json.dump(data, f, indent=4, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    try:
        if original != path.read_bytes():
            raise RuntimeError("apps.json cambió durante el registro")
        shutil.copy2(path, backup)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    print("Copia de seguridad:", backup)


if __name__ == "__main__":
    action = sys.argv[1]
    if action not in ("instalar", "quitar", "verificar"):
        raise SystemExit(2)
    if action != "quitar":
        avd.check_config()
    register(avd.CONFIG / "apps.json", action == "quitar", action == "verificar")
