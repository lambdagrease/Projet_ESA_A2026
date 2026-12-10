import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from modules.bilan_confirmation_t11 import bilan_confirmation
from modules.etat_depot import EtatDepot
from modules.memoire_defauts import MemoireDefauts

class TestBilan(unittest.TestCase):
    def test_observations_et_defaut(self):
        with TemporaryDirectory() as d:
            t = SimpleNamespace(fichier=Path(d)/'transactions.csv', obtenir_transaction=lambda n: {'place':'E1.3','etat':'CREEE'})
            e = EtatDepot()
            e.recevoir(0x301, bytes((0,2,13,1)))
            e.recevoir(0x311, bytes((1,0,1)))
            b = bilan_confirmation(t, 10, e, True)
            self.assertIn('Place libre : oui', b)
            self.assertIn('Rampe occupée : oui', b)
            self.assertIn('aucun mouvement', b)
            MemoireDefauts(d).signaler('T12','test')
            self.assertIn('T12 : test', bilan_confirmation(t, 10, e, True))
    def test_transaction_absente(self):
        t = SimpleNamespace(obtenir_transaction=lambda n: None)
        self.assertIn('transaction absente', bilan_confirmation(t, 10, EtatDepot(), False))
    def test_inconnu(self):
        with TemporaryDirectory() as d:
            t = SimpleNamespace(fichier=Path(d)/'transactions.csv', obtenir_transaction=lambda n: {'place':'E1.3','etat':'CREEE'})
            self.assertIn('Rampe occupée : inconnu', bilan_confirmation(t, 10, EtatDepot(), False))

if __name__ == '__main__':
    unittest.main(verbosity=2)
