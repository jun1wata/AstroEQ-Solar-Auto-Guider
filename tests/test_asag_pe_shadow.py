import math, unittest
from asag_pe_shadow import ShadowPE, worm_parameters

class TrialTest(unittest.TestCase):
    def test_mount_ratio(self):
        p = worm_parameters(13824000,76800)
        self.assertEqual((p['ra_ratio'],p['ra_worm_period_s']),(180.,480.))
        for c,w in [(1,0),(400,400),(50,2.5),(480,400),(4000000,1)]:
            self.assertIsNone(worm_parameters(c,w))
    def test_three_cycles_holdout_and_applied_commands(self):
        m = ShadowPE(480)
        for t in range(0,1441,2):
            if t % 40 == 0:
                m.applied('RA', 1 if t % 80 == 0 else -1, 170)
                m.applied('DEC', 1, 900)
            truth = 150*math.sin(t * 2 * math.pi/480) + t*.02
            m.observe(t,truth-m.applied_ms)
            stage=min(3,t//480)
            self.assertEqual(m.stage,stage)
            self.assertEqual(m.stage_gain,(0.,.25,.35,.50)[stage])
            if stage==0:
                self.assertIsNone(m.forecast(t,5))
            else:
                self.assertIsNotNone(m.forecast(t,5))
        pred=m.forecast(1440,5)
        self.assertAlmostEqual(pred,150*math.sin(5 * 2 * math.pi/480),places=5)
        self.assertIsNone(m.forecast(1444,5))
        m.reset()
        self.assertIsNone(m.forecast(1440,5))
    def test_phase_change_disarms_provisional_model(self):
        m=ShadowPE(480)
        for t in range(0,961,2):
            phase=1 if t<480 else -1
            m.observe(t, phase*200*math.sin(t*2*math.pi/480))
            if t==480:
                self.assertEqual(m.stage,1)
        self.assertEqual(m.stage,0)
        self.assertIsNone(m.forecast(960,5))

    def test_no_periodic_component(self):
        m=ShadowPE(480)
        for t in range(0,1441,2):
            m.observe(t, 7*math.sin(t * 2*math.pi/31) + t*.01)
        self.assertIsNone(m.forecast(1440,5))

if __name__ == '__main__':
    unittest.main()
