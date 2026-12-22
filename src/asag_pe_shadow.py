"""Opt-in RA periodic-error model; no motor or GPIO calls."""
import math
import numpy as np

SOLAR_DAY_S = 86400.0

def worm_parameters(cpr, worm):
    if type(cpr) is not int or type(worm) is not int or not 0 < worm < cpr <= 0xffffff:
        return None
    teeth = cpr / worm
    if not 20 <= teeth <= 1440:
        return None
    return {"ra_cpr": cpr, "ra_worm_steps": worm, "ra_ratio": teeth,
            "ra_worm_period_s": SOLAR_DAY_S * worm / cpr}

class ShadowPE:
    """Learn a fixed-period sinusoid of estimated uncorrected demand in pulse-ms."""
    def __init__(self, period_s):
        if not math.isfinite(period_s) or not 60 <= period_s <= 4320:
            raise ValueError("invalid worm period")
        self.period = period_s
        self.reset()

    def reset(self):
        self.start = None
        self.last = None
        self.applied_ms = 0.0
        self.points = []
        self.next_fit = 1
        self.stage = 0
        self.stage_gain = 0.0
        self.model = None
        self.validation = None

    def applied(self, axis, direction, milliseconds):
        if axis == "RA":
            self.applied_ms += direction * milliseconds

    def basis(self, t, harmonic=True):
        t = np.asarray(t, dtype=float)
        theta = 2 * np.pi * t
        v = [np.ones_like(t), t]
        if harmonic:
            v += [np.cos(theta), np.sin(theta)]
        return np.column_stack(v)

    def observe(self, now, error_ms):
        if not math.isfinite(error_ms):
            return
        if self.last is not None and now - self.last > 12:
            self.reset()
        if self.start is None:
            self.start = now
        if self.last is not None and now - self.last < 1.9:
            return
        self.last = now
        t = (now - self.start) / self.period
        if self.stage == 3:
            return
        self.points.append((t, error_ms + self.applied_ms))
        if t < self.next_fit:
            return
        edge = self.next_fit
        self.next_fit += 1
        data = np.asarray(self.points)
        self.points = [tuple(row) for row in data[data[:, 0] >= edge - 3]]
        data = data[(data[:, 0] >= edge - min(self.stage + 1, 3)) & (data[:, 0] < edge)]
        newest = data[data[:, 0] >= edge - 1]
        def coverage(a):
            return len(a) >= 16 and len(set((a[:, 0] % 1 * 12).astype(int))) >= 10
        def solve(a, harmonic=True):
            y = a[:, 1]
            X = self.basis(a[:, 0], harmonic)
            b = np.linalg.lstsq(X, y, rcond=None)[0]
            return b, y - X @ b
        def robust(a):
            b, e = solve(a)
            scale = max(1.0, 1.4826 * np.median(abs(e - np.median(e))))
            clean = a[abs(e) <= 4 * scale]
            return solve(clean)[0] if coverage(clean) else b
        def fail():
            self.stage, self.stage_gain, self.model = 0, 0., None
        if not coverage(newest):
            self.validation = None
            fail()
            return
        if self.stage == 0:
            # First independent check uses interleaved time bins within cycle 1.
            # Full-cycle forward validation starts with cycle 2.
            band = ((newest[:, 0] % 1) * 24).astype(int) % 2
            train, check = newest[band == 0], newest[band == 1]
        else:
            train, check = data[data[:, 0] < edge - 1], newest
        if not coverage(train) or not coverage(check):
            self.validation = None
            fail()
            return
        b = robust(train)
        _, e0 = solve(check, False)
        predicted = self.basis(check[:,0])[:,2:] @ b[2:]
        clean_check = np.column_stack((check[:, 0], check[:, 1] - predicted))
        _, e1 = solve(clean_check, False)
        rms = lambda x: float(np.sqrt(np.mean(x*x)))
        v0, v1 = rms(e0), rms(e1)
        self.validation = (v0, v1)
        if v0 > 0 and v1 < 0.8*v0:
            self.model = robust(data)[2:].copy()
            self.stage += 1
            self.stage_gain = (0.0, .25, .35, .50)[self.stage]
        else:
            fail()

    def forecast(self, now, horizon_s):
        """Predicted incremental RA pulse demand; never act on this value in shadow mode."""
        if self.model is None or self.last is None or now - self.last > 3:
            return None
        t = (now - self.start) / self.period
        pair = self.basis([t, t + horizon_s/self.period])[:,2:] @ self.model
        return float(pair[1] - pair[0])


class PulseMixer:
    """Conservative active trial: staged feed-forward, signed carry, existing pulse bounds."""
    MIN_MS = 100

    def __init__(self, model):
        self.model = model
        self.reset()

    def reset(self):
        self.credit = 0.0
        self.slot = None
        self.yield_dec = False
        self.stage = 0

    def mix(self, now, interval, plan, limit, error_px):
        if self.model.forecast(now, interval) is None:
            self.reset()
            return plan, 0
        if self.stage != self.model.stage:
            self.reset()
            self.stage = self.model.stage
        # A delayed loop can never build an unlimited backlog of corrections.
        if self.slot is None or now - self.slot > 3 * interval:
            self.reset()
            self.stage = self.model.stage
            increment = self.model.forecast(now, interval)
        else:
            dt = now - self.slot
            t0 = (self.slot + interval - self.model.start) / self.model.period
            t1 = t0 + dt / self.model.period
            b = self.model.basis([t0, t1])[:, 2:] @ self.model.model
            increment = float(b[1]-b[0])
        self.slot = now
        self.credit = max(-200., min(200., self.credit + self.model.stage_gain * increment))
        extra = int(max(-100, min(100, round(self.credit))))
        if plan is not None and plan[0] == 'RA':
            base = plan[1]*plan[2]
            out = int(max(-limit, min(limit, base+extra)))
            if abs(out) < self.MIN_MS:
                if abs(extra) < self.MIN_MS:
                    return plan, 0
                out = 0
            consumed = out-base
        else:
            if abs(extra) < self.MIN_MS:
                return plan, 0
            if plan is not None and self.yield_dec:
                self.yield_dec = False
                return plan, 0
            self.yield_dec = plan is not None
            out = extra
            consumed = out
        self.credit -= consumed
        return (('RA', 1 if out>0 else -1, abs(out), error_px) if out else None), consumed
