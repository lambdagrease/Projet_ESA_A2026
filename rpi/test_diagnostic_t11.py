import unittest
from modules.diagnostic_t11 import DiagnosticT11
from modules.etat_depot import EtatDepot


class TestDiagnosticT11(unittest.TestCase):
    def setUp(self):
        self.t = 0
        self.tx = []
        self.d = DiagnosticT11(lambda i, d: self.tx.append((i,d)), EtatDepot(lambda: self.t))

    def test_demande_ir_seulement(self):
        self.d.demander_ir()
        self.d.demander_ir()
        self.assertEqual(self.tx, [(0x302,b'\xff')]*2)

    def test_capture_reelle(self):
        for ident, data in [(0x041,'00 01'), (0x301,'00 02 0D 01'), (0x311,'00 00 01'), (0x200,'76 02 00 00 01'), (0x210,'77 02 00 00'), (0x220,'75 02 01 00')]:
            self.d.recevoir(ident, bytes.fromhex(data))
        self.assertIn('13 libres, 1 occupées, 0 inconnues',self.d.texte())
        self.assertIn('Rampe occupée : non',self.d.texte())
        self.assertIn('bras rétracté oui | étage 0 oui | LOAD oui',self.d.texte())
        self.assertEqual(self.tx, [])

    def test_axes_expirent(self):
        self.d.recevoir(0x041,b'\x00\x01')
        self.d.recevoir(0x220,b'\x75\x02\x01\x00')
        for n in range(1,16):
            self.t=n
            self.d.recevoir(0x041,bytes((n,1)))
        self.assertIn('bras rétracté inconnu',self.d.texte())

    def test_capteurs_inconnus(self):
        self.assertIn('14 inconnues',self.d.texte())
        self.assertEqual(self.tx, [])

    def test_expiration_ir_rapide(self):
        e = EtatDepot(lambda: self.t, delai_ir=5)
        e.recevoir(0x311,b"\x00\x00\x01")
        self.t = 5
        self.assertIsNone(e.bilan("E1.3")["rampe_occupee"])

    def test_conflit(self):
        self.d.recevoir(0x311,b'\x01\x04\x01')
        self.d.recevoir(0x311,b'\x00\x04\x01')
        self.assertIn('Rampe occupée : inconnu',self.d.texte())
        self.assertIn('Conflits IR détectés : rampe',self.d.texte())

if __name__ == '__main__':
    unittest.main()
