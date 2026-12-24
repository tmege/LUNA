"""Heat, load and power of the computer, measured while Luna is open. Nothing leaves the computer.

One measure every 10 seconds, one line a minute in memory/monitor/<month>.csv. No administrator rights: what a system does not
give is left empty. A graphics card at 100 % is normal while the model writes, so it never causes a warning by itself.
"""
import csv
import ctypes as c
import datetime
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

MAC = sys.platform == "darwin"
FOLDER = Path(__file__).resolve().parent.parent / "memory" / "monitor"
PERIOD = 10  # seconds
FIELDS = ["cpu", "gpu", "memory", "temperature", "watts", "battery"]
UNITS = {"cpu": "%", "gpu": "%", "memory": "%", "temperature": "°C", "watts": " W", "battery": "%"}
NAMES = {"cpu": "Processor (CPU) used", "gpu": "Graphics (GPU) used", "memory": "Memory used", "temperature": "Chip temperature",
         "watts": "Power of the whole computer", "battery": "Battery"}
CONFIRM = 3  # measures in a row before a warning starts or ends: a short peak is not a problem


def output(*command):
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def number(pattern, text, scale=1.0):
    m = re.search(pattern, text)
    return float(m[1]) * scale if m else None


class Mac:
    """Sensors of a Mac with an Apple chip."""

    def __init__(self):
        self.system = c.CDLL("/usr/lib/libSystem.dylib")
        self.system.mach_host_self.restype = c.c_uint
        self.host = self.system.mach_host_self()
        self.ticks = None
        self.cf = c.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        self.io = c.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
        try:
            self.sensors = self.find_sensors()
        except (AttributeError, ValueError):  # not a public interface: a new macOS may remove it
            self.sensors = []
        try:
            objc = c.CDLL("/usr/lib/libobjc.A.dylib")
            c.CDLL("/System/Library/Frameworks/Foundation.framework/Foundation")
            for f in (objc.objc_getClass, objc.sel_registerName):
                f.restype, f.argtypes = c.c_void_p, [c.c_char_p]
            send = lambda kind: c.cast(objc.objc_msgSend, c.CFUNCTYPE(kind, c.c_void_p, c.c_void_p))
            process = send(c.c_void_p)(objc.objc_getClass(b"NSProcessInfo"), objc.sel_registerName(b"processInfo"))
            state = objc.sel_registerName(b"thermalState")
            self.thermal = lambda: send(c.c_long)(process, state)
        except (OSError, AttributeError):
            self.thermal = lambda: 0

    def find_sensors(self):
        cf, io, P = self.cf, self.io, c.c_void_p
        for f, result, args in (
                (cf.CFStringCreateWithCString, P, [P, c.c_char_p, c.c_uint32]), (cf.CFNumberCreate, P, [P, c.c_int, P]),
                (cf.CFDictionaryCreate, P, [P, P, P, c.c_long, P, P]), (cf.CFArrayGetCount, c.c_long, [P]), (cf.CFRelease, None, [P]),
                (cf.CFArrayGetValueAtIndex, P, [P, c.c_long]), (cf.CFStringGetCString, c.c_bool, [P, c.c_char_p, c.c_long, c.c_uint32]),
                (io.IOHIDEventSystemClientCreate, P, [P]), (io.IOHIDEventSystemClientSetMatching, c.c_int, [P, P]),
                (io.IOHIDEventSystemClientCopyServices, P, [P]), (io.IOHIDServiceClientCopyProperty, P, [P, P]),
                (io.IOHIDServiceClientCopyEvent, P, [P, c.c_int64, c.c_int32, c.c_int64]), (io.IOHIDEventGetFloatValue, c.c_double, [P, c.c_int32])):
            f.restype, f.argtypes = result, args
        text = lambda s: cf.CFStringCreateWithCString(None, s, 0x08000100)
        integer = lambda n: cf.CFNumberCreate(None, 3, c.byref(c.c_int32(n)))
        keys, values = (P * 2)(text(b"PrimaryUsagePage"), text(b"PrimaryUsage")), (P * 2)(integer(0xFF00), integer(5))  # temperature
        wanted = cf.CFDictionaryCreate(None, keys, values, 2, c.addressof(P.in_dll(cf, "kCFTypeDictionaryKeyCallBacks")),
                                       c.addressof(P.in_dll(cf, "kCFTypeDictionaryValueCallBacks")))
        client = io.IOHIDEventSystemClientCreate(None)
        if not client:
            return []
        io.IOHIDEventSystemClientSetMatching(client, wanted)
        found, product, chip = io.IOHIDEventSystemClientCopyServices(client), text(b"Product"), []
        for i in range(cf.CFArrayGetCount(found) if found else 0):
            service, name = cf.CFArrayGetValueAtIndex(found, i), c.create_string_buffer(100)
            if p := io.IOHIDServiceClientCopyProperty(service, product):
                cf.CFStringGetCString(p, name, 100, 0x08000100)
                cf.CFRelease(p)
            if re.search(rb"tdie|(ACC|GPU|SOC) MTR", name.value):
                chip.append(service)
        return chip

    def temperature(self):
        """The hottest point of the chip."""
        found = []
        for service in self.sensors:
            if event := self.io.IOHIDServiceClientCopyEvent(service, 15, 0, 0):
                found.append(self.io.IOHIDEventGetFloatValue(event, 15 << 16))
                self.cf.CFRelease(event)
        found = [t for t in found if 5 < t < 130]
        return max(found) if found else None

    def sysctl(self, name):
        value, size = c.c_int(), c.c_size_t(4)
        return None if self.system.sysctlbyname(name, c.byref(value), c.byref(size), None, 0) else value.value

    def cpu(self):
        now, count = (c.c_uint * 4)(), c.c_uint(4)
        if self.system.host_statistics(self.host, 3, now, c.byref(count)):
            return None
        before, self.ticks = self.ticks, list(now)  # user, system, idle, nice
        if not before:
            return None
        spent = [(a - b) % 2 ** 32 for a, b in zip(self.ticks, before)]
        return 100 * (1 - spent[2] / sum(spent)) if sum(spent) else None

    def read(self):
        free = self.sysctl(b"kern.memorystatus_level")
        battery = output("/usr/bin/pmset", "-g", "batt")
        return {"cpu": self.cpu(), "gpu": number(r'"Device Utilization %"=(\d+)', output("/usr/sbin/ioreg", "-rd1", "-c", "IOAccelerator")),
                "memory": None if free is None else 100 - free, "temperature": self.temperature(),
                "watts": number(r'"SystemLoad"=(\d{1,7})\b', output("/usr/sbin/ioreg", "-rn", "AppleSmartBattery"), 0.001),
                "battery": number(r"(\d+)%", battery), "unplugged": "discharging" in battery,
                "hot": self.thermal() >= 2, "full": self.sysctl(b"kern.memorystatus_vm_pressure_level") == 4}


class Linux:
    """Also Windows, seen from WSL: it gives no temperature of the processor there."""

    def __init__(self, root="/"):
        self.root, self.ticks, self.nvidia = Path(root), None, shutil.which("nvidia-smi")

    def text(self, path):
        try:
            return (self.root / path).read_text()
        except (OSError, UnicodeDecodeError):
            return ""

    def cpu(self):
        times = [int(n) for n in self.text("proc/stat").split("\n")[0].split()[1:9]]
        before, self.ticks = self.ticks, times
        if not before or len(times) < 5:
            return None
        spent = [a - b for a, b in zip(times, before)]
        return 100 * (1 - (spent[3] + spent[4]) / sum(spent)) if sum(spent) > 0 else None

    def temperature(self):
        found = []
        for folder in self.root.glob("sys/class/hwmon/hwmon*"):
            if self.text(folder / "name").strip() in ("coretemp", "k10temp", "zenpower", "cpu_thermal"):
                found += [self.text(p) for p in folder.glob("temp*_input")]
        if not found:
            found = [self.text(z / "temp") for z in self.root.glob("sys/class/thermal/thermal_zone*") if re.search("cpu|pkg|soc", self.text(z / "type"), re.I)]
        found = [int(t) / 1000 for t in found if t.strip().isdigit()]
        found = [t for t in found if 5 < t < 130]
        return max(found) if found else None

    def read(self):
        memory = self.text("proc/meminfo")
        total, free = number(r"MemTotal:\s+(\d+)", memory), number(r"MemAvailable:\s+(\d+)", memory)
        used = 100 * (1 - free / total) if total and free is not None else None
        gpu = watts = None
        temperature = self.temperature()
        if self.nvidia:
            parts = output(self.nvidia, "--query-gpu=utilization.gpu,temperature.gpu", "--format=csv,noheader,nounits").split("\n")[0].split(",")
            if len(parts) == 2:
                gpu, card = (float(p) if p.strip().isdigit() else None for p in parts)
                temperature = max((t for t in (temperature, card) if t is not None), default=None)
        battery, unplugged = None, False
        for supply in self.root.glob("sys/class/power_supply/BAT*"):
            level, power = self.text(supply / "capacity").strip(), self.text(supply / "power_now").strip()
            unplugged = self.text(supply / "status").strip() == "Discharging"
            battery = float(level) if level.isdigit() else None
            watts = int(power) / 1e6 if unplugged and power.isdigit() and int(power) else None
        return {"cpu": self.cpu(), "gpu": gpu, "memory": used, "temperature": temperature, "watts": watts, "battery": battery,
                "unplugged": unplugged, "hot": False, "full": used is not None and used >= 96}


def problems(m):
    """What deserves a warning, in plain words: {name: message}."""
    found, heat = {}, m.get("temperature")
    if m.get("hot") or (heat or 0) >= 100:
        found["heat"] = "Your computer is very hot" + (f" ({heat:.0f}°C)" if heat else "") + ". Let it breathe, or take a break."
    if m.get("full"):
        found["memory"] = f"The memory is almost full ({m['memory']:.0f}%). Close some applications."
    if (m.get("cpu") or 0) >= 92:
        found["cpu"] = f"The processor is at its maximum ({m['cpu']:.0f}%). An application may be stuck."
    if m.get("unplugged") and m.get("battery") is not None and m["battery"] <= 15:
        found["battery"] = f"Battery low ({m['battery']:.0f}%). Plug the computer in: Luna uses a lot of power."
    return found


class Monitor:
    def __init__(self, source=None, folder=None):
        self.source, self.folder = source, folder or FOLDER
        self.now, self.minute, self.stamp = {}, [], time.time()
        self.active, self.count, self.news = {}, {}, []  # warnings shown; measures in a row; warnings not printed yet
        self.lock = threading.Lock()

    def start(self):
        threading.Thread(target=self.work, daemon=True).start()

    def work(self):
        try:
            self.source = self.source or (Mac() if MAC else Linux())
            self.source.read()  # the load of the processor is a difference between two readings
            time.sleep(1)
        except Exception:
            return  # measuring must never disturb the conversation
        while True:
            try:
                self.measure()
            except Exception:
                pass
            time.sleep(PERIOD)

    def measure(self):
        m = self.source.read()
        found = problems(m)
        with self.lock:
            self.now = m
            for name in {*found, *self.active}:
                # Counts the measures that contradict what is displayed.
                self.count[name] = self.count.get(name, 0) + 1 if (name in found) != (name in self.active) else 0
                if self.count[name] >= CONFIRM or (name == "battery" and name in found and name not in self.active):
                    self.count[name] = 0
                    if name in found:
                        self.news.append(found[name])
                    else:
                        del self.active[name]
                        continue
                elif name not in self.active:
                    continue
                self.active[name] = found.get(name, self.active.get(name))
            for name in set(self.count) - set(found) - set(self.active):
                del self.count[name]
            self.minute.append(m)
        if time.time() - self.stamp >= 60:
            self.save()

    def save(self):
        """One line a minute: averages, and the highest temperature. Two Luna windows do not write twice."""
        with self.lock:
            rows, self.minute, self.stamp = self.minute, [], time.time()
        path = self.folder / f"{datetime.date.today():%Y-%m}.csv"
        if not rows or (path.exists() and time.time() - path.stat().st_mtime < 50):
            return
        line = [f"{datetime.datetime.now():%Y-%m-%d %H:%M}"]
        for f in FIELDS:
            values = [r[f] for r in rows if r.get(f) is not None]
            line.append(f"{max(values) if f == 'temperature' else sum(values) / len(values):.0f}" if values else "")
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        new = not path.exists()
        with open(path, "a", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["time", *FIELDS])
            w.writerow(line)

    def announcements(self):
        with self.lock:
            news, self.news = self.news, []
        return news

    def short(self):
        """For the status bar."""
        m = self.now
        return " · ".join(f"{m[k]:.0f}{UNITS[k]}" for k in ("temperature", "watts") if m.get(k) is not None)

    def history(self, days):
        first, rows = datetime.date.today() - datetime.timedelta(days=days - 1), []
        for path in sorted(self.folder.glob("*.csv")):
            if path.stem >= f"{first:%Y-%m}":
                with open(path, encoding="utf-8", newline="") as f:
                    rows += [r for r in csv.DictReader(f) if (r.get("time") or "") >= str(first)]
        return rows

    def report(self, days=1):
        """Text for the model: now, then a summary of each day."""
        days = min(max(int(days or 1), 1), 366)
        m = self.now
        if not m:
            return "No measure yet: they start a few seconds after Luna opens."
        out = ["Now (while you are answering, a busy graphics card is normal):"]
        out += [f"- {NAMES[k]}: {m[k]:.0f}{UNITS[k]}" for k in FIELDS if m.get(k) is not None]
        missing = [NAMES[k] for k in FIELDS if m.get(k) is None and k != "battery"]
        if missing:
            out.append(f"- Not given by this computer: {', '.join(missing)}")
        out.append("Warnings: " + (" ".join(self.active.values()) or "none"))
        table = {}
        for r in self.history(days):
            table.setdefault(r["time"][:10], []).append(r)
        out.append(f"History, only while Luna was open ({len(table)} day{'s' if len(table) != 1 else ''} with measures):")
        for day, rows in list(table.items())[-31:]:
            parts = []
            for k in FIELDS[:-1]:
                values = [float(r[k]) for r in rows if re.fullmatch(r"\d+(\.\d+)?", r.get(k) or "")]
                if values:
                    parts.append(f"{NAMES[k].split(' (')[0].lower()} average {sum(values) / len(values):.0f}{UNITS[k]}, highest {max(values):.0f}{UNITS[k]}")
                if values and k == "watts":
                    parts.append(f"energy about {sum(values) / 60:.0f} Wh")
            out.append(f"- {day}, {len(rows)} min measured: " + "; ".join(parts))
        return "\n".join(out)


current = None  # started by the interface


def start():
    global current
    current = Monitor()
    current.start()
    return current
