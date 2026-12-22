import unittest
from types import SimpleNamespace
from PIL import ImageChops
from asag_ra_guard import RAGuard
from oled_ui_camera_calibration_1arcsec_dev import render_guide

class OLEDWarningTest(unittest.TestCase):
    def test_latched_only_during_nonimproving_recovery(self):
        g=RAGuard()
        g.observe(1,0.,18.,-1200.)
        self.assertEqual(g.observe(2,1.,18.,-1200.),'ENTER')
        for j in range(3):
            self.assertFalse(g.warning)
            g.sent()
            g.observe(3+j,2.+j,18.,-1200.)
        self.assertTrue(g.warning)
        self.assertIsNotNone(g.plan(4.,4.,500,100))
        g.sent()
        g.observe(6,5.,16.,-1100.)
        self.assertFalse(g.warning)
    def test_badge_only_on_top_right_when_guiding(self):
        ui=SimpleNamespace(menu=0)
        h=[(10.,9.),(15.,2.)]
        normal=render_guide(ui,True,h,True)
        active=render_guide(ui,True,h,True,ra_warning=True)
        d=ImageChops.difference(normal,active).getbbox()
        self.assertEqual(active.size,(128,64))
        self.assertIsNotNone(d)
        self.assertGreater(d[0],70)
        self.assertLessEqual(d[3],12)
        self.assertIsNone(ImageChops.difference(render_guide(ui,True,h,False),
            render_guide(ui,True,h,False,ra_warning=True)).getbbox())
