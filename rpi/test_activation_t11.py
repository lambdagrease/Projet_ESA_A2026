import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from depot_physique import DepotCAN, TRAME
from modules.controleur_depot import Commande, Preparation
from modules.etat_depot import EtatDepot
from modules.memoire_defauts import MemoireDefauts
from modules.preparation_depot_physique import preparer_depot


class TestPreparation(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.transactions = MagicMock()
        self.transactions.fichier = Path(self.temp.name) / 'transactions.csv'
        self.transactions.obtenir_transaction.return_value = {'etat': 'CREEE', 'place': 'E1.3'}
        self.instant = 10.0
        self.etat = EtatDepot(lambda: self.instant, delai_ir=5)
        self.etat.recevoir(0x041, bytes((0, 1)))
        self.etat.recevoir(0x301, bytes((0, 2, 13, 1)))
        self.etat.recevoir(0x311, bytes((1, 4, 1)))

    def preparer(self, zone=True, entree=True):
        return preparer_depot(self.transactions, 42, self.etat,
                              zone_confirmee=zone, entree_confirmee=entree)

    def test_preparation_reelle(self):
        self.assertTrue(all(vars(self.preparer()).values()))

    def test_entree_non_confirmee(self):
        with self.assertRaises(ValueError): self.preparer(entree=False)

    def test_zone_non_confirmee(self):
        with self.assertRaises(ValueError): self.preparer(zone=False)

    def test_rampe_libre(self):
        self.etat.recevoir(0x311, bytes((0, 5, 1)))
        with self.assertRaises(ValueError): self.preparer()

    def test_place_occupee(self):
        self.etat.recevoir(0x301, bytes((4, 2, 14, 1)))
        with self.assertRaises(ValueError): self.preparer()

    def test_mesures_expirees(self):
        self.instant = 20
        with self.assertRaises(ValueError): self.preparer()

    def test_haut_indisponible(self):
        self.etat.recevoir(0x041, bytes((1, 2)))
        with self.assertRaises(RuntimeError): self.preparer()

    def test_defaut_persistant(self):
        MemoireDefauts(self.transactions.fichier.parent).signaler('T12', 'fictif')
        with self.assertRaises(RuntimeError): self.preparer()

    def test_conflit(self):
        self.etat.recevoir(0x311, bytes((0, 4, 1)))
        with self.assertRaises(RuntimeError): self.preparer()

    def test_billet_deja_range(self):
        self.transactions.obtenir_transaction.return_value['etat'] = 'EN_STATIONNEMENT'
        with self.assertRaises(ValueError): self.preparer()


class TestDepartPhysique(unittest.TestCase):
    def setUp(self):
        self.bus = MagicMock()
        self.bus.send.return_value = 16
        self.depot = DepotCAN(self.bus, MagicMock())
        self.depot.indice = 2
        self.depot.recevoir(0x041, bytes((0, 1)))
        self.depot.recevoir(0x301, bytes((0, 2, 13, 1)))
        self.cmd = Commande(1, 'deployer', 2)

    def test_pas_de_mouvement_sans_rampe(self):
        with self.assertRaises(RuntimeError): self.depot.envoyer(self.cmd)
        self.bus.send.assert_not_called()

    def test_pas_de_mouvement_rampe_expiree(self):
        self.depot.recevoir(0x311, bytes((1, 4, 1)))
        self.depot.rampe = (True, 4, time.monotonic() - 3)
        with self.assertRaises(RuntimeError): self.depot.envoyer(self.cmd)
        self.bus.send.assert_not_called()

    def test_pas_de_mouvement_rampe_liberee(self):
        self.depot.recevoir(0x311, bytes((1, 4, 1)))
        self.depot.recevoir(0x310, bytes((0, 0, 5)))
        with self.assertRaises(RuntimeError): self.depot.envoyer(self.cmd)
        self.bus.send.assert_not_called()

    def test_annulation_bloque_envoi(self):
        self.depot.recevoir(0x311, bytes((1, 4, 1)))
        self.depot.annulation = lambda: True
        with self.assertRaises(RuntimeError): self.depot.envoyer(self.cmd)
        self.bus.send.assert_not_called()

    def test_arret_apres_premiere_commande_physique(self):
        self.depot.ctrl.numero = 0
        self.depot.transactions.obtenir_transaction.return_value = {"etat": "CREEE", "place": "E1.3"}
        def trame(ident, data):
            return TRAME.pack(ident, len(data), data)
        self.bus.recv.side_effect = [
            trame(0x041, bytes((0, 1))),
            trame(0x301, bytes((0, 0, 1, 1))),
            trame(0x311, bytes((1, 1, 1))),
            trame(0x220, bytes((1, 2, 1, 0))),
            trame(0x200, bytes((2, 2, 0, 0, 1))),
            trame(0x210, bytes((3, 2, 0, 0))),
        ]
        annule = False
        def envoyer(brut):
            nonlocal annule
            ident, longueur, data = TRAME.unpack(brut)
            if ident == 0x120 and data[1] == 1:
                annule = True
            return TRAME.size
        self.bus.send.side_effect = envoyer
        self.depot.annulation = lambda: annule
        with self.assertRaisesRegex(RuntimeError, "Arrêt demandé"):
            self.depot.executer(42, None, Preparation(True, True, True, True, True))
        self.assertEqual(self.depot.ctrl.etat, "defaut")
        trames = [TRAME.unpack(x.args[0]) for x in self.bus.send.call_args_list]
        self.assertEqual(trames[-1][0], 0x001)
        self.assertNotIn(0x040, [x[0] for x in trames])

    def test_conditions_valides(self):
        self.depot.recevoir(0x311, bytes((1, 4, 1)))
        self.assertTrue(self.depot.conditions_depart())
        self.depot.envoyer(self.cmd)
        self.bus.send.assert_called_once()


if __name__ == '__main__':
    unittest.main(verbosity=2)
