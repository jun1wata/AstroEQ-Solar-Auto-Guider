"""Read-only protocol and direction tests; no hardware is opened."""
import argparse
import contextlib
import io
import unittest
from unittest.mock import patch
from datetime import datetime, timezone
import astroeq_sun_tracking_guided as m

class FakeSerial:
    def __init__(self, fw='0328A5', q1='098000', q2='098000'):
        self.responses = {'e1':fw,'e2':fw,'a1':'00A41F','a2':'00A41F',
                          'b1':'0024F4','b2':'0024F4','f1':'101','f2':'101',
                          'j1':'000080','j2':'000080','q1010000':q1,'q2010000':q2}
        self.commands = []
        self.last = None
    def reset_input_buffer(self): pass
    def write(self, packet):
        cmd=packet.decode('ascii')[1:-1]
        assert cmd in self.responses, 'Unexpected command: '+cmd
        self.commands.append(cmd)
        self.last=cmd
        return len(packet)
    def read_until(self, ending):
        v=self.responses[self.last]
        if v is None: return b''
        if v.startswith('!'): return (v+'\r').encode()
        if v.startswith('raw:'): return v[4:].encode()
        return ('='+v+'\r').encode()

class DirectionTest(unittest.TestCase):
    def setUp(self):
        self.args=argparse.Namespace(ra_west_dir=0,dec_south_dir=1,execute=True,allow_below_horizon=False)
        self.p=patch.object(m.time,'sleep',return_value=None); self.p.start(); self.addCleanup(self.p.stop)
        self.redirect=contextlib.redirect_stdout(io.StringIO()); self.redirect.__enter__(); self.addCleanup(self.redirect.__exit__,None,None,None)
    def probe(self, fw, q1, q2, expected):
        f=FakeSerial(fw,q1,q2)
        info=m.read_mount_info(f)
        d=info.with_mount_directions(self.args)
        self.assertEqual((d.ra_west_dir,d.dec_south_dir), (0,expected))
        self.assertEqual(info.azgti_dual_mode,bool(expected))
        self.assertEqual(f.commands.count('q1010000'),1)
        self.assertEqual(f.commands.count('q2010000'),1)
        self.assertTrue(all(c in m.READ_FORMATS for c in f.commands))
        return info
    def test_all_official_versions_and_previous(self):
        for fw,q,d in [('031AA5','018000',0),('0324A5','018000',0),
                       ('0328A5','018000',0),('0328A5','098000',1),
                       ('0336A5','018000',0),('0336A5','098000',1),
                       ('0324A5','098000',1),('0337A5','098000',1)]:
            with self.subTest(fw=fw,q=q): self.probe(fw,q,q,d)
    def test_mask_not_exact_string(self):
        self.probe('0328A5','098000','0B8000',1)
        self.probe('0328A5','018000','038000',0)
    def test_mismatch_and_invalid(self):
        for q1,q2 in [('098000','018000'),('FFFFFF','FFFFFF'),('','098000'),
                      ('12345','098000'),('XX8000','098000'),('!0','098000'),
                      (None,'098000'),('098000',None),('raw:=098000','098000')]:
            with self.subTest(q1=q1,q2=q2):
                f=FakeSerial('0328A5',q1,q2)
                with self.assertRaises((m.MountReadOnly,m.ReadRetriesExhausted)): m.read_mount_info(f)
                self.assertTrue(all(c in m.READ_FORMATS for c in f.commands))
    def test_unconfirmed_blocks_motion(self):
        info=m.MountInfo('0328A5','',(2073600,2073600),(16000000,16000000),'0328A5','skywatcher')
        with self.assertRaises(m.MountReadOnly): info.with_mount_directions(self.args)
    def test_other_mounts_unchanged(self):
        for fw,expected in [('032831',(0,0)),('340300',(0,1)),('3D0300',(0,1))]:
            with self.subTest(fw=fw):
                f=FakeSerial(fw,None,None)
                info=m.read_mount_info(f); d=info.with_mount_directions(self.args)
                self.assertEqual((d.ra_west_dir,d.dec_south_dir),expected)
                self.assertIsNone(info.azgti_dual_mode)
                self.assertFalse(any(c.startswith('q') for c in f.commands))
    def test_confirmed_identity_changes_if_capability_changes(self):
        a=self.probe('0328A5','018000','018000',0)
        b=self.probe('0328A5','098000','098000',1)
        self.assertNotEqual(a,b)
    def test_solar_goto_both_meridian_sides(self):
        a=self.probe('0328A5','018000','018000',0)
        b=self.probe('0328A5','098000','098000',1)
        gps_fix=(datetime(2026,12,30,3,0,tzinfo=timezone.utc),35.0,139.0)
        for hour_angle in [-10.,10.]:
            with self.subTest(hour_angle=hour_angle), patch.object(m,'sun_coordinates',return_value=(280.,-23.)),patch.object(m,'local_sidereal_time',return_value=280.+hour_angle),patch.object(m,'horizontal_coordinates',return_value=(30.,180.)):
                old=m.calculate_target(a.with_mount_directions(self.args),*a.cpr,gps_fix=gps_fix,mount_kind='skywatcher')
                new=m.calculate_target(b.with_mount_directions(self.args),*b.cpr,gps_fix=gps_fix,mount_kind='skywatcher')
                self.assertEqual(old[:3],new[:3]); self.assertEqual(old[3],1-new[3])

if __name__=='__main__': unittest.main()
