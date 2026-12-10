"""Tests sans matériel : aucune socket réelle ni émission CAN."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from modules.memoire_defauts import MemoireDefauts
from depot_physique import deposer_vehicule
from retrait_physique import RetraitCAN

class BusInterdit:
    def send(self, *args, **kwargs):
        raise AssertionError('Emission CAN interdite pendant les tests')

class TestRaccord(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dossier = Path(tmp.name)
        self.transactions = SimpleNamespace(fichier=self.dossier / 'transactions.csv')
        self.memoire = MemoireDefauts(self.dossier)
        self.t12 = RetraitCAN(BusInterdit(), self.transactions)
        self.addCleanup(self.t12.liberer_verrou)

    def test_defaut_t11_bloque_t12(self):
        self.memoire.signaler('T11', 'Défaut fictif')
        self.assertFalse(self.t12.acquerir_verrou())
        self.assertIsNone(self.t12.verrou_mecanique)

    def test_defaut_t12_bloque_t11_avant_socket(self):
        self.memoire.signaler('T12', 'Défaut fictif')
        with patch('depot_physique.socket.socket', side_effect=AssertionError('Socket interdite')) as socket:
            with self.assertRaisesRegex(RuntimeError, 'T12'):
                deposer_vehicule(self.transactions, 1, preparation=object())
            socket.assert_not_called()

    def test_exception_t11_memorisee(self):
        with patch('depot_physique.socket.socket', side_effect=OSError('Panne fictive')):
            with self.assertRaisesRegex(OSError, 'Panne fictive'):
                deposer_vehicule(self.transactions, 1, preparation=object())
        self.assertIn('T11', MemoireDefauts(self.dossier).lire().message)
        self.assertFalse(self.t12.acquerir_verrou())

    def test_t12_enregistre_meme_si_arret_echoue(self):
        self.t12.ctrl.erreur = 'Défaut fictif'
        with patch.object(self.t12, 'emettre', side_effect=OSError('CAN fictif')):
            with self.assertRaises(OSError):
                self.t12.arret_physique()
        self.assertIn('T12', MemoireDefauts(self.dossier).lire().message)

    def test_t12_verrou_sans_defaut(self):
        self.assertTrue(self.t12.acquerir_verrou())
        self.t12.liberer_verrou()
        self.assertFalse(self.memoire.lire().blocage)

    def test_fichier_corrompu_bloque_les_deux(self):
        self.memoire.chemin.write_text('invalide')
        self.assertFalse(self.t12.acquerir_verrou())
        with patch('depot_physique.socket.socket', side_effect=AssertionError('Socket interdite')) as socket:
            with self.assertRaises(RuntimeError):
                deposer_vehicule(self.transactions, 1, preparation=object())
            socket.assert_not_called()

if __name__ == '__main__':
    unittest.main(verbosity=2)
