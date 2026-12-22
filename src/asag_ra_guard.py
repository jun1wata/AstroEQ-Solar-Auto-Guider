"""RA hysteresis recovery based only on fresh calibrated observations."""
import math

class RAGuard:
    ENTER_ARCSEC = 15.
    EXIT_ARCSEC = 8.
    FRAME_SEPARATION_S = .5
    RECOVERY_SLOT_S = 2.
    MAX_PULSE_MS = 500
    GAIN = .45
    PROGRESS_ARCSEC = .5
    MAX_NONIMPROVING = 3

    def __init__(self):
        self.reset()

    def reset(self):
        self.active = False
        self.frame = None
        self.last_valid = None
        self.first_high = None
        self.error_arcsec = self.demand_ms = 0.
        self.pending = None
        self.nonimproving = 0

    def observe(self, frame, now, error_arcsec, demand_ms):
        if frame == self.frame:
            return None
        self.frame = frame
        if not (math.isfinite(error_arcsec) and math.isfinite(demand_ms)):
            self.last_valid = None
            self.first_high = None
            return None
        self.last_valid = now
        self.error_arcsec, self.demand_ms = error_arcsec, demand_ms
        error = abs(error_arcsec)
        if self.active:
            if error < self.EXIT_ARCSEC:
                self.active = False
                self.pending = self.first_high = None
                self.nonimproving = 0
                return 'EXIT'
            if self.pending is not None:
                self.nonimproving = (self.nonimproving+1
                                     if error > self.pending-self.PROGRESS_ARCSEC else 0)
                self.pending = None
                if self.nonimproving == self.MAX_NONIMPROVING:
                    return 'WARN'
        elif error >= self.ENTER_ARCSEC:
            sign = 1 if error_arcsec > 0 else -1
            if self.first_high is None or self.first_high[1] != sign or now-self.first_high[0] > 3.:
                self.first_high = now, sign
            elif now-self.first_high[0] >= self.FRAME_SEPARATION_S:
                self.active = True
                self.first_high = None
                return 'ENTER'
        else:
            self.first_high = None
        return None

    @property
    def warning(self):
        return self.active and self.nonimproving >= self.MAX_NONIMPROVING

    def fresh(self, now):
        return self.last_valid is not None and 0 <= now-self.last_valid <= 1.

    def plan(self, now, error_px, mount_limit, minimum):
        if not self.active or self.pending is not None or not self.fresh(now):
            return None
        if self.demand_ms == 0 or self.demand_ms*self.error_arcsec >= 0:
            return None
        span = min(mount_limit, self.MAX_PULSE_MS)
        amount = min(span, round(abs(self.demand_ms)*self.GAIN))
        if amount < minimum:
            # Retain the protocol minimum without sending more than the full correction.
            if abs(self.demand_ms) < minimum:
                return None
            amount = minimum
        return 'RA', 1 if self.demand_ms > 0 else -1, amount, error_px

    def sent(self):
        self.pending = abs(self.error_arcsec)
