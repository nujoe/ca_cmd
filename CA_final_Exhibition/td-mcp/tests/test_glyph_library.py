import unittest

from glyph_library import GRID_SIZE, apply_life, generate_library, generate_seed


class GlyphLibraryTests(unittest.TestCase):
    def test_seed_is_deterministic_and_structured(self):
        first = generate_seed(17)
        second = generate_seed(17)

        self.assertEqual(first, second)
        self.assertEqual(len(first), GRID_SIZE)
        self.assertTrue(all(len(row) == GRID_SIZE for row in first))
        self.assertTrue(all(cell in (0, 1) for row in first for cell in row))
        self.assertGreater(sum(map(sum, first)), 20)

    def test_life_uses_b3_s23_with_dead_border(self):
        state = [[0 for _ in range(GRID_SIZE)] for _ in range(GRID_SIZE)]
        state[17][16] = 1
        state[17][17] = 1
        state[17][18] = 1

        next_state = apply_life(state)

        self.assertEqual(next_state[16][17], 1)
        self.assertEqual(next_state[17][17], 1)
        self.assertEqual(next_state[18][17], 1)
        self.assertEqual(next_state[0][0], 0)

    def test_library_returns_requested_unique_outputs(self):
        results = generate_library(24, ca_steps=3)
        signatures = {item.signature for item in results}

        self.assertEqual(len(results), 24)
        self.assertEqual(len(signatures), 24)
        self.assertTrue(all(item.final_grid for item in results))


if __name__ == "__main__":
    unittest.main()
