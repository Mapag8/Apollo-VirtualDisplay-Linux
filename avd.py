#!/usr/bin/python3 -B
"""Integración por prep-cmd de Apollo 0.4.8 con KWin/Wayland."""
import argparse
import contextlib
from decimal import Decimal
import json
import fcntl
import os
from pathlib import Path
import re
import select
import signal
import socket
import subprocess
import sys
import time
import zlib

import drm

HERE = Path(__file__).resolve()
UNIT = "apollo-vdisplay-session.service"
CONFIG = Path.home() / ".config/sunshine"
STATE = Path.home() / ".local/state/apollo-vdisplay/layout.json"
STOP = False


def log(message):
    try:
        append_log(message)
    except OSError as err:
        print("No se pudo escribir el registro:", err, file=sys.stderr)


def append_log(message):
    path = STATE.with_name("session.log")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > 256000:
        path.replace(path.with_suffix(".old"))
    with path.open("a", encoding="utf-8") as out:
        print(time.strftime("%F %T"), os.getpid(), message, file=out)


def mode_from_env(env):
    def value(key):
        return env.get("APOLLO_CLIENT_" + key) or env["SUNSHINE_CLIENT_" + key]
    serial = zlib.crc32(env.get("APOLLO_CLIENT_UUID", "default").encode()) or 1
    mode = (int(value("WIDTH")), int(value("HEIGHT")),
            round(Decimal(value("FPS").replace(",", ".")) * 1000), serial)
    drm.edid(*mode)
    return mode


def check_config():
    settings = {}
    for line in (CONFIG / "sunshine.conf").read_text().splitlines():
        key, _, val = line.partition("=")
        settings[key.strip()] = val.split("#")[0].strip()
    if settings.get("output_name", "") not in ("", "0"):
        raise RuntimeError("Apollo tiene fijada una salida distinta de 0")
    if settings.get("capture", "") not in ("", "kms"):
        raise RuntimeError("Esta integración necesita captura KMS")
    if settings.get("file_apps"):
        raise RuntimeError("Se detectó una ruta de apps.json personalizada")


def doctor(*args):
    proc = subprocess.run(["/usr/bin/kscreen-doctor", *args], text=True,
                          capture_output=True, timeout=5)
    if proc.returncode:
        raise RuntimeError("KScreen no respondió. Ejecutá desde la sesión de Plasma. " +
                           proc.stderr.strip()[-400:])
    return proc.stdout


def outputs():
    items = json.loads(doctor("-j"))["outputs"]
    return {o["name"]: o for o in items if o["connected"]}


def active(items):
    return {name for name, o in items.items() if o.get("enabled", True)}


def get_mode(o, w, h, hz):
    choices = [m for m in o["modes"] if m["size"] == {"width": w, "height": h}
               and abs(m["refreshRate"] - hz) < 0.15]
    if not choices:
        return None
    return min(choices, key=lambda m: abs(m["refreshRate"] - hz))["id"]


def current(o):
    return next(m for m in o["modes"] if m["id"] == o["currentModeId"])


def wait_for(test, message, seconds=6):
    until = time.monotonic() + seconds
    while True:
        now = outputs()
        if test(now):
            return now
        if time.monotonic() >= until:
            raise RuntimeError(message)
        time.sleep(.2)


def restore_args(before, now):
    args = []
    for name, old in before.items():
        if name not in now or name not in active(before):
            continue
        key = "output." + name + "."
        args.append(key + "enable")
        saved = current(old)
        mid = get_mode(now[name], saved["size"]["width"], saved["size"]["height"],
                       saved["refreshRate"])
        if mid is not None:
            args.append(key + "mode." + str(mid))
        args.extend([key + "scale." + str(old["scale"]),
                     key + f"position.{old['pos']['x']},{old['pos']['y']}"])
        if old.get("priority"):
            args.append(key + "priority." + str(old["priority"]))
    if not args:
        raise RuntimeError("No se encuentra ninguna de las pantallas originales")
    for name in (active(now) & before.keys()) - active(before):
        args.append("output." + name + ".disable")
    return args


def restored(before, now):
    if active(now) & before.keys() != active(before):
        return False
    for name in active(before):
        old, new = before[name], now[name]
        if any(old.get(k) != new.get(k) for k in ("pos", "scale", "priority")):
            return False
        mode = current(old)
        if get_mode(new, mode["size"]["width"], mode["size"]["height"],
                    mode["refreshRate"]) != new["currentModeId"]:
            return False
    return True


def recover():
    if not STATE.exists():
        return
    data = json.loads(STATE.read_text())
    before = data["outputs"]
    now = wait_for(lambda v: data["virtual"] not in v and active(before) <= v.keys(),
                   "KWin no restauró las salidas originales", 5)
    if not restored(before, now):
        doctor(*restore_args(before, now))
        wait_for(lambda v: restored(before, v), "Revisá la disposición de pantallas en KDE", 3)
    STATE.unlink()
    log("Disposición de pantallas restaurada")


def reply(stream):
    msg = stream.readline(512).decode().strip()
    if not msg or msg.startswith("ERROR"):
        raise RuntimeError(msg or "El servicio de pantalla se cerró sin responder")
    return msg


@contextlib.contextmanager
def connect():
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(8)
        sock.connect(drm.SOCKET)
        with sock.makefile("rb") as stream:
            yield sock, stream


def check_backend():
    with connect() as (sock, stream):
        sock.sendall(b"check\n")
        return reply(stream)


def select_virtual(name, mode, before):
    w, h, mhz, _ = mode
    def desired(o):
        return get_mode(o, w, h, mhz / 1000)
    now = wait_for(lambda v: name in v and desired(v[name]) is not None,
                   f"KDE no ofreció {w}x{h} a {mhz / 1000} Hz en {name}")
    if now.keys() - {name} != before.keys():
        raise RuntimeError("Se modificó la conexión de monitores durante el inicio")
    key = "output." + name + "."
    doctor(key + "enable", key + "mode." + str(desired(now[name])), key + "scale.1")
    def valid(v):
        return (name in active(v) and desired(v[name]) is not None
                and v[name]["currentModeId"] == desired(v[name]))
    now = wait_for(valid, "No se pudo activar la pantalla virtual")
    if now.keys() - {name} != before.keys():
        raise RuntimeError("Cambio externo de pantallas")
    # Apollo 0.4.8 numera las salidas según los planos activos de KMS.
    doctor(key + "priority.1", key + "position.0,0",
           *["output." + n + ".disable" for n in sorted(active(now) - {name})])
    wait_for(lambda v: active(v) == {name} and valid(v),
             "Quedó activa otra pantalla, se cancela la transmisión")


def kms_only(conn):
    enabled = {p.parent.name for p in drm.SYS.glob("card*-*/enabled")
               if p.read_text().strip() == "enabled" and "-Writeback-" not in p.parent.name}
    return enabled == {conn}


@contextlib.contextmanager
def session(mode):
    check_config()
    STATE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with STATE.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with exclusive(mode) as sock:
            yield sock


@contextlib.contextmanager
def exclusive(mode):
    recover()
    before = outputs()
    if not active(before):
        raise RuntimeError("Falta una pantalla física activa para la recuperación")
    for n in active(before):
        current(before[n])
    with connect() as (sock, stream):
        sock.sendall(("%d %d %d %d\n" % mode).encode())
        conn = reply(stream)
        if not re.fullmatch(r"card[0-9]+-" + drm.PORT_PATTERN, conn):
            raise RuntimeError("Respuesta inesperada del servicio")
        log(f"Servicio conectado en {conn}")
        name = conn.split("-", 1)[1]
        if name in before:
            raise RuntimeError("La pantalla elegida ya figuraba en KDE")
        try:
            with STATE.open("x") as f:
                json.dump({"virtual": name, "outputs": before}, f)
            select_virtual(name, mode, before)
            for _ in range(15):
                if kms_only(conn):
                    break
                time.sleep(.1)
            else:
                raise RuntimeError("KMS no confirmó la salida exclusiva")
            yield sock
        finally:
            # Volver a encender las salidas antes de retirar el EDID. El
            # perfil habitual de KWin se comprueba otra vez tras el hotplug.
            try:
                now = outputs()
                if active(before) - active(now):
                    doctor(*restore_args(before, now))
            except Exception as err:
                print("Reintento tras retirar el EDID:", err, file=sys.stderr)
            try:
                sock.shutdown(socket.SHUT_WR)
                if reply(stream) != "ok":
                    raise RuntimeError("No se confirmó la eliminación de la salida")
            finally:
                recover()


def parent_apollo():
    pid = os.getppid()
    while pid > 1:
        folder = Path("/proc") / str(pid)
        if re.fullmatch(r"apollo(?:-[0-9.]+)?", (folder / "comm").read_text().strip()):
            return pid
        pid = int((folder / "status").read_text().split("PPid:")[1].split()[0])
    raise RuntimeError("El comando de inicio debe ejecutarlo Apollo")


def stop_signal(*_):
    global STOP
    STOP = True


def ready():
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as notify:
        address = os.environ["NOTIFY_SOCKET"]
        notify.connect("\0" + address[1:] if address.startswith("@") else address)
        notify.send(b"READY=1")


def supervise(pid, mode):
    signal.signal(signal.SIGTERM, stop_signal)
    with contextlib.ExitStack() as stack:
        parent = os.pidfd_open(pid)
        stack.callback(os.close, parent)
        sock = stack.enter_context(session(mode))
        watch = [parent, sock]
        if STOP or select.select(watch, [], [], 0)[0]:
            raise RuntimeError("Apollo o el servicio se cerraron durante el arranque")
        log("KMS listo")
        ready()
        while not STOP and not select.select(watch, [], [], .25)[0]:
            pass


def start():
    check_config()
    info = {k: os.environ.get("APOLLO_CLIENT_" + k) for k in ("WIDTH", "HEIGHT", "FPS", "HDR")}
    log(f"Solicitud {info}")
    if str(info["HDR"]).lower() == "true":
        log("Cliente solicita HDR. La salida virtual solo anuncia SDR.")
    mode = mode_from_env(os.environ)
    pid = parent_apollo()
    log(f"Apollo pid={pid}, modo={mode[:3]}")
    env = [f"--setenv={k}" for k in ("WAYLAND_DISPLAY", "DISPLAY", "XDG_SESSION_TYPE",
                                     "XDG_CURRENT_DESKTOP") if os.environ.get(k)]
    subprocess.run(["systemd-run", "--user", "--collect", "--unit=" + UNIT,
                    "--service-type=notify", "--property=TimeoutStartSec=35",
                    "--property=TimeoutStopSec=25", *env, "/usr/bin/python3", "-B",
                    str(HERE), "supervise", str(pid), *map(str, mode)],
                   check=True, text=True, capture_output=True)


def stop():
    state = subprocess.run(["systemctl", "--user", "show", "-p", "ActiveState",
                            "--value", UNIT], text=True, capture_output=True)
    if state.stdout.strip() in {"activating", "active", "deactivating", "reloading"}:
        subprocess.run(["systemctl", "--user", "stop", UNIT], check=True)
    if STATE.exists():
        with STATE.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            recover()


def inventory():
    """Read-only card inventory. Does not open debugfs or the control socket."""
    driver, card, ports = drm.hardware()
    print(f"Config: {driver} / {card} / {', '.join(ports)}")
    for gpu in sorted(drm.SYS.glob("card[0-9]*")):
        if not re.fullmatch(r"card[0-9]+", gpu.name):
            continue
        name = (gpu / "device/driver").resolve().name
        renders = sorted(p.name for p in (gpu / "device/drm").glob("renderD*"))
        print(gpu.name, name, *renders)
        for conn in sorted(drm.SYS.glob(gpu.name + "-*")):
            port = conn.name.split("-", 1)[1]
            try:
                status = (conn / "status").read_text().strip()
                enabled = (conn / "enabled").read_text().strip()
            except FileNotFoundError:
                continue
            candidate = (re.fullmatch(drm.PORT_PATTERN, port) and
                         status == "disconnected" and enabled == "disabled")
            print(" ", port, status, enabled, "*" if candidate else "")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["list", "start", "stop", "check", "supervise", "test"])
    parser.add_argument("nums", nargs="*", type=int)
    args = parser.parse_args()
    if args.action == "list":
        inventory()
    elif args.action == "start":
        start()
    elif args.action == "stop":
        stop()
    elif args.action == "supervise":
        supervise(args.nums[0], tuple(args.nums[1:]))
    elif args.action == "test":
        print("Prueba de 8 segundos, con apagado temporal de monitores físicos.", flush=True)
        with session((1920, 1080, 60000, 1)):
            time.sleep(8)
        print("Pantallas restauradas.")
    else:
        check_config()
        print("Apollo sin salida fija incompatible.")
        for path in sorted(drm.SYS.glob("card*-DP-*/status")):
            print(path.parent.name, path.read_text().strip())
        if not Path(drm.SOCKET).is_socket():
            raise RuntimeError("Falta instalar el servicio. Ejecutá ./instalar")
        print("Conector disponible:", check_backend())
        print("KDE:", ", ".join(sorted(active(outputs()))))


if __name__ == "__main__":
    try:
        if len(sys.argv) > 1 and sys.argv[1] in ("start", "stop", "supervise"):
            log(sys.argv[1])
        main()
    except Exception as e:
        log(f"{type(e).__name__}: {e} {getattr(e, 'stderr', '')}")
        sys.exit("Apollo Virtual Display: " + str(e))
