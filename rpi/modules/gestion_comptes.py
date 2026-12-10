import time
from threading import RLock

if __package__:
    from .fichier_comptes import FichierComptes
else:
    from fichier_comptes import FichierComptes

verrou = RLock()


class GestionComptes:

    def __init__(self, dossier=None):
        self.fichiers = FichierComptes(dossier)

    def obtenir_solde(self, identifiant_rfid: int) -> int | None:

        with verrou:
            comptes = self.fichiers.charger_comptes()
            return comptes.get(str(identifiant_rfid))

    def verifier_solde(self, identifiant_rfid: int,
                       montant_cents: int) -> bool:

        if type(montant_cents) is not int or montant_cents <= 0:
            raise ValueError("Montant invalide")

        solde = self.obtenir_solde(identifiant_rfid)

        return solde is not None and solde >= montant_cents

    def ajouter_credit(self, identifiant_rfid: int,
                       montant_cents: int,
                       operation_id: str) -> bool:

        return self._operation(
            identifiant_rfid,
            montant_cents,
            operation_id,
            "credit"
        )

    def debiter(self, identifiant_rfid: int,
                montant_cents: int,
                transaction_id: int) -> bool:

        if type(transaction_id) is not int or transaction_id < 0:
            raise ValueError("Transaction invalide")

        return self._operation(
            identifiant_rfid,
            montant_cents,
            f"T{transaction_id:06d}",
            "debit"
        )

    def _operation(self, identifiant_rfid, montant_cents,
                   operation_id, type_operation):

        if type(montant_cents) is not int or montant_cents <= 0:
            raise ValueError("Montant invalide")

        if not isinstance(operation_id, str) or not operation_id.strip():
            raise ValueError("Identifiant operation invalide")

        rfid = str(identifiant_rfid)

        with verrou:

            comptes = self.fichiers.charger_comptes()

            if rfid not in comptes:
                raise KeyError("Carte inconnue")

            if self.fichiers.operation_existe(operation_id):
                raise RuntimeError("Operation repetee")

            ancien_solde = comptes[rfid]

            if type_operation == "debit":

                if ancien_solde < montant_cents:
                    raise ValueError("Solde insuffisant")

                comptes[rfid] -= montant_cents

            else:
                comptes[rfid] += montant_cents

            self.fichiers.sauvegarder_comptes(comptes)

            try:
                self.fichiers.enregistrer_operation({
                    "operation_id": operation_id,
                    "rfid": rfid,
                    "type": type_operation,
                    "montant": montant_cents
                })

            except Exception:
                comptes[rfid] = ancien_solde
                self.fichiers.sauvegarder_comptes(comptes)
                raise

            return True


class ComptesT04:

    def __init__(self, gestion):
        self.gestion = gestion

    def _debit_enregistre(self, numero, carte, montant):

        operation_id = f"T{numero:06d}"

        for operation in self.gestion.fichiers.charger_operations():

            if operation["operation_id"] == operation_id:

                if (
                    operation["type"] == "debit"
                    and operation["rfid"] == str(carte)
                    and int(operation["montant"]) == montant
                ):
                    return True

                raise RuntimeError(
                    "Transaction associee a une autre operation"
                )

        return False

    def debiter(self, numero, carte, montant, echeance):

        with verrou:

            if self._debit_enregistre(numero, carte, montant):
                return True

            if montant <= 0:
                return False

            if not self.gestion.verifier_solde(carte, montant):
                return False

            if time.time() >= echeance:
                return False

            return self.gestion.debiter(carte, montant, numero)

    def verifier_debit(self, numero, carte, montant):

        with verrou:

            if self._debit_enregistre(numero, carte, montant):
                return True

            raise RuntimeError(
                "Debit incertain : verification des CSV requise"
            )