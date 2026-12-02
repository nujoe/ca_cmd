import copy
import hashlib
import unittest
from print_sheet import checked_grid,library_sheet,ready_row


class PrintSheetTests(unittest.TestCase):
    def test_one_95x11_sheet_has_35_verified_distinct_existing_glyphs(self):
        data=library_sheet()
        self.assertEqual((data['columns'],data['rows'],len(data['glyphs'])),(5,7,35))
        self.assertEqual(data['paper_mm'],[241.3,279.4])
        self.assertEqual(len({g['signature'] for g in data['glyphs']}),35)
        for glyph in data['glyphs']:
            self.assertEqual(checked_grid(glyph['grid'],glyph['signature']),glyph['signature'])

    def test_only_complete_fresh_row_is_captured_even_when_replay_flag_is_false(self):
        glyphs=library_sheet()['glyphs'][:5]
        slots=[dict(g,id=g['id'],generation=5,generations=5,complete=False,final_signature=g['signature']) for g in glyphs]
        state={'columns':5,'slots':slots,'updated_at':100}
        result=ready_row(state,now=101)
        self.assertEqual(len(result['glyphs']),35)
        for row in range(7):
            self.assertEqual(result['glyphs'][row*5:(row+1)*5],[{k:g[k] for k in ('id','seed_id','grid','signature')} for g in glyphs])
        for field,value in [('columns',4),('updated_at',90),('slots',slots[:4])]:
            with self.subTest(field=field),self.assertRaises(ValueError):
                ready_row(dict(state,**{field:value}),now=101)
        unfinished=copy.deepcopy(state);unfinished['slots'][-1]['generation']=4
        with self.assertRaises(ValueError):ready_row(unfinished,now=101)
        damaged=copy.deepcopy(state);damaged['slots'][-1]['grid'][0]='1'*36
        with self.assertRaises(ValueError):ready_row(damaged,now=101)


if __name__=='__main__':unittest.main()
