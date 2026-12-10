import unittest
from modules.diagnostic_t11 import DiagnosticT11
from modules.etat_depot import EtatDepot

class TestConditions(unittest.TestCase):
    def setUp(self):
        self.t = 0
        self.tx = []
        self.d = DiagnosticT11(lambda *args: self.tx.append(args), EtatDepot(lambda: self.t, delai_ir=5))
    def capture(self):
        self.d.recevoir(0x301, bytes.fromhex('00 02 0d 01'))
        self.d.recevoir(0x311, bytes.fromhex('01 04 01'))
    def test_inconnu(self):
        self.assertIn('Place libre : inconnu', self.d.texte_conditions('E1.3'))
        self.assertIn('Véhicule sur rampe : inconnu', self.d.texte_conditions('E1.3'))
    def test_place_libre(self):
        self.capture()
        self.assertIn('Place libre : oui', self.d.texte_conditions('E1.3'))
    def test_place_occupee(self):
        self.capture()
        self.assertIn('Place libre : non', self.d.texte_conditions('E2.3'))
    def test_rampe(self):
        self.capture()
        self.assertIn('Véhicule sur rampe : oui', self.d.texte_conditions('E1.3'))
        self.d.recevoir(0x311, bytes.fromhex('00 05 01'))
        self.assertIn('Véhicule sur rampe : non', self.d.texte_conditions('E1.3'))
    def test_expiration(self):
        self.capture(); self.t = 5
        self.test_inconnu()
    def test_conflit(self):
        self.capture(); self.d.recevoir(0x311, bytes.fromhex('00 04 01'))
        self.assertIn('Véhicule sur rampe : inconnu', self.d.texte_conditions('E1.3'))
    def test_aucune_autorisation(self):
        self.capture()
        self.assertIn('Disponibilité mécanique : non certifiée', self.d.texte())
        self.assertIn('non raccordées', self.d.texte())
        self.assertEqual(self.tx, [])

if __name__ == '__main__':
    unittest.main(verbosity=2)
