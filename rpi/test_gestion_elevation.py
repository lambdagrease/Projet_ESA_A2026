"""Depuis rpi : python3 -m unittest discover -s tests -p test_gestion_elevation.py"""
import unittest

from PyQt6.QtCore import QCoreApplication, QObject, pyqtSignal
from modules.gestion_elevation import GestionElevation


class TransportSimule(QObject):
    elevation_etat_recu = pyqtSignal(int, int, int, int, int)

    def demander_etage(self, sequence, etage):
        self.demande = sequence, etage


class TestGestionElevation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.can = TransportSimule()
        self.suivi = GestionElevation(self.can)
        self.arrivees, self.erreurs = [], []
        self.suivi.etage_atteint.connect(self.arrivees.append)
        self.suivi.trajet_echoue.connect(self.erreurs.append)
        self.suivi.aller_a_etage(1)
        self.seq, cible = self.can.demande
        self.assertEqual(cible, 1)

    def test_arrivee_confirmee_une_fois(self):
        with self.assertRaises(RuntimeError):
            self.suivi.aller_a_etage(2)
        signal = self.can.elevation_etat_recu
        signal.emit(self.seq + 1, 2, 1, 0, 2)
        signal.emit(self.seq, 1, 0, 0, 0)
        self.assertEqual(self.arrivees, [])
        signal.emit(self.seq, 2, 1, 0, 2)
        signal.emit(self.seq, 2, 1, 0, 2)
        self.assertEqual(self.arrivees, [1])
        self.assertEqual(self.erreurs, [])

    def test_echecs(self):
        for reponse in [(0, 0, 0, 2), (3, 255, 0, 0), (4, 255, 1, 0),
                        (2, 2, 0, 2), (2, 1, 0, 0), (2, 1, 1, 2)]:
            seq = self.can.demande[0]
            self.can.elevation_etat_recu.emit(seq, *reponse)
            self.assertTrue(self.erreurs.pop())
            self.assertEqual(self.arrivees, [])
            self.suivi.aller_a_etage(1)

    def test_reponse_tardive(self):
        self.suivi._minuterie.timeout.emit()
        self.can.elevation_etat_recu.emit(self.seq, 2, 1, 0, 2)
        self.assertEqual(len(self.erreurs), 1)
        self.assertEqual(self.arrivees, [])
