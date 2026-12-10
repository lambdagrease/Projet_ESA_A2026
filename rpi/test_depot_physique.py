import unittest
import fcntl
import tempfile
import time
from pathlib import Path

from unittest.mock import MagicMock

from depot_physique import DepotCAN, destination, TRAME
from modules.controleur_depot import Preparation


class EssaiDepotPhysique(unittest.TestCase):

    def setUp(self):
        self.bus = MagicMock()
        self.transactions = MagicMock()

        self.depot = DepotCAN(
            self.bus,
            self.transactions
        )

        self.depot.etage = 2
        self.depot.indice = 9
        
    def test_heartbeat_expire(self):
        self.depot.heartbeat = time.monotonic()
        self.assertFalse(self.depot.heartbeat_expire())

        self.depot.heartbeat = time.monotonic() - 1.6
        self.assertTrue(self.depot.heartbeat_expire())
    
    def test_supervision(self):
        self.assertFalse(self.depot.supervision_valide())

        self.depot.heartbeat = time.monotonic()
        self.assertTrue(self.depot.supervision_valide())

        self.depot.ctrl.etat = "defaut"
        self.assertFalse(self.depot.supervision_valide())

    def test_emission_heartbeat(self):
        self.bus.send.return_value = 16

        self.depot.envoyer_heartbeat()

        trame = self.bus.send.call_args.args[0]

        import struct

        identifiant, dlc, data = struct.unpack(
            "=IB3x8s", trame
        )

        self.assertEqual(identifiant, 0x040)
        self.assertEqual(dlc, 2)
        self.assertEqual(data[:2], bytes((0, 0)))
        self.assertEqual(self.depot.compteur_heartbeat, 1)

    def test_heartbeat_sur_defaut(self):
        self.depot.ctrl.etat = "defaut"

        self.depot.envoyer_heartbeat()

        self.bus.send.assert_not_called()


    def test_heartbeat_sur_expiration(self):
        self.depot.heartbeat = time.monotonic() - 1.6

        self.depot.envoyer_heartbeat()

        self.bus.send.assert_not_called()

    def test_ir_invalide(self):
        self.depot.recevoir(
            0x301,
            bytes((0, 0, 0, 0))
        )

        self.assertFalse(self.depot.ir_libre)

    def test_place_libre(self):
        self.depot.recevoir(
            0x301,
            bytes((0, 0, 1, 1))
        )

        self.assertTrue(self.depot.ir_libre)

    def test_place_occupee(self):
        with self.assertRaises(RuntimeError):
            self.depot.recevoir(
                0x301,
                bytes((0, 2, 1, 1))
            )

    def test_perte_validite_ir(self):
        self.depot.ctrl.etat = "attendre_ir"

        with self.assertRaises(RuntimeError):
            self.depot.recevoir(
                0x301,
                bytes((0, 0, 2, 0))
            )

    def test_destination(self):
        self.assertEqual(
            destination("E2.3"),
            (2, 3, 9)
        )
    def test_verrou_commun(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "depot_t11.lock"

            with open(chemin, "a+b") as t11:
                fcntl.flock(
                    t11,
                    fcntl.LOCK_EX | fcntl.LOCK_NB
                )

                with open(chemin, "a+b") as t12:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(
                            t12,
                            fcntl.LOCK_EX | fcntl.LOCK_NB
                        )

            with open(chemin, "a+b") as t12:
                fcntl.flock(
                    t12,
                    fcntl.LOCK_EX | fcntl.LOCK_NB
                )
    def test_heartbeat_recu(self):
        self.depot.recevoir(
            0x041,
            bytes((0, 1))
        )

        self.assertIsNotNone(self.depot.heartbeat)


    def test_heartbeat_stm_defaut(self):
        with self.assertRaises(RuntimeError):
            self.depot.recevoir(
                0x041,
                bytes((0, 4))
            )

    def test_heartbeat_indisponible_au_repos(self):
        self.depot.recevoir(0x041, bytes((0, 0)))
        self.assertTrue(self.depot.communication_valide())
        self.assertFalse(self.depot.mecanique_disponible())

    def test_ir_evenement_avant_synchronisation(self):
        self.depot.recevoir(0x300, bytes((9, 0, 1)))
        self.assertFalse(self.depot.ir_libre)
        self.assertFalse(self.depot.ir_recente())

    def test_ir_retablissement_meme_compteur(self):
        self.depot.recevoir(0x301, bytes((0, 0, 7, 1)))
        self.depot.recevoir(0x301, bytes((0, 0, 7, 0)))
        self.assertFalse(self.depot.ir_libre)
        self.depot.recevoir(0x301, bytes((0, 0, 7, 1)))
        self.assertTrue(self.depot.ir_libre)

    def test_ir_compteur_global(self):
        self.depot.recevoir(0x301, bytes((0, 0, 254, 1)))
        self.depot.recevoir(0x300, bytes((8, 1, 255)))
        self.depot.recevoir(0x300, bytes((8, 0, 0)))
        self.assertEqual(self.depot.compteur_ir, 0)
        self.assertTrue(self.depot.ir_libre)

    def test_ir_perte_evenement(self):
        self.depot.recevoir(0x301, bytes((0, 0, 1, 1)))
        self.depot.recevoir(0x300, bytes((8, 1, 3)))
        self.assertFalse(self.depot.ir_libre)
        self.assertIsNone(self.depot.etat_places)

    def test_ir_snapshot_rafraichit(self):
        self.depot.recevoir(0x301, bytes((0, 0, 1, 1)))
        self.depot.derniere_mesure_ir = time.monotonic() - 3
        self.assertFalse(self.depot.ir_recente())
        self.depot.recevoir(0x301, bytes((0, 0, 1, 1)))
        self.assertTrue(self.depot.ir_recente())

    def test_ir_contradiction(self):
        self.depot.recevoir(0x301, bytes((0, 0, 1, 1)))
        self.depot.recevoir(0x301, bytes((0, 2, 1, 1)))
        self.assertFalse(self.depot.ir_libre)
        self.assertIsNone(self.depot.etat_places)

    def test_ir_perte_sequence_en_cycle(self):
        self.depot.recevoir(0x301, bytes((0, 0, 1, 1)))
        self.depot.ctrl.etat = "attendre_ir"
        with self.assertRaises(RuntimeError):
            self.depot.recevoir(0x300, bytes((8, 0, 3)))
        self.assertEqual(self.depot.ctrl.etat, "defaut")

    def test_ir_snapshot_apres_perte_en_cycle(self):
        self.depot.recevoir(0x301, bytes((0, 0, 1, 1)))
        self.depot.ctrl.etat = "attendre_ir"
        with self.assertRaises(RuntimeError):
            self.depot.recevoir(0x301, bytes((0, 0, 3, 1)))
        self.assertEqual(self.depot.ctrl.etat, "defaut")

    def test_executer_pas_de_second_heartbeat(self):
        self.bus.send.return_value = 16
        self.transactions.obtenir_transaction.return_value = {"etat": "CREEE", "place": "E2.3"}
        self.bus.recv.return_value = TRAME.pack(0x041, 2, bytes((0, 4)))
        with self.assertRaises(RuntimeError):
            self.depot.executer(42, None, Preparation(False, False, False, False, False))
        ids = [TRAME.unpack(c.args[0])[0] for c in self.bus.send.call_args_list]
        self.assertNotIn(0x040, ids)
        self.assertEqual(self.depot.ctrl.etat, "defaut")

    def test_plan_physique_sur_socket_fictif(self):
        # Aucun socket reel, aucune transaction reelle.
        self.bus.send.return_value = 16
        self.transactions.confirmer_rangement.return_value = True
        self.depot.ctrl.numero = 0
        self.depot.recevoir(0x301, bytes((0, 0, 0, 1)))
        self.assertTrue(self.depot.ctrl.demarrer(42, 2, 3, 9,
                            Preparation(True, True, True, True, True)))
        actions = []
        while self.depot.ctrl.commande:
            cmd = self.depot.ctrl.commande
            actions.append(cmd.action)
            ident, _, _ = __import__('depot_physique').COMMANDES[cmd.action]
            ident += 0x100
            position = cmd.cible
            if cmd.action == "soulever": position = 0
            if cmd.action == "abaisser": position = 2
            data = bytes((cmd.numero, 2, position, 0))
            if ident == 0x200: data += b"\x01"
            self.depot.recevoir(ident, data)
            if self.depot.ctrl.etat == "attendre_ir":
                self.depot.recevoir(0x300, bytes((9, 1, 1)))
        self.assertEqual(self.depot.ctrl.etat, "termine")
        self.assertEqual(actions.count("verifier_orientation"), 3)
        self.transactions.confirmer_rangement.assert_called_once()

if __name__ == "__main__":
    unittest.main()