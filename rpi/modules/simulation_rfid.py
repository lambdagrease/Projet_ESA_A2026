
"""Données et service de rangement du banc de simulation."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import time

from modules.gestion_comptes import GestionComptes


class BancRFID:

    CARTES = (
        (73022979380, "Carte 30 $"),
        (73022997442, "Carte 0 $"),
        (999, "Carte inconnue")
    )

    def __init__(self):

        self.temporaire = TemporaryDirectory()

        self.dossier = Path(self.temporaire.name)

        self.fichier_transactions = (
            self.dossier / "transactions.csv"
        )

        self.comptes = GestionComptes(self.dossier)

        self.comptes.fichiers.sauvegarder_comptes({
            "73022979380": 3000,
            "73022985836": 1000,
            "73022997442": 0,
        })

        self.comptes.fichiers.fichier_operations.write_text(
            "operation_id,rfid,type,montant\n",
            encoding="utf-8"
        )

    def confirmer_rangement(self, transactions, numero):

        ligne = transactions.obtenir_transaction(numero)

        if ligne is not None and ligne["etat"] == "EN_STATIONNEMENT":

            return True

        return transactions.confirmer_rangement(
            numero, time()
        )

    def fermer(self):

        self.temporaire.cleanup()
