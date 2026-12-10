import unittest

from modules.controleur_retrait import ControleurRetrait


class TestRetrait(unittest.TestCase):

    def setUp(self):
        self.commandes = []
        self.transactions = []
        self.arrets = []
        self.temps = 0

        self.retrait = ControleurRetrait(
            envoyer=self.commandes.append,
            confirmer_sortie=self.transactions.append,
            arret_physique=lambda: self.arrets.append(True),
            horloge=lambda: self.temps
        )

    def demarrer(self, **modifications):
        parametres = {
            "transaction": 42,
            "etage": 1,
            "position": 3,
            "indice_ir": 2,
            "paiement_confirme": True,
            "sortie_libre": True,
            "place_occupee": True,
            "mecanique_disponible": True
        }

        parametres.update(modifications)

        return self.retrait.demarrer(**parametres)

    def terminer_commande(self):
        cmd = self.retrait.commande

        self.assertIsNotNone(cmd)

        self.retrait.reponse(
            cmd.numero,
            "accepte", cmd.cible
        )

        self.assertEqual(self.retrait.commande, cmd)

        self.retrait.reponse(
            cmd.numero,
            "termine",
            cmd.cible
        )

    def test_retrait_complet(self):
        self.assertTrue(self.demarrer())

        for _ in range(9):
            self.terminer_commande()

        self.assertEqual(
            self.retrait.etat,
            "attendre_place_libre"
        )

        self.retrait.presence_ir_place(2, False)

        for _ in range(6):
            self.terminer_commande()

        self.assertEqual(
            self.retrait.etat,
            "attendre_arrivee"
        )

        self.retrait.presence_ir_sortie(True)

        self.assertEqual(
            self.retrait.etat,
            "attendre_retrait"
        )

        self.retrait.presence_ir_sortie(False)

        self.assertEqual(self.retrait.etat, "termine")
        self.assertEqual(self.transactions, [42])
        self.assertEqual(self.arrets, [])

    def test_paiement_absent(self):
        self.assertFalse(
            self.demarrer(paiement_confirme=False)
        )

        self.assertEqual(self.commandes, [])

    def test_sortie_occupee(self):
        self.assertFalse(
            self.demarrer(sortie_libre=False)
        )

        self.assertEqual(self.commandes, [])

    def test_bras_non_retracte(self):
        self.demarrer()

        cmd = self.retrait.commande

        self.retrait.reponse(
            cmd.numero,
            "termine",
            0
        )

        self.assertEqual(self.retrait.etat, "defaut")
        self.assertEqual(len(self.commandes), 1)
        self.assertEqual(self.arrets, [True])

    def test_refus_can(self):
        self.demarrer()

        cmd = self.retrait.commande

        self.retrait.reponse(
            cmd.numero,
            "refuse", cmd.cible
        )

        self.assertEqual(self.retrait.etat, "defaut")
        self.assertEqual(self.arrets, [True])

    def test_timeout(self):
        self.demarrer()

        self.temps += 3
        self.retrait.mettre_a_jour()

        self.assertEqual(self.retrait.etat, "defaut")
        self.assertEqual(self.arrets, [True])

    def test_reponse_mauvaise_sequence(self):
        self.demarrer()

        cmd = self.retrait.commande

        self.retrait.reponse(
            cmd.numero + 1,
            "termine",
            cmd.cible
        )

        self.assertEqual(self.retrait.commande, cmd)

    def test_aucune_reprise_apres_defaut(self):
        self.demarrer()

        self.retrait.arreter("Defaut simule")

        self.assertFalse(self.demarrer())
        self.assertEqual(self.retrait.etat, "defaut")

    def test_mecanique_indisponible(self):
        self.assertFalse(
            self.demarrer(mecanique_disponible=False)
        )

        self.assertEqual(self.commandes, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)