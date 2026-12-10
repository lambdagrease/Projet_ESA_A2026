import unittest
import fcntl
import tempfile
import time
from pathlib import Path

from unittest.mock import MagicMock

from depot_physique import DepotCAN, destination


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

if __name__ == "__main__":
    unittest.main()