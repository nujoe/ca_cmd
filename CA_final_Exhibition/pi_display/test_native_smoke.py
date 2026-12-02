import unittest
from native_smoke import encode_smoke


class SmokeTest(unittest.TestCase):
    def test_round_trip(self):
        rows = [''.join(str(int((x+y)%3 == 0)) for x in range(36)) for y in range(36)]
        job = encode_smoke(rows)
        offset = 9
        for y in range(0,72,8):
            self.assertEqual(job[offset:offset+5],b'\x1b*\x00\x48\x00')
            data = job[offset+5:offset+77]
            for x in range(72):
                for b in range(8):
                    self.assertEqual((data[x] >> (7-b)) & 1,int(rows[(y+b)//2][x//2]))
            self.assertEqual(job[offset+77:offset+79],b'\r\n')
            offset += 79
        self.assertEqual(job[offset:],b'\x1b2\x1bU\x00')

    def test_invalid(self):
        with self.assertRaises(ValueError):
            encode_smoke(['0'])
