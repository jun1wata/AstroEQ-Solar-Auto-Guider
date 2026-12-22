import math
import unittest
from asag_pe_shadow import PulseMixer, ShadowPE

class ActiveTest(unittest.TestCase):
    def run_sim(self, active):
        pe = ShadowPE(480.)
        mix = PulseMixer(pe)
        pos = 0.
        samples = []
        ff_count = 0
        for t in range(0, 3376, 5):
            demand = (520*math.sin(2*math.pi*t/480) + 17*math.sin(2*math.pi*t/31)
                      + .04*t)
            err = demand-pos
            pe.observe(t, err)
            base = ('RA', 1 if err > 0 else -1, max(100,min(500,round(abs(err)*.2))),abs(err)) if abs(err)>100 else None
            plan = base
            if active and pe.model is not None:
                plan, ff = mix.mix(t,5,base,500,abs(err))
                ff_count += bool(ff)
            elif active:
                self.assertIsNone(pe.forecast(t,5))
            if plan:
                axis,sign,ms,_=plan
                self.assertEqual(axis,'RA')
                self.assertTrue(100 <= ms <= 500)
                pos += sign * ms
                pe.applied(axis,sign,ms)
            if t>=1445:
                samples.append(err)
        return math.sqrt(sum(x*x for x in samples)/len(samples)),ff_count

    def test_closed_loop_active_trial(self):
        base,_=self.run_sim(False)
        active,n=self.run_sim(True)
        print(f'Synthetic post-learning RMS pulse-equivalent ms: baseline={base:.2f}; active={active:.2f}; feedforward plans={n}')
        self.assertGreater(n,0)
        self.assertLess(active,.85*base)

    def test_stale_and_limits(self):
        m=ShadowPE(480.)
        for t in range(0,1441,2):
            m.observe(t,500*math.sin(2*math.pi*t/480))
        a=PulseMixer(m)
        plan=('RA',1,500,20.)
        self.assertEqual(a.mix(1440,5,plan,500,20.),(plan,0))
        a.credit=200.
        self.assertEqual(a.mix(1444,5,None,500,10.),(None,0))
        self.assertEqual(a.credit,0.)

    def test_dec_keeps_slots_when_prediction_is_due(self):
        m=ShadowPE(480.)
        for t in range(0,1441,2):
            m.observe(t,500*math.sin(2*math.pi*t/480))
        a=PulseMixer(m)
        a.slot=1435
        a.stage=m.stage
        a.credit=200.
        dec=('DEC',1,200,20.)
        self.assertEqual(a.mix(1440,5,dec,500,20.)[0][0],'RA')
        m.observe(1445,500*math.sin(2*math.pi*1445/480))
        self.assertEqual(a.mix(1445,5,dec,500,20.)[0],dec)
