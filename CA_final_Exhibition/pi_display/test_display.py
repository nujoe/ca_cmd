from pathlib import Path
import sys
import unittest

from display_data import grid_rows,raster,replay_states,signature,snapshot,replay_position


class DisplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parent.parent
        sys.path.insert(0,str(root/'td_RGB_GLYPHS'))
        import rgb_ca
        cls.ca = rgb_ca
        cls.records = rgb_ca.completed(root/'TouchDesigner/td_pipeline/ca_glyphs.sqlite3')

    def test_every_saved_glyph_replays_to_exact_final_array(self):
        self.assertTrue(self.records)
        for record in self.records:
            with self.subTest(record=record['observation_id']):
                states = replay_states(record,self.ca.step)
                self.assertEqual(signature(states[-1]),record['signature'])
                self.assertEqual(grid_rows(states[-1]),grid_rows(record['final_grid']))

    def test_four_and_five_columns_preserve_cell_positions_and_orientation(self):
        record = self.records[-1]
        states = replay_states(record,self.ca.step)
        active = dict(record,states=states)
        for cols in (4,5):
            for generation in (0,record['generations']):
                data = snapshot(self.records[:-1],active,generation,cols)
                image = raster(data)
                self.assertEqual(len(data['slots']),(len(self.records)-1)%cols+1)
                self.assertEqual(len(image[0]),cols*36+(cols-1)*4+4)
                self.assertEqual(len(image),40)
                for index,slot in enumerate(data['slots']):
                    x = 2+index*40
                    rows = [''.join(str(v) for v in row[x:x+36]) for row in image[2:38]]
                    self.assertEqual(rows,slot['grid'])
                self.assertEqual(data['slots'][-1]['grid'],grid_rows(states[generation]))

    def test_rows_fill_one_at_a_time_without_bringing_previous_row_forward(self):
        for cols in (4,5):
            for index,record in enumerate(self.records):
                active = dict(record,states=replay_states(record,self.ca.step))
                data = snapshot(self.records[:index],active,0,cols)
                self.assertEqual(len(data['slots']),index%cols+1)
                self.assertEqual([s['id'] for s in data['slots']],
                    [r['observation_id'] for r in self.records[index//cols*cols:index+1]])
                self.assertEqual(sum(not s['complete'] for s in data['slots']),1)
                self.assertEqual(data['slots'][-1]['grid'],grid_rows(record['seed_grid']))

    def test_replay_holds_full_row_and_restarts_next_row_at_its_seed(self):
        self.assertEqual(replay_position(0,5,16,5),(0,0))
        self.assertEqual(replay_position(5,5,16,5),(1,0))
        self.assertEqual(replay_position(25.5,5,16,5),(4,5))
        self.assertEqual(replay_position(26,5,16,5),(5,0))
        self.assertEqual(replay_position(83.5,5,16,5),(15,5))
        self.assertEqual(replay_position(84,5,16,5),(0,0))

    def test_invalid_arrays_columns_and_replay_mismatch_are_rejected(self):
        with self.assertRaises(ValueError):
            snapshot([],None,0,3)
        with self.assertRaises(ValueError):
            grid_rows([[0]*36]*35)
        with self.assertRaises(ValueError):
            replay_states(dict(self.records[0],signature='bad'),self.ca.step)


if __name__ == '__main__':
    unittest.main()
