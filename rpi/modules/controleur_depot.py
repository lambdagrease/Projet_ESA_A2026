"""Séquence T11 côté Pi. Les adaptateurs fournissent les fins de mouvement."""
from dataclasses import dataclass
from time import monotonic


@dataclass(frozen=True)
class Commande:
    numero: int
    action: str
    cible: int | None = None


@dataclass(frozen=True)
class Preparation:
    place_reservee_libre: bool
    entree_detectee: bool
    depot_confirme: bool
    voiture_sur_rampe: bool
    mecanique_disponible: bool


class ControleurDepot:
    def __init__(self, envoyer, debut_facturation, horloge=monotonic,
                 delai_mouvement=30, delai_ir=5, *, physique=False):
        self.physique = physique
        self.envoyer = envoyer
        self.debut_facturation = debut_facturation
        self.horloge = horloge
        self.delai_mouvement = delai_mouvement
        self.delai_ir = delai_ir
        self.etat = "repos"
        self.commande = None
        self.numero = 0
        self.confirme = False
        self.erreur = ""

    def demarrer(self, transaction, etage, position, indice_ir, preparation):
        if self.etat not in ("repos", "termine"):
            return False
        if etage not in (1, 2) or not 1 <= position <= 7 or not 0 <= indice_ir <= 13:
            return False
        if not all(vars(preparation).values()):
            return False
        self.transaction = transaction
        self.indice_ir = indice_ir
        self.confirme = False
        self.ir_present = False
        etapes = [
            ("verifier_bras_retracte", 1), ("verifier_etage", 0),
            ("verifier_orientation", 0), ("deployer", 2), ("soulever", None),
            ("retracter", 1), ("verifier_bras_retracte", 1),
            ("aller_etage", etage), ("tourner", position), ("deployer", 2),
            ("abaisser", None), ("attendre_ir", None), ("retracter", 1),
            ("tourner", 0), ("aller_etage", 0),
        ]
        if self.physique:
            # Relire T09 après chaque déploiement, juste avant la course courte.
            etapes.insert(4, ("verifier_orientation", 0))
            etapes.insert(11, ("verifier_orientation", position))
        self.etapes = iter(etapes)
        self._avancer()
        return True

    def _avancer(self):
        self.commande = None
        action, cible = next(self.etapes, ("termine", None))
        if action == "termine":
            self.etat = action
        elif action == "attendre_ir":
            self.etat = action
            self.echeance = self.horloge() + self.delai_ir
            if self.ir_present:
                self._confirmer()
        else:
            self.etat = "mouvement"
            self.numero = (self.numero + 1) % 255
            self.commande = Commande(self.numero, action, cible)
            delai = self.delai_mouvement
            if self.physique:
                if action == "aller_etage":
                    delai = 360
                elif action.startswith("verifier"):
                    delai = 2
                elif action in ("soulever", "abaisser"):
                    delai = 7
            self.echeance = self.horloge() + delai
            try:
                self.envoyer(self.commande)
            except OSError as erreur:
                self.arreter(str(erreur))

    def reponse(self, numero, resultat, position=None):
        """L'adaptateur associe la réponse de l'axe à la commande d'origine."""
        self.mettre_a_jour()
        cmd = self.commande
        if cmd is None or cmd.numero != numero or resultat == "accepte":
            return
        if resultat != "termine" or (cmd.cible is not None and position != cmd.cible):
            self.arreter(f"{cmd.action} : {resultat}, position {position}")
            return
        self._avancer()

    def presence_ir(self, indice, present):
        self.mettre_a_jour()
        if self.etat not in ("mouvement", "attendre_ir") or indice != self.indice_ir or self.confirme:
            return
        if self.etat == "attendre_ir":
            if present:
                self._confirmer()
        elif self.commande.action == "abaisser":
            self.ir_present = present
        elif present:
            self.arreter("Place occupée avant l'abaissement")

    def _confirmer(self):
        self.confirme = True
        try:
            self.debut_facturation(self.transaction)
        except Exception as erreur:
            self.arreter(f"Facturation à vérifier : {erreur}")
            return
        self._avancer()

    def mettre_a_jour(self):
        if self.etat in ("mouvement", "attendre_ir") and self.horloge() >= self.echeance:
            self.arreter(f"Délai dépassé : {self.commande or self.etat}")

    def arreter(self, motif):
        """Bloque la progression logicielle. L'arrêt physique relève de l'adaptateur."""
        self.erreur = motif
        self.etat = "defaut"
        self.commande = None
