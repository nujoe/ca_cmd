import unittest
import numpy as np
import ecology
import rgb_ca


class EcologyTests(unittest.TestCase):
    def test_operation_clock_wraps_without_precision_loss(self):
        self.assertEqual(ecology.next_tick(1023), 0)
        self.assertEqual(ecology.next_tick(0), 1)

    def test_reference_and_dead_boundary(self):
        a = np.zeros((36, 36), np.uint8)
        a[12, 10:13] = 1
        b = ecology.step_reference(a, [3], [2, 3])
        self.assertTrue(np.array_equal(b, rgb_ca.step(a, [3], [2, 3])))
        self.assertTrue(np.array_equal(ecology.step_reference(b, [3], [2, 3]), a))
        self.assertFalse(ecology.step_reference(np.zeros((64, 64)), [3], [2, 3]).any())
        self.assertFalse(ecology.step_reference(np.ones((64, 64)), [3], [2, 3])[[0, -1]].any())

    def test_seed_positions_and_pending(self):
        record = {'observation_id': 'one', 'rgb': [0.7, 0.2, 0.3]}
        grid, mapping = ecology.seed_for(record, 5)
        expected = rgb_ca.build_glyph(record, 5)
        self.assertTrue(np.array_equal(grid, expected['states'][0]))
        self.assertEqual(mapping['seed_id'], expected['seed_id'])
        positions = ecology.positions(5, 8, 512, 288)
        self.assertEqual(positions, ecology.positions(5, 8, 512, 288))
        self.assertEqual(len(set(positions)), 8)
        self.assertTrue(all(0 < x < 512-36 and 0 < y < 288-36 for x, y in positions))
        self.assertEqual(ecology.pending([record, record], set()), [(0, record)])
        self.assertEqual(ecology.pending([record], {'one'}), [])
        with self.assertRaises(ValueError):
            ecology.seed_for({'observation_id': 'bad', 'rgb': [float('nan'), 0, 0]}, 1)


if __name__ == '__main__':
    unittest.main()
