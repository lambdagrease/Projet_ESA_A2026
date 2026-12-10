"""T04 — création des transactions, confirmation du rangement et tarification."""
import csv
import math
import os
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from modules.verrou_fichier import verrou_exclusif

CHAMPS = ("transaction_id", "place", "identifiant_rfid", "etat", "creation",
          "rangement", "tarif_centimes_minute")


CHAMPS_V1 = CHAMPS
CHAMPS_V2 = CHAMPS_V1 + ("demande_retrait",)
CHAMPS_V3 = CHAMPS_V2 + ("rfid_paiement",)
CHAMPS = CHAMPS_V3 + ("debut_retrait", "sortie")
ETATS_PAYES = ("PAYEE", "RETRAIT_EN_COURS", "TERMINEE")
DELAI_PAIEMENT = 60


class GestionTransactions:
    def __init__(self, tarif_centimes_minute: int, fichier=None, *, comptes=None):
        if type(tarif_centimes_minute) is not int or tarif_centimes_minute < 0:
            raise ValueError("Le tarif doit être un entier positif ou nul.")
        self.comptes = comptes
        self.tarif = tarif_centimes_minute
        self.fichier = (Path(fichier) if fichier is not None else
                        Path(__file__).resolve().parents[1] / "donnees" / "transactions.csv")
        self.fichier.parent.mkdir(parents=True, exist_ok=True)

    def _charger(self):
        try:
            flux = self.fichier.open(encoding="utf-8", newline="")
        except FileNotFoundError:
            return {}
        with flux:
            lecteur = csv.DictReader(flux)
            if lecteur.fieldnames not in (list(CHAMPS), list(CHAMPS_V3), list(CHAMPS_V2), list(CHAMPS_V1)):
                raise ValueError("En-tête de transactions.csv invalide.")
            transactions = {}
            for ligne in lecteur:
                numero = int(ligne["transaction_id"])
                if numero in transactions or not 1 <= numero <= 999999:
                    raise ValueError("Numéro de transaction invalide ou répété.")
                ligne["transaction_id"] = numero
                ligne["identifiant_rfid"] = int(ligne["identifiant_rfid"])
                ligne["tarif_centimes_minute"] = int(ligne["tarif_centimes_minute"])
                ligne["creation"] = float(ligne["creation"])
                ligne["rangement"] = float(ligne["rangement"]) if ligne["rangement"] else None
                demande = ligne.get("demande_retrait")
                ligne["demande_retrait"] = float(demande) if demande else None
                carte = ligne.get("rfid_paiement")
                ligne["rfid_paiement"] = int(carte) if carte else None
                for champ in ("debut_retrait", "sortie"):
                    ligne[champ] = float(ligne[champ]) if ligne.get(champ) else None
                transactions[numero] = ligne
            return transactions

    @contextmanager
    def _modification(self):
        # Verrou stable même quand le CSV est remplacé.
        with verrou_exclusif(self.fichier.with_suffix(".lock")):
            transactions = self._charger()
            yield transactions
            with tempfile.NamedTemporaryFile(mode="w", dir=self.fichier.parent,
                                              newline="", encoding="utf-8", delete=False) as flux:
                temporaire = Path(flux.name)
                try:
                    ecrivain = csv.DictWriter(flux, fieldnames=CHAMPS)
                    ecrivain.writeheader()
                    for numero, ligne in transactions.items():
                        ecrivain.writerow({**ligne, "transaction_id": f"{numero:06d}"})
                    flux.flush()
                    os.fsync(flux.fileno())
                    flux.close()
                    os.replace(temporaire, self.fichier)
                finally:
                    temporaire.unlink(missing_ok=True)

    def lister_transactions(self):
        """Instantané en lecture seule pour T13; aucun changement de transaction."""
        return [dict(ligne) for _, ligne in sorted(self._charger().items())]

    def places_actives(self):
        return {ligne["place"]: ("reserve" if ligne["etat"] == "CREEE" else "occupe")
                for ligne in self._charger().values() if ligne["etat"] != "TERMINEE"}

    def creer_transaction(self, place: str, identifiant_rfid: int) -> int:
        if not isinstance(place, str) or not place.strip():
            raise ValueError("La réservation doit fournir une place.")
        if type(identifiant_rfid) is not int or identifiant_rfid < 0:
            raise ValueError("Identifiant RFID invalide.")
        with self._modification() as transactions:
            if any(ligne["place"] == place.strip() and ligne["etat"] != "TERMINEE"
                   for ligne in transactions.values()):
                raise ValueError("Cette place a déjà une transaction active.")
            numero = max(transactions, default=0) + 1
            if numero > 999999:
                raise ValueError("Tous les numéros à six chiffres ont été attribués.")
            transactions[numero] = dict(transaction_id=numero, place=place.strip(),
                                        identifiant_rfid=identifiant_rfid, etat="CREEE",
                                        creation=time.time(), rangement=None,
                                        tarif_centimes_minute=self.tarif)
        return numero

    @staticmethod
    def _actualiser_retrait(ligne, maintenant):
        if ligne["etat"] == "PAIEMENT_EN_ATTENTE":
            if maintenant >= ligne["demande_retrait"] + DELAI_PAIEMENT:
                ligne.update(etat="EN_STATIONNEMENT", demande_retrait=None)

    def obtenir_transaction(self, transaction_id: int, maintenant=None) -> dict | None:
        ligne = self._charger().get(transaction_id)
        if ligne is not None:
            instant = time.time() if maintenant is None else maintenant
            self._actualiser_retrait(ligne, instant)
        return ligne

    def confirmer_rangement(self, transaction_id: int, horodatage: float) -> bool:
        with self._modification() as transactions:
            ligne = transactions.get(transaction_id)
            if ligne is None or ligne["etat"] != "CREEE":
                return False
            if not math.isfinite(horodatage) or horodatage < ligne["creation"]:
                return False
            ligne.update(etat="EN_STATIONNEMENT", rangement=horodatage)
        return True

    def calculer_montant(self, transaction_id: int, maintenant: float) -> int:
        ligne = self.obtenir_transaction(transaction_id, maintenant)
        if ligne is None:
            raise KeyError(f"Transaction inconnue : {transaction_id}")
        if ligne["etat"] == "CREEE":
            return 0
        if ligne["etat"] in ("PAIEMENT_EN_ATTENTE", "SUSPENDUE", *ETATS_PAYES):
            maintenant = ligne["demande_retrait"]
        elif ligne["etat"] != "EN_STATIONNEMENT":
            raise ValueError("État incompatible avec le calcul en stationnement.")
        return self._montant_stationnement(ligne, maintenant)

    @staticmethod
    def _montant_stationnement(ligne, maintenant):
        duree = maintenant - ligne["rangement"]
        if not math.isfinite(duree) or duree < 0:
            raise ValueError("Horodatage de calcul invalide.")
        return math.ceil(duree / 60) * ligne["tarif_centimes_minute"]

    def demander_retrait(self, transaction_id: int, maintenant=None) -> dict:
        """Ouvre une fenêtre de paiement ou retourne celle déjà en cours."""
        with self._modification() as transactions:
            instant = time.time() if maintenant is None else maintenant
            if not math.isfinite(instant):
                raise ValueError("Horodatage de retrait invalide.")
            ligne = transactions[transaction_id]
            self._actualiser_retrait(ligne, instant)
            if ligne["etat"] == "EN_STATIONNEMENT":
                ligne.update(etat="PAIEMENT_EN_ATTENTE", demande_retrait=instant)
            elif ligne["etat"] != "PAIEMENT_EN_ATTENTE":
                raise ValueError("Le véhicule doit être rangé pour demander le retrait.")
            debut = ligne["demande_retrait"]
            return {"etat": ligne["etat"],
                    "montant_centimes": self._montant_stationnement(ligne, debut),
                    "echeance": debut + DELAI_PAIEMENT}

    def annuler_demande_retrait(self, transaction_id: int) -> bool:
        with self._modification() as transactions:
            ligne = transactions.get(transaction_id)
            if ligne is None:
                return False
            self._actualiser_retrait(ligne, time.time())
            if ligne["etat"] != "PAIEMENT_EN_ATTENTE":
                return False
            ligne.update(etat="EN_STATIONNEMENT", demande_retrait=None)
        return True

    def confirmer_paiement(self, transaction_id: int, rfid: int) -> bool:
        """T02 débite une seule carte, avec le numéro de transaction comme clé unique.

        debiter(numero, carte, centimes, echeance) confirme par True ou refuse
        définitivement par False. T02 contrôle le délai avant de débiter.
        verifier_debit(numero, carte, centimes) consulte le résultat sans débiter :
        False signifie qu'aucun débit de cette tentative ne pourra aboutir.
        Une exception ou un résultat indéterminé garde la transaction suspendue.
        """
        if type(rfid) is not int or rfid < 0:
            raise ValueError("Identifiant RFID invalide.")
        # Sérialise aussi les vérifications après interruption du premier appel.
        with verrou_exclusif(self.fichier.with_suffix(".paiement.lock")):
            with self._modification() as transactions:
                ligne = transactions.get(transaction_id)
                if ligne is None:
                    return False
                if ligne["etat"] in ETATS_PAYES:
                    return True
                self._actualiser_retrait(ligne, time.time())
                reprise = ligne["etat"] == "SUSPENDUE"
                if not reprise and ligne["etat"] != "PAIEMENT_EN_ATTENTE":
                    return False
                if self.comptes is None:
                    raise RuntimeError("Service T02 indisponible.")
                if reprise:
                    rfid = ligne["rfid_paiement"]
                debut = ligne["demande_retrait"]
                montant = self._montant_stationnement(ligne, debut)
                ligne.update(etat="SUSPENDUE", rfid_paiement=rfid)

            # L'intention est enregistrée avant tout effet sur le solde.
            if reprise:
                resultat = self.comptes.verifier_debit(transaction_id, rfid, montant)
            else:
                resultat = self.comptes.debiter(transaction_id, rfid, montant,
                                               debut + DELAI_PAIEMENT)
            if type(resultat) is not bool:
                raise RuntimeError("Résultat T02 indéterminé. Vérification requise.")

            with self._modification() as transactions:
                ligne = transactions[transaction_id]
                if resultat:
                    ligne["etat"] = "PAYEE"
                else:
                    ligne.update(etat="PAIEMENT_EN_ATTENTE", rfid_paiement=None)
                    self._actualiser_retrait(ligne, time.time())
            return resultat

    def commencer_retrait(self, transaction_id: int) -> bool:
        """T12 signale le début de la récupération du véhicule payé."""
        with self._modification() as transactions:
            ligne = transactions.get(transaction_id)
            if ligne is None or ligne["etat"] not in ("PAYEE", "RETRAIT_EN_COURS"):
                return False
            if ligne["etat"] == "PAYEE":
                ligne.update(etat="RETRAIT_EN_COURS", debut_retrait=time.time())
            return True

    def confirmer_sortie(self, transaction_id: int) -> bool:
        """T12 appelle cette méthode après confirmation du retrait manuel par IR."""
        with self._modification() as transactions:
            ligne = transactions.get(transaction_id)
            if ligne is None or ligne["etat"] not in ("RETRAIT_EN_COURS", "TERMINEE"):
                return False
            if ligne["etat"] == "RETRAIT_EN_COURS":
                ligne.update(etat="TERMINEE", sortie=time.time())
            return True
