import contextlib
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

import avd
import drm
import registrar


class Pipe:
    """Doble de la conexión local para pruebas sin red ni systemd."""
    def __init__(self, rx, tx):
        self.rx = os.fdopen(rx, "rb", buffering=0)
        self.tx = os.fdopen(tx, "wb", buffering=0)

    def fileno(self):
        return self.rx.fileno()

    def settimeout(self, seconds):
        pass

    def sendall(self, data):
        self.tx.write(data)

    def recv(self, count):
        return self.rx.read(count)

    def makefile(self, mode):
        return self.rx

    def shutdown(self, how):
        self.tx.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.rx.close()
        self.tx.close()


def pipe_pair():
    a, b = os.pipe()
    c, d = os.pipe()
    return Pipe(a, d), Pipe(c, b)


class Timings(unittest.TestCase):
    def test_sdr(self):
        for w, h, hz in [(1920, 1080, 60), (1920, 1080, 59.94), (3840, 2160, 60),
                         (2560, 1440, 144), (1920, 1080, 240), (1280, 800, 90),
                         (2400, 1080, 120), (1080, 2400, 60),
                         (2280, 1080, 120), (1080, 2280, 120)]:
            with self.subTest(w=w, h=h, hz=hz):
                block = drm.edid(w, h, round(1000*hz), 1234)
                self.assertEqual(len(block), 128)
                self.assertEqual(sum(block) % 256, 0)
                d = block[54:72]
                self.assertEqual(d[2] + (d[4] >> 4)*256, w)
                self.assertEqual(d[5] + (d[7] >> 4)*256, h)
                actual = (int.from_bytes(d[:2], "little") * 10000 /
                          ((w+d[3])*(h+d[6]+(d[7] & 15)*256)))
                self.assertAlmostEqual(actual, hz, delta=.01)
                if shutil.which("edid-decode"):
                    proc = subprocess.run(["edid-decode", "--check"], input=block, capture_output=True)
                    self.assertEqual(proc.returncode, 0, proc.stdout.decode())

    def test_environment(self):
        env = {"APOLLO_CLIENT_WIDTH": "1920", "APOLLO_CLIENT_HEIGHT": "1080",
               "APOLLO_CLIENT_FPS": "59.940", "APOLLO_CLIENT_UUID": "abc"}
        m = avd.mode_from_env(env)
        self.assertEqual(m[:3], (1920, 1080, 59940))
        self.assertEqual(avd.mode_from_env(env), m)
        self.assertNotEqual(avd.mode_from_env(dict(env, APOLLO_CLIENT_UUID="def"))[-1], m[-1])

    def test_fps_comma(self):
        env = {"APOLLO_CLIENT_WIDTH": "2280", "APOLLO_CLIENT_HEIGHT": "1080",
               "APOLLO_CLIENT_FPS": "119,880"}
        self.assertEqual(avd.mode_from_env(env)[:3], (2280, 1080, 119880))

    def test_reject(self):
        for m in [(3840, 2160, 120000), (0, 1080, 60000), (1920, 1080, 0),
                  (4096, 2160, 60000), (1920, 1080, 240001)]:
            with self.assertRaises(ValueError):
                drm.edid(*m, 1)

    def test_bad_request(self):
        a, b = pipe_pair()
        with a, b, patch.object(drm, "available") as check:
            a.sendall(b"../DP-2 123 456 789\n")
            with self.assertRaises(ValueError):
                drm.serve(b)
            check.assert_not_called()


def monitor(priority, x=0):
    return dict(connected=True, enabled=True, currentModeId="1", pos=dict(x=x, y=0),
                priority=priority, scale=1, modes=[dict(id="1", refreshRate=60,
                                                        size=dict(width=1920, height=1080))])


class FakeHost(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for obj, key, val in [(drm, "HARDWARE", root/"hardware.json"),
                              (avd, "CONFIG", root), (drm, "SYS", root/"sys"),
                              (drm, "DEBUG", root/"debug"), (avd, "STATE", root/"state.json")]:
            self.enterContext(patch.object(obj, key, val))
        (root/"sunshine.conf").write_text("adapter_name = /dev/dri/renderD128\n")
        (drm.SYS/"card1/device").mkdir(parents=True)
        (drm.SYS/"card1/device/driver").symlink_to(root/"amdgpu")
        for port in ("DP-1", "DP-3"):
            c = drm.SYS / ("card1-" + port)
            d = drm.DEBUG / "1" / port
            c.mkdir()
            d.mkdir(parents=True)
            (c/"status").write_text("disconnected")
            (c/"enabled").write_text("disabled")
            (d/"force").write_text("unspecified")
            (d/"edid_override").write_bytes(b"")
        self.before = {"DP-2": monitor(1), "HDMI-A-1": monitor(2, 1920)}
        self.screens = copy.deepcopy(self.before)
        self.enterContext(patch.object(avd, "doctor", self.doctor))
        self.enterContext(patch.object(avd, "connect", self.connection))
        self.enterContext(patch.object(drm, "hotplug", self.plug))
        self.mode = (1920, 1080, 60000, 1)

    def plug(self, gpu, debug):
        conn = drm.SYS / (gpu.name + "-" + debug.name)
        if (conn/"status").read_text() == "on":
            self.screens[debug.name] = monitor(3)
            (conn/"enabled").write_text("enabled")
        else:
            self.screens.pop(debug.name, None)
            (conn/"enabled").write_text("disabled")

    def doctor(self, *args):
        if args == ("-j",):
            return json.dumps({"outputs": [dict(o, name=n) for n, o in self.screens.items()]})
        for a in args:
            _, name, action, *v = a.split(".")
            o = self.screens[name]
            if action in ("enable", "disable"):
                o["enabled"] = action == "enable"
            elif action == "priority":
                o["priority"] = int(v[0])
            elif action == "position":
                o["pos"] = dict(zip(["x", "y"], map(int, v[0].split(","))))
            elif action == "mode":
                o["currentModeId"] = v[0]
            elif action == "scale":
                o["scale"] = float(".".join(v))
            else:
                raise AssertionError(action)

    @contextlib.contextmanager
    def connection(self):
        a, b = pipe_pair()
        errors = []
        def worker():
            with b:
                try:
                    drm.serve(b)
                except Exception as exc:
                    errors.append(exc)
        t = threading.Thread(target=worker, daemon=True)
        t.start()
        try:
            a.settimeout(2)
            with a, a.makefile("rb") as f:
                yield a, f
        finally:
            t.join(2)
            self.assertFalse(t.is_alive())
            self.assertEqual(errors, [])

    def test_artemis_hdr_sdr_start(self):
        for width, height in [("2280", "1080"), ("1080", "2280")]:
            env = {"APOLLO_CLIENT_WIDTH": width, "APOLLO_CLIENT_HEIGHT": height,
                   "APOLLO_CLIENT_FPS": "120,000", "APOLLO_CLIENT_HDR": "true"}
            with patch.dict(os.environ, env), patch.object(avd, "parent_apollo", return_value=42), \
                 patch.object(avd.subprocess, "run") as cmd:
                avd.start()
                self.assertEqual(cmd.call_args.args[0][-5:-1], ["42", width, height, "120000"])

    def test_check(self):
        self.assertEqual(avd.check_backend(), "card1-DP-1")
        self.assertEqual(self.before, self.screens)

    def test_custom_gpu_and_dp(self):
        link = drm.SYS / "card1/device/driver"
        link.unlink()
        link.symlink_to(avd.CONFIG / "i915")
        (drm.SYS/"card1-DP-1").rename(drm.SYS/"card1-DP-7")
        (drm.DEBUG/"1/DP-1").rename(drm.DEBUG/"1/DP-7")
        drm.HARDWARE.write_text(json.dumps(dict(driver="i915", card="card1", ports=["DP-7"])))
        with avd.session(self.mode):
            self.assertEqual(avd.active(self.screens), {"DP-7"})
        self.assertEqual(self.before, self.screens)

    def test_ambiguous_gpu(self):
        (drm.SYS/"card2/device").mkdir(parents=True)
        (drm.SYS/"card2/device/driver").symlink_to(avd.CONFIG/"amdgpu")
        with self.assertRaises(RuntimeError):
            drm.available()
        drm.HARDWARE.write_text(json.dumps(dict(driver="amdgpu", card="card1", ports=["DP-3"])))
        self.assertEqual(avd.check_backend(), "card1-DP-3")

    def test_config_rejects_paths(self):
        for key, content in [("card", "../card1"), ("ports", ["../DP-2"]), ("ports", []),
                             ("ports", ["eDP-1"]), ("driver", "/tmp/other"), ("unknown", 0)]:
            cfg = dict(driver="amdgpu", card="auto", ports=["DP-1"])
            cfg[key] = content
            drm.HARDWARE.write_text(json.dumps(cfg))
            with self.assertRaises(ValueError):
                drm.available()

    def test_busy(self):
        (drm.SYS/"card1-DP-1/status").write_text("connected")
        self.assertEqual(avd.check_backend(), "card1-DP-3")
        (drm.DEBUG/"1/DP-3/edid_override").write_bytes(b"foreign")
        with self.assertRaises(RuntimeError):
            drm.available()

    def test_undo(self):
        with avd.session(self.mode):
            self.assertEqual(avd.active(self.screens), {"DP-1"})
            self.assertTrue(avd.STATE.exists())
            self.screens["DP-2"]["pos"]["x"] = 500
        self.assertFalse(avd.STATE.exists())
        self.assertEqual(self.before, self.screens)
        self.assertEqual((drm.DEBUG/"1/DP-1/edid_override").read_bytes(), b"reset")
        self.assertEqual((drm.SYS/"card1-DP-1/status").read_text(), "detect")

    def test_wrong_mode(self):
        with patch.object(avd.time, "monotonic", side_effect=range(0,100,10)), \
             patch.object(avd, "doctor", wraps=self.doctor) as calls:
            with self.assertRaisesRegex(RuntimeError, "KDE no ofreció"):
                with avd.session((2560, 1440, 144000, 1)):
                    self.fail("No debe transmitir")
        self.assertFalse(any(".disable" in x for c in calls.call_args_list for x in c.args))
        self.assertEqual(self.before, self.screens)

    def test_simultaneous(self):
        with avd.session(self.mode):
            with self.assertRaises(BlockingIOError):
                with avd.session(self.mode):
                    self.fail("Dos sesiones a la vez")
            self.assertEqual(avd.active(self.screens), {"DP-1"})
        self.assertEqual(self.before, self.screens)

    def test_apollo_crash(self):
        with subprocess.Popen(["/usr/bin/sleep", "10"]) as child:
            try:
                with patch.object(avd, "ready", child.kill), patch.object(avd.signal, "signal"):
                    avd.supervise(child.pid, self.mode)
                self.assertLess(child.wait(), 0)
                self.assertEqual(self.before, self.screens)
            finally:
                child.kill()

    def test_aborted_start(self):
        with patch.object(avd, "kms_only", return_value=False), patch.object(avd.time, "sleep"):
            with self.assertRaisesRegex(RuntimeError, "KMS"):
                with avd.session(self.mode):
                    self.fail("No debe transmitir")
        self.assertEqual(self.before, self.screens)
        self.assertFalse(avd.STATE.exists())

    def test_abrupt_socket_close(self):
        with self.connection() as (a, f):
            a.sendall(b"1920 1080 60000 1\n")
            self.assertEqual(avd.reply(f), "card1-DP-1")
        self.assertEqual(avd.active(self.screens), set(self.before))

    def test_pinned_output(self):
        (avd.CONFIG/"sunshine.conf").write_text("output_name = 1\n")
        with self.assertRaises(RuntimeError):
            avd.check_config()

    def test_registration(self):
        data = {"version": 2, "apps": [{"name": "Desktop"}], "env": {"PATH": "foo"}}
        p = avd.CONFIG / "apps.json"
        p.write_text(json.dumps(data))
        registrar.register(p)
        registrar.register(p)
        self.assertEqual(len(json.loads(p.read_text())["apps"]), 2)
        self.assertEqual(len(list(p.parent.glob("*.bak"))), 1)
        registrar.register(p, remove=True)
        self.assertEqual(json.loads(p.read_text()), data)
