import unittest
from modules.etat_depot import EtatDepot


class TestEtatDepot(unittest.TestCase):
    def setUp(self):
        self.t = 0
        self.e = EtatDepot(lambda: self.t)

    def rx(self, ident, data):
        self.e.recevoir(ident, bytes.fromhex(data))

    def test_capture(self):
        self.rx(0x301, '00 02 0D 01')
        self.rx(0x311, '00 00 01')
        self.assertIs(self.e.bilan('E1.3')['place_libre'], True)
        self.assertIs(self.e.bilan('E2.3')['place_libre'], False)
        self.assertIs(self.e.bilan('E1.3')['rampe_occupee'], False)

    def test_presence(self):
        self.rx(0x311, '01 04 01')
        self.assertIs(self.e.bilan('E1.3')['rampe_occupee'], True)
        self.rx(0x311, '00 05 01')
        self.assertIs(self.e.bilan('E1.3')['rampe_occupee'], False)

    def test_invalide_et_expiration(self):
        self.rx(0x301, '00 00 00 00')
        self.assertIsNone(self.e.bilan('E1.3')['place_libre'])
        self.rx(0x311, '01 04 01')
        self.t = 65
        self.assertIsNone(self.e.bilan('E1.3')['rampe_occupee'])

    def test_axes_et_heartbeat(self):
        self.rx(0x041, '00 01')
        self.rx(0x200, '76 02 00 00 01')
        self.rx(0x210, '77 02 00 00')
        self.rx(0x220, '75 02 01 00')
        for cle in ('derniere_reponse_etage_0', 'derniere_reponse_rotation_load', 'derniere_reponse_bras_retracte'):
            self.assertIs(self.e.bilan('E1.3')[cle], True)
        self.t = 2
        self.assertIsNone(self.e.bilan('E1.3')['derniere_reponse_etage_0'])

    def test_conflit(self):
        self.rx(0x311, '01 04 01')
        self.rx(0x311, '00 04 01')
        self.assertIsNone(self.e.bilan('E1.3')['rampe_occupee'])
        self.assertEqual(self.e.bilan('E1.3')['conflits_ir'], ['rampe'])

    def test_changement_sans_complet(self):
        self.rx(0x311, '01 04 01')
        self.rx(0x310, '00 00 05')
        self.assertIsNone(self.e.bilan('E1.3')['rampe_occupee'])

    def test_trame_erronee(self):
        self.rx(0x311, '01 04 01')
        self.rx(0x311, '02 04 01')
        self.assertIsNone(self.e.bilan('E1.3')['rampe_occupee'])


if __name__ == '__main__':
    unittest.main()
