import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'rpi'))
from communications.led_can import encoder_place, encoder_eclairage, decoder_reponse
class TestLED(unittest.TestCase):
    def test_bytes(self):
        self.assertEqual(encoder_place(1,0,7,255,0,0,1),bytes([1,0,7,255,0,0,1]))
        self.assertEqual(encoder_eclairage(2,1,50,50,50),bytes([2,1,50,50,50]))
        self.assertEqual(decoder_reponse(0x352,bytes([8,2,1])),(8,2,1))
    def test_rejections(self):
        for args in [(1,2,1,0,0,0), (1,0,8,0,0,0), (1,0,1,256,0,0), (1,0,1,1,2,3,2)]:
            with self.assertRaises(ValueError): encoder_place(*args)
        for args in [(1,0,255,255,255),(1,1,255,0,0)]:
            with self.assertRaises(ValueError): encoder_eclairage(*args)
        with self.assertRaises(ValueError): decoder_reponse(0x350,bytes([8,2,1]))
