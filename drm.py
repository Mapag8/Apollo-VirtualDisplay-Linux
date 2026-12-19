"""Backend DRM para Apollo. systemd entrega un socket conectado por stdin.
No recibe rutas ni bloques EDID del proceso de usuario.
"""
import contextlib
import json
import os
from pathlib import Path
import re
import signal
import socket
import struct
import sys

SYS = Path("/sys/class/drm")
DEBUG = Path("/sys/kernel/debug/dri")
HARDWARE = Path(__file__).resolve().with_name("hardware.json")
PORT_PATTERN = r"DP-[1-9][0-9]?"
DRIVERS = ("amdgpu", "i915", "xe", "nouveau", "nvidia")
SOCKET = "/run/apollo-vdisplay.sock"


def edid(width, height, mhz, serial):
    """EDID 1.4, una temporización preferida con blanking reducido, SDR."""
    if not (320 <= width <= 4095 and 200 <= height <= 4095 and
            24000 <= mhz <= 240000 and 1 <= serial <= 0xffffffff):
        raise ValueError("Modo fuera de rango (320–4095 × 200–4095, 24–240 Hz)")
    # Temporización progresiva inspirada en CVT-RBv2. Al menos 460 µs
    # de intervalo vertical, 8 líneas de sincronismo y al menos 6 de back porch.
    hblank = 80
    vblank = max(15, (460 * mhz * height) // (10**9 - 460 * mhz) + 1)
    front = min(vblank - 14, 63)
    clock = round((width + hblank) * (height + vblank) * mhz / 10**7)
    if not 1 <= clock <= 65535:
        raise ValueError("Excede los límites de EDID base. Probá menos Hz o resolución.")
    block = bytearray(128)
    block[:8] = bytes.fromhex("00 ff ff ff ff ff ff 00")
    block[8:10] = (1 << 10 | 16 << 5 | 12).to_bytes(2, "big")  # APL
    struct.pack_into("<HI", block, 10, 1, serial)
    block[16:20] = bytes([1, 36, 1, 4])
    mmx, mmy = round(width * 0.25), round(height * 0.25)
    block[20:25] = bytes([0xa5, round(mmx/10), round(mmy/10), 120, 6])
    block[25:35] = bytes.fromhex("ee 91 a3 54 4c 99 26 0f 50 54")
    block[38:54] = bytes([1, 1] * 8)

    def pair(a, b):
        return bytes([a & 255, b & 255, ((a >> 8) << 4) | (b >> 8)])

    block[54:72] = (struct.pack("<H", clock) + pair(width, hblank) +
                    pair(height, vblank) + bytes([8, 32, ((front & 15) << 4) | 8,
                                                 (front >> 4) << 2]) +
                    pair(mmx, mmy) + bytes([0, 0, 0x1a]))
    block[72:90] = b"\0\0\0\xfc\0Apollo Linux\n"
    block[90:108] = b"\0\0\0\xff\0" + f"{serial:08X}\n    ".encode()
    block[108:126] = b"\0\0\0\x10\0" + bytes(13)
    block[127] = -sum(block[:127]) & 255
    assert len(block) == 128
    return bytes(block)


def hardware():
    if not HARDWARE.exists():
        return "amdgpu", "auto", ["DP-1", "DP-3"]
    data = json.loads(HARDWARE.read_text())
    if not isinstance(data, dict) or set(data) != {"driver", "card", "ports"}:
        raise ValueError("hardware.json needs exactly driver, card and ports")
    driver, card, ports = data["driver"], data["card"], data["ports"]
    if driver not in DRIVERS or not isinstance(card, str) or not re.fullmatch(r"auto|card[0-9]+", card):
        raise ValueError("Invalid DRM driver or card")
    if not isinstance(ports, list) or not 1 <= len(ports) <= 16 or not all(
            isinstance(port, str) and re.fullmatch(PORT_PATTERN, port) for port in ports):
        raise ValueError("Expected 1–16 external DisplayPort names, e.g. DP-2")
    return driver, card, ports


def available():
    driver, card, ports = hardware()
    gpus = [g for g in SYS.glob("card[0-9]*") if re.fullmatch(r"card[0-9]+", g.name)
            and (card == "auto" or g.name == card)
            and (g / "device/driver").resolve().name == driver]
    if len(gpus) != 1:
        raise RuntimeError(f"Found {len(gpus)} GPUs for {driver}/{card}. Check hardware.json")
    gpu = gpus[0]
    for port in ports:
        conn = SYS / f"{gpu.name}-{port}"
        debug = DEBUG / gpu.name[4:] / port
        if not conn.is_dir() or not debug.is_dir():
            continue
        try:
            if ((conn / "status").read_text().strip() == "disconnected" and
                    (conn / "enabled").read_text().strip() == "disabled" and
                    (debug / "force").read_text().strip() == "unspecified" and
                    not (debug / "edid_override").read_bytes() and
                    os.access(debug / "edid_override", os.W_OK) and
                    os.access(conn / "status", os.W_OK)):
                return gpu, conn, debug
        except FileNotFoundError:
            continue
    raise RuntimeError(f"No free DP with writable EDID override on {gpu.name} for {ports}")


def write(path, data):
    with path.open("wb", buffering=0) as f:
        if f.write(data) != len(data):
            raise OSError(f"Escritura incompleta en {path}")


def hotplug(gpu, debug):
    # El atributo status de DRM ya fuerza un sondeo. Avisar además a KWin.
    try:
        write(debug / "trigger_hotplug", b"1\n")
    except OSError:
        try:
            write(gpu / "uevent", b"change HOTPLUG=1")
        except OSError as exc:
            print(f"Aviso de hotplug: {exc}", file=sys.stderr)


@contextlib.contextmanager
def lease(mode):
    blob = edid(*mode)
    gpu, conn, debug = available()
    override = debug / "edid_override"
    status = conn / "status"
    write(override, blob)
    try:
        write(status, b"on")
        hotplug(gpu, debug)
        yield conn.name
    finally:
        try:
            write(override, b"reset")
        finally:
            try:
                write(status, b"detect")
            finally:
                hotplug(gpu, debug)


def serve(sock):
    sock.settimeout(4)
    request = sock.makefile("rb").readline(64)
    if request == b"check\n":
        sock.sendall(available()[1].name.encode() + b"\n")
        return
    if not re.fullmatch(rb"[0-9]{3,4} [0-9]{3,4} [0-9]{5,6} [0-9]{1,10}\n", request):
        raise ValueError("Petición inválida")
    with lease(tuple(map(int, request.split()))) as name:
        sock.sendall(name.encode() + b"\n")
        sock.settimeout(None)
        sock.recv(1)  # EOF incluso si muere el supervisor de usuario
    with contextlib.suppress(OSError):
        sock.sendall(b"ok\n")


if __name__ == "__main__":
    if os.getuid() != 0:
        sys.exit("Este módulo se ejecuta con el servicio de sistema.")
    with socket.socket(fileno=0) as client:
        signal.signal(signal.SIGTERM, lambda *_: client.shutdown(socket.SHUT_RD))
        try:
            serve(client)
        except Exception as err:
            with contextlib.suppress(OSError):
                client.sendall(f"ERROR {err}\n".encode())
            raise
