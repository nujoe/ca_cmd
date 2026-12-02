from pathlib import Path
import runpy
import tempfile
from types import SimpleNamespace
import unittest

import numpy as np
from core import seed_from_histogram
from seed_formation import (
    CHART_TOP, CHART_X, FORMATION_SECONDS, LAST_TICK, PLOT_HEIGHT, SeedFormation,
)


def event(ident, value):
    counts = [0]*256
    counts[value] = 100
    grid, _ = seed_from_histogram(counts)
    return dict(observation_id=ident, r_hist=counts, seed_grid=grid)


class FormationTests(unittest.TestCase):
    def test_frozen_stages_and_real_counts(self):
        for value in range(0, 256, 7):
            item = event('visitor', value)
            drawing = SeedFormation(item)
            self.assertTrue(drawing.matches)
            self.assertEqual(drawing.grid(0).sum(), 0)
            np.testing.assert_array_equal(drawing.grid(2), drawing.base)
            np.testing.assert_array_equal(drawing.grid(LAST_TICK-1), item['seed_grid'])
            np.testing.assert_array_equal(drawing.grid(LAST_TICK), item['seed_grid'])
            np.testing.assert_array_equal(drawing.seed_ink(LAST_TICK), 255 - 255*drawing.final)
            self.assertEqual(np.flatnonzero(drawing.heights).tolist(), [value//4])
        item['seed_grid'] = np.zeros((36, 36), dtype=int).tolist()
        older = SeedFormation(item)
        self.assertFalse(older.matches)
        self.assertFalse(older.grid(8).any())
        self.assertTrue(np.all(older.seed_ink(12) == 255))

    def test_measured_band_and_transformed_cells(self):
        for value in (0, 15, 16, 26, 127, 128, 255):
            drawing = SeedFormation(event('visitor', value))
            img = np.full((720, 1280, 4), 255, dtype=np.uint8)
            drawing.draw_chart(img, -1)
            low, high = drawing.family_band
            self.assertEqual((low, high), (value//16*16, value//16*16+15))
            baseline = img[CHART_TOP+PLOT_HEIGHT+1, CHART_X:CHART_X+512, 0]
            self.assertEqual(np.flatnonzero(baseline == 25).tolist(), list(range(2*low, 2*(high+1))))
            mark = img[CHART_TOP+PLOT_HEIGHT+6, CHART_X:CHART_X+512, 0]
            self.assertEqual(np.flatnonzero(mark == 0).tolist(), [2*value, 2*value+1])
            for tick, before in ((4, drawing.base), (7, drawing.stroke), (10, drawing.cut), (14, drawing.turned)):
                grid = drawing.grid(tick)
                ink = drawing.seed_ink(tick)
                if np.array_equal(grid, before):
                    np.testing.assert_array_equal(ink, 255 - 255*grid)
                    continue
                self.assertTrue(np.all(ink[(grid==1) & (before==0)] == 0))
                self.assertTrue(np.all(ink[(grid==1) & (before==1)] == 100))
                self.assertTrue(np.all(ink[(grid==0) & (before==0)] == 255))

    def test_graph_cues_each_layer_before_the_seed_changes(self):
        counts = [1]*256
        grid, _ = seed_from_histogram(counts)
        drawing = SeedFormation(dict(r_hist=counts, seed_grid=grid))
        prior = np.zeros_like(drawing.final)
        previous_chart = None
        for start, layer in zip((0, 3, 6, 9, 12),
                                (drawing.base, drawing.stroke, drawing.cut, drawing.turned, drawing.final)):
            np.testing.assert_array_equal(drawing.grid(start), prior)
            np.testing.assert_array_equal(drawing.grid(start+2), layer)
            for beat in range(3):
                chart = np.full((720, 1280, 3), 255, dtype=np.uint8)
                drawing.draw_chart(chart, start+beat)
                if beat == 0:
                    self.assertFalse(np.array_equal(previous_chart, chart))
                    previous_chart = chart
                else:
                    np.testing.assert_array_equal(chart, previous_chart)
            prior = layer
        self.assertAlmostEqual(FORMATION_SECONDS / LAST_TICK, .24)

    def test_search_formation_final_hold_and_next_observation(self):
        root = Path(__file__).resolve().parent
        mod = runpy.run_path(str(root/'td_visuals.py'), init_globals={
            'project': SimpleNamespace(folder=str(root.parent/'TouchDesigner'))})
        with tempfile.TemporaryDirectory() as scratch:
            gallery = mod['SeedGallery'](Path(scratch)/'no.db')
        an_event = event('one', 26)
        gallery.draw(an_event, 0.)
        gallery.draw(an_event, 2.39)
        self.assertIsNone(gallery.arrived)
        gallery.draw(an_event, 2.4)
        self.assertEqual(gallery.arrived, 2.4)
        end = 2.4 + FORMATION_SECONDS
        gallery.draw(an_event, end-.01)
        self.assertIsNone(gallery.complete_at)
        img = gallery.draw(an_event, end)
        cells = np.asarray(an_event['seed_grid'], dtype=np.uint8)
        expected = (255 - 255*cells).repeat(15, axis=0).repeat(15, axis=1)
        for channel in range(3):
            np.testing.assert_array_equal(img[72:612, 696:1236, channel], expected)
        self.assertTrue(np.all(img[:72,652:,:3] == 255))
        self.assertTrue(np.all(img[612:628,652:,:3] == 255))
        shades = set()
        scroll = min(max(0, (gallery.selected_index//14-6)*45), max(0, ((len(gallery.order)+13)//14)*45-720))
        for idx, (median, key) in enumerate(gallery.order):
            row, col = divmod(idx, 14)
            x, y = 16+col*45, 4+row*45-scroll
            if 0 <= y <= 720-36:
                tile = gallery.tiles[key][1] != 0
                shade = 0 if 16 <= median <= 31 or idx == gallery.selected_index else 205
                self.assertTrue(np.all(img[y:y+36,x:x+36,0][tile] == shade))
                shades.add(shade)
        self.assertEqual(shades, {0, 205})
        self.assertEqual(gallery.complete_at, end)
        self.assertIsNone(gallery.draw(an_event, end+.7))
        gallery.draw(dict(an_event, observation_id='two'), end+1.6)
        self.assertIsNone(gallery.complete_at)
