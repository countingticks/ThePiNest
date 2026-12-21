"""One sample a minute for 7 days, kept in memory and written to disk in batches to spare the SD card."""

import threading
import time
from collections import deque
from pathlib import Path

KEEP = 7 * 24 * 3600
FLUSH_EVERY = 15 * 60
RANGES = {"1h": (3600, 60), "24h": (24 * 3600, 600), "7d": (KEEP, 3600)}  # seconds shown, seconds per point
FIELDS = ("temp", "cpu", "memory", "disk")


class History:
    def __init__(self, path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        self.lock = threading.Lock()
        self.samples = deque()     # (time, temp, cpu, memory, disk)
        self.unsaved = []
        self.flushed_at = clock()
        self._load()

    def _load(self):
        try:
            lines = self.path.read_text().splitlines()
        except OSError:
            return
        oldest, last = self.clock() - KEEP, 0
        for line in lines:
            try:
                t, *values = line.split(",")
                t = int(t)
                values = [float(v) if v else None for v in values]
            except ValueError:
                continue           # a line cut short by a power loss
            if len(values) == len(FIELDS) and t >= oldest and t > last:
                self.samples.append((t, *values))
                last = t
        if len(lines) > len(self.samples) + 24 * 60:
            self._write("".join(map(self._line, self.samples)), "w")

    @staticmethod
    def _line(sample):
        return ",".join("" if v is None else str(v) for v in sample) + "\n"

    def _write(self, text, mode):
        try:
            with open(self.path, mode) as f:
                f.write(text)
            return True
        except OSError as exc:
            print("can't save the history:", exc, flush=True)
            return False

    def add(self, values):
        now = int(self.clock())
        with self.lock:
            # Right after boot the clock can be behind until it syncs. Skip those samples.
            if self.samples and now <= self.samples[-1][0]:
                return
            sample = (now, *(values[f] for f in FIELDS))
            self.samples.append(sample)
            self.unsaved.append(sample)
            while self.samples[0][0] < now - KEEP:
                self.samples.popleft()
        if now - self.flushed_at >= FLUSH_EVERY:
            self.flush()

    def flush(self):
        with self.lock:
            text = "".join(map(self._line, self.unsaved))
            if not text or self._write(text, "a"):
                self.unsaved = []
            self.flushed_at = self.clock()

    def get(self, name):
        """Averages per step, from the step the period starts in. A step without samples is left out, so the graph can show the gap."""
        length, step = RANGES[name]
        now = self.clock()
        buckets = {}
        with self.lock:
            for sample in reversed(self.samples):
                if sample[0] // step < (now - length) // step:
                    break
                buckets.setdefault(sample[0] // step, []).append(sample)

        def mean(values, digits):
            values = [v for v in values if v is not None]
            return round(sum(values) / len(values), digits) if values else None

        points = []
        for key in sorted(buckets):
            t, temp, cpu, memory, disk = zip(*buckets[key])
            points.append([mean(t, 0), mean(temp, 1), mean(cpu, 1), mean(memory, 0), mean(disk, 0)])
        return {"range": name, "now": now, "length": length, "step": step, "points": points}
