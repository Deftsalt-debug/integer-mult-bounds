from fractions import Fraction as Q
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from audit_scratch_pooling import certificate,optimistic_counts
from reuse_network import counts


class ScratchPooling(unittest.TestCase):
    def test_only_tiny_central_role_gain_remains_at_h46(self):
        p=optimistic_counts(46);current=counts()
        self.assertEqual(current['W']-p['W'],current['v']**2*46)
        self.assertEqual(p['D'],current['W']*current['m']-current['s'])
        self.assertLess(Q(current['W'],p['W']),Q(1000001,1000000))
        c=certificate()
        self.assertTrue(c['excludes_2_to_minus_74'])
        self.assertLess(Q(c['kappa_upper']),Q(1,2**74))

    def test_bad_joins_cannot_improve_best_zero_join_ratio(self):
        # test_network_research covers the small abstract inputs exhaustively.
        # Exercise the reported counts across the certificate's finite range.
        for h in range(39,200):
            with self.subTest(h=h):
                p=optimistic_counts(h)
                W,D=p['W'],p['D']
                self.assertEqual(p['eta']*p['m'],Q(D,W))
                for R in (1,W//2,W-1):
                    self.assertLess(Q(D-2*R,W-R),Q(D,W))


if __name__=='__main__':unittest.main()
