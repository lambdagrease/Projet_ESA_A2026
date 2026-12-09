import unittest

from modules.controleur_depot import ControleurDepot, Preparation


class EssaiDepot(unittest.TestCase):
    def setUp(self):
        self.envois = []
        self.factures = []
        self.temps = 0
        self.depot = ControleurDepot(self.envois.append, self.factures.append,
                                     horloge=lambda: self.temps)
        # Indice IR arbitraire pour le banc simulé, indépendant de la position 3.
        self.assertTrue(self.depot.demarrer(42, 1, 3, 9, Preparation(True, True, True, True, True)))

    def terminer(self):
        cmd = self.depot.commande
        self.depot.reponse(cmd.numero, "accepte")
        self.assertEqual(self.depot.commande, cmd)
        self.depot.reponse(cmd.numero, "termine", cmd.cible)

    def jusqu_au_depot(self):
        for _ in range(11):
            self.terminer()
        self.assertEqual(self.depot.etat, "attendre_ir")

    def test_depot_E1_3(self):
        self.jusqu_au_depot()
        self.depot.presence_ir(8, True)
        self.assertEqual(self.factures, [])
        self.depot.presence_ir(9, True)
        self.depot.presence_ir(9, True)
        for _ in range(3):
            self.terminer()
        self.assertEqual(self.factures, [42])
        self.assertEqual(self.depot.etat, "termine")
        self.assertEqual([(c.action, c.cible) for c in self.envois], [
            ("verifier_bras_retracte", 1), ("verifier_etage", 0), ("verifier_orientation", 0),
            ("deployer", 2), ("soulever", None), ("retracter", 1),
            ("verifier_bras_retracte", 1), ("aller_etage", 1), ("tourner", 3),
            ("deployer", 2), ("abaisser", None), ("retracter", 1),
            ("tourner", 0), ("aller_etage", 0)])

    def test_ir_absent(self):
        self.jusqu_au_depot()
        self.temps += 6
        self.depot.mettre_a_jour()
        self.assertEqual(self.depot.etat, "defaut")
        self.assertEqual(self.factures, [])

    def test_refus_et_reponse_tardive(self):
        cmd = self.depot.commande
        self.depot.reponse(cmd.numero, "refuse")
        self.depot.reponse(cmd.numero, "termine", cmd.cible)
        self.assertEqual(self.depot.etat, "defaut")
        self.assertEqual(len(self.envois), 1)

    def test_bras_inconnu(self):
        self.depot.reponse(self.depot.commande.numero, "termine", 0)
        self.assertEqual(self.depot.etat, "defaut")
        self.assertEqual(len(self.envois), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
