import unittest
from asag_ra_guard import RAGuard

class GuardTest(unittest.TestCase):
    def setUp(self):
        self.g=RAGuard()
    def test_fresh_frames_and_hysteresis(self):
        g=self.g
        self.assertIsNone(g.observe(1,0,15.1,-1000))
        self.assertIsNone(g.observe(1,1,15.1,-1000))
        self.assertIsNone(g.observe(2,.3,14.9,-1000))
        self.assertIsNone(g.observe(3,1,15.,-1000))
        self.assertEqual(g.observe(4,1.6,16.,-2000),'ENTER')
        self.assertEqual(g.plan(1.7,5,400,100),('RA',-1,400,5))
        self.assertIsNone(g.observe(5,2.3,8.,-600))
        self.assertTrue(g.active)
        self.assertEqual(g.observe(6,2.9,7.99,-590),'EXIT')
        self.assertIsNone(g.plan(2.9,4,500,100))
    def test_warn_without_stopping_after_three_nonimproving_pulses(self):
        g=self.g
        g.observe(1,0,-20,1200)
        self.assertEqual(g.observe(2,1,-20,1200),'ENTER')
        for j in range(6):
            self.assertEqual(g.plan(j+1,8,500,100),('RA',1,500,8))
            g.sent()
            self.assertIsNone(g.plan(j+1,8,500,100))
            observed=g.observe(j+3,j+2,-20.2-j,1300)
            self.assertEqual(observed,'WARN' if j==2 else None)
        self.assertTrue(g.active)
        self.assertEqual(g.plan(7,8,500,100),('RA',1,500,8))
        self.assertEqual(g.observe(9,8,-7.9,560),'EXIT')
        self.assertFalse(g.active)
    def test_missing_stale_and_wrong_sign(self):
        g=self.g
        g.observe(1,0,-17,1200)
        g.observe(2,1,float('nan'),float('nan'))
        self.assertIsNone(g.observe(3,2,-16,1200))
        self.assertEqual(g.observe(4,3,-17,1200),'ENTER')
        self.assertIsNone(g.plan(4.1,8,500,100))
        g.observe(5,5,-16,-1200)
        self.assertIsNone(g.plan(5,8,500,100))
    def test_simulated_large_drift_returns_under_eight(self):
        g=self.g
        # 28 arcsec RA deflection, with 0.014 arcsec/ms guide response.
        e=28.
        g.observe(1,0,e,-e/.014)
        self.assertEqual(g.observe(2,1,e,-e/.014),'ENTER')
        for i in range(2,9):
            plan=g.plan(i-1,5,500,100)
            if plan is None: break
            _,sign,ms,_=plan
            g.sent()
            e+=sign*ms*.014
            g.observe(i+1,i,e,-e/.014)
        self.assertLess(e,8.)
        self.assertFalse(g.active)
