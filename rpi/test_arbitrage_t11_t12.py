"""Tests hors matériel du verrou partagé T11/T12 (Linux).
Aucune socket CAN, aucun appel de déplacement, aucune transaction réelle.
"""
import fcntl
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from retrait_physique import RetraitCAN


class BusInterdit:
    def send(self, *args, **kwargs):
        raise AssertionError('Les tests ne doivent rien envoyer sur CAN')


class TestArbitrage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.chemin = Path(self.tmp.name) / 'depot_t11.lock'
        transactions = SimpleNamespace(fichier=Path(self.tmp.name) / 'transactions.csv')
        self.t12 = RetraitCAN(BusInterdit(), transactions)
        self.addCleanup(self.t12.liberer_verrou)

    def test_t11_bloque_t12(self):
        # Reproduit uniquement l'acquisition de fichier de depot_physique.py.
        with self.chemin.open('a+b') as t11:
            fcntl.flock(t11, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertFalse(self.t12.acquerir_verrou())
        self.assertTrue(self.t12.acquerir_verrou())

    def test_t12_bloque_t11(self):
        self.assertTrue(self.t12.acquerir_verrou())
        with self.chemin.open('a+b') as t11:
            with self.assertRaises(BlockingIOError):
                fcntl.flock(t11, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_double_reservation_t12_refusee(self):
        self.assertTrue(self.t12.acquerir_verrou())
        self.assertFalse(self.t12.acquerir_verrou())

    def test_liberation_t12(self):
        self.assertTrue(self.t12.acquerir_verrou())
        self.t12.liberer_verrou()
        with self.chemin.open('a+b') as t11:
            fcntl.flock(t11, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_limite_verrou_t11_apres_exception(self):
        # Documente la limite actuelle, pas une validation de sécurité.
        with self.assertRaises(RuntimeError):
            with self.chemin.open('a+b') as t11:
                fcntl.flock(t11, fcntl.LOCK_EX | fcntl.LOCK_NB)
                raise RuntimeError('Défaut fictif')
        self.assertTrue(self.t12.acquerir_verrou(),
                        'Le verrou fichier ne mémorise pas les défauts')


if __name__ == '__main__':
    unittest.main(verbosity=2)
