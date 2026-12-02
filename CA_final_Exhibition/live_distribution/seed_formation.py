"""Display the frozen R histogram and its actual 36-cell drawing stages."""
from collections import deque
import math

import numpy as np
from core import seed_from_histogram


# Each band gets a cue, a drawing step, and a settling step.
TICKS_PER_STAGE = 3
LAST_TICK = 5 * TICKS_PER_STAGE
FORMATION_SECONDS = 3.6
SEED_SCALE = 15
PANEL_CENTER_X = (652 + 1280) // 2
SEED_X = PANEL_CENTER_X - 36*SEED_SCALE//2
SEED_Y = (720 - 36*SEED_SCALE)//2 - 18
CHART_X = PANEL_CENTER_X - 256
CHART_TOP = SEED_Y + 36*SEED_SCALE + 16
CHART_LEVELS = 5
PLOT_HEIGHT = CHART_LEVELS * 8
CHART_TITLE_Y = CHART_TOP + PLOT_HEIGHT + 8 + 8
BANDS = ((0, 84), (85, 170), (171, 255))


def connected_order(grid):
    """Reveal real foreground cells outwards along each connected stroke."""
    unseen = grid.astype(bool).copy()
    order = []
    for y, x in zip(*np.nonzero(grid)):
        if not unseen[y, x]:
            continue
        queue = deque([(y, x)])
        unseen[y, x] = False
        while queue:
            cy, cx = queue.popleft()
            order.append((cy, cx))
            for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0),
                           (1, 1), (1, -1), (-1, 1), (-1, -1)):
                ny, nx = cy + dy, cx + dx
                # All seed stages have the original three-cell empty margin.
                if unseen[ny, nx]:
                    unseen[ny, nx] = False
                    queue.append((ny, nx))
    return np.asarray(order, dtype=int).reshape(-1, 2)


class SeedFormation:
    def __init__(self, item):
        hist = item['r_hist']
        layers = []
        grid, p = seed_from_histogram(hist, layers=layers)
        self.final = np.asarray(item['seed_grid'], dtype=np.uint8)
        self.matches = np.array_equal(grid, self.final)
        self.base, self.stroke, self.cut, self.turned = np.asarray(layers, dtype=np.uint8)
        self.base_order = connected_order(self.base)
        self.accent_order = np.argwhere((self.final != 0) & (self.turned == 0))
        kind = p['accent_kind']
        if len(self.accent_order):
            axis = self.accent_order[:, 1] if kind == 0 else self.accent_order[:, 0]
            self.accent_order = self.accent_order[np.argsort(-axis if kind == 2 else axis, kind='stable')]
        m = p['measurements']
        self.median, self.mean = m['q50'], m['mean']
        family_low = 16 * p['base']
        self.family_band = (family_low, family_low + 15)
        self.band = BANDS[kind]
        counts = np.asarray(hist, dtype=np.int64).reshape(64, 4).sum(axis=1)
        self.heights = np.where(counts > 0, np.maximum(1, np.rint(CHART_LEVELS*counts/counts.max())), 0)

    def stage(self, tick):
        return min(tick // TICKS_PER_STAGE, 5)

    def grid(self, tick):
        if not self.matches or tick >= LAST_TICK: return self.final
        stage, beat = divmod(tick, TICKS_PER_STAGE)
        layers = (self.base, self.stroke, self.cut, self.turned, self.final)
        if beat == 0:
            # Let the new graph range register before its seed layer changes.
            return layers[stage-1] if stage else np.zeros_like(self.base)
        if beat == 2 or stage in (1, 2, 3):
            return layers[stage]
        frame = self.turned.copy() if stage == 4 else np.zeros_like(self.base)
        order = self.accent_order if stage == 4 else self.base_order
        cells = order[:round(len(order)/2)]
        frame[cells[:, 0], cells[:, 1]] = 1
        return frame

    def seed_ink(self, tick):
        """Show the real additions in black, carrying the existing strokes in gray."""
        grid = self.grid(tick)
        ink = np.where(grid, 0, 255).astype(np.uint8)
        if not self.matches or tick % TICKS_PER_STAGE == 0 or tick >= LAST_TICK:
            return ink
        stage = self.stage(tick)
        if stage == 0:
            before = self.grid(tick - 1)
        else:
            before = (self.base, self.stroke, self.cut, self.turned)[stage - 1]
        if not np.array_equal(grid, before):
            ink[(before != 0) & (grid != 0)] = 100
            if stage in (1, 2, 3):
                ink[(before != 0) & (grid == 0)] = 213
        return ink

    def draw_chart(self, canvas, tick):
        stage = self.stage(tick) if self.matches and tick >= 0 else -1
        start, end = {-1:self.family_band, 0:self.family_band, 2:(0, math.ceil(self.mean)-1),
                      3:(int(self.mean), int(self.mean)), 4:self.band, 5:self.band}.get(stage, (0, 255))
        columns = np.arange(64)
        selected = (columns*4 <= end) & (columns*4+3 >= start)
        ink = np.where(selected, 25, 158)
        dots = self.heights[None, :] >= np.arange(CHART_LEVELS, 0, -1)[:, None]
        chart = canvas[CHART_TOP:CHART_TOP+PLOT_HEIGHT+8, CHART_X:CHART_X+512, :3]
        area = chart[:PLOT_HEIGHT].reshape(CHART_LEVELS, 8, 64, 8, 3)
        area[:, 1:8, :, 1:8, :] = np.where(dots, ink, 255)[:, None, :, None, None]
        axis = chart[PLOT_HEIGHT:]
        axis[1:2] = 180
        if stage in (-1, 0):
            axis[1:3, 2*start:2*(end+1)] = 25
        if stage in (-1, 0, 3):
            value = int(self.mean) if stage == 3 else self.median
            x = 2*value
            axis[3:8, x:x+2, :] = 0
