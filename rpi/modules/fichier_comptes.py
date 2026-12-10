import csv
import os
import tempfile
from pathlib import Path


class FichierComptes:

    def __init__(self, dossier=None):

        if dossier is None:
            dossier = Path(__file__).resolve().parents[1] / "donnees"

        self.dossier = Path(dossier)
        self.fichier_comptes = self.dossier / "comptes.csv"
        self.fichier_operations = self.dossier / "operations_comptes.csv"

    def charger_comptes(self) -> dict:

        comptes = {}

        with open(self.fichier_comptes, "r",
                  newline="", encoding="utf-8") as fichier:

            lecteur = csv.DictReader(fichier, strict=True)

            if lecteur.fieldnames != ["rfid", "solde"]:
                raise ValueError("Format de comptes.csv invalide")

            for ligne in lecteur:

                rfid = ligne["rfid"]
                solde = int(ligne["solde"])

                if not rfid or not rfid.isascii() or not rfid.isdecimal():
                    raise ValueError("Identifiant RFID invalide")

                if solde < 0:
                    raise ValueError("Solde negatif")

                if rfid in comptes:
                    raise ValueError("Compte en double")

                comptes[rfid] = solde

        return comptes

    def sauvegarder_comptes(self, comptes: dict) -> None:

        lignes = [
            {"rfid": rfid, "solde": solde}
            for rfid, solde in comptes.items()
        ]

        self._ecrire_csv(
            self.fichier_comptes,
            ["rfid", "solde"],
            lignes
        )

    def charger_operations(self) -> list:

        comptes = self.charger_comptes()

        with open(self.fichier_operations, "r",
                  newline="", encoding="utf-8") as fichier:

            lecteur = csv.DictReader(fichier, strict=True)

            if lecteur.fieldnames != [
                "operation_id", "rfid", "type", "montant"
            ]:
                raise ValueError("Format de operations.csv invalide")

            operations = []
            identifiants = set()

            for ligne in lecteur:

                operation_id = ligne["operation_id"]

                if ligne["rfid"] not in comptes:
                    raise ValueError(
                        "Operation associee a un compte inexistant"
                    )

                if not operation_id:
                    raise ValueError("Operation sans identifiant")

                if operation_id in identifiants:
                    raise ValueError("Operation en double")

                if ligne["type"] not in ("credit", "debit"):
                    raise ValueError("Type d'operation invalide")

                if int(ligne["montant"]) <= 0:
                    raise ValueError("Montant invalide")

                identifiants.add(operation_id)
                operations.append(ligne)

            return operations

    def operation_existe(self, operation_id: str) -> bool:

        operations = self.charger_operations()

        return any(
            operation["operation_id"] == operation_id
            for operation in operations
        )

    def enregistrer_operation(self, operation: dict) -> None:

        operations = self.charger_operations()

        if any(
            op["operation_id"] == operation["operation_id"]
            for op in operations
        ):
            raise ValueError("Operation deja enregistree")

        operations.append(operation)

        self._ecrire_csv(
            self.fichier_operations,
            ["operation_id", "rfid", "type", "montant"],
            operations
        )

    def _ecrire_csv(self, chemin, colonnes, lignes):

        temporaire = None

        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                dir=self.dossier,
                delete=False,
                newline="",
                encoding="utf-8"
            ) as fichier:

                temporaire = fichier.name

                writer = csv.DictWriter(
                    fichier,
                    fieldnames=colonnes
                )

                writer.writeheader()
                writer.writerows(lignes)

                fichier.flush()
                os.fsync(fichier.fileno())

            os.replace(temporaire, chemin)

        finally:
            if temporaire and os.path.exists(temporaire):
                os.remove(temporaire)