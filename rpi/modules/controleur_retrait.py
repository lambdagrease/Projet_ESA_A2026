"""T12 : orchestration du retrait, sans attente bloquante.

La validation mecanique reste obligatoire dans retrait_physique.py.
"""
from dataclasses import dataclass
from time import monotonic

NIVEAU_RAMPE = 0  # Convention T08/T11, a confirmer sur la mecanique.


@dataclass(frozen=True)
class Commande:
    numero: int
    action: str
    cible: int


class ControleurRetrait:
    def __init__(self, envoyer, confirmer_sortie, arret_physique,
                 horloge=monotonic):
        self.envoyer = envoyer
        self.confirmer_sortie = confirmer_sortie
        self.arret_physique = arret_physique
        self.horloge = horloge
        self.etat = 'repos'
        self.commande = None
        self.erreur = None
        self._numero = 0
        self._limite = None
        self._plan = []
        self._index = 0
        self.transaction = None
        self.indice_ir = None
        self._place_presente = True
        self._sortie_presente = False
        self._arrivee = False

    def demarrer(self, transaction, etage, position, indice_ir,
                 paiement_confirme, sortie_libre, place_occupee,
                 mecanique_disponible):
        if self.etat not in ('repos', 'termine'):
            return False
        if not all((paiement_confirme, sortie_libre, place_occupee,
                    mecanique_disponible)):
            return False
        if etage not in (1, 2) or not 1 <= position <= 7:
            return False
        if indice_ir != (etage - 1) * 7 + position - 1:
            return False
        self.transaction = transaction
        self.indice_ir = indice_ir
        self.erreur = None
        self._place_presente = True
        self._sortie_presente = False
        self._arrivee = False
        # (action, cible/position attendue, delai maximal en secondes)
        # Relire la rotation juste avant chaque mouvement vertical court.
        self._plan = [
            ('verifier_bras_retracte', 1, 3),
            ('verifier_etage', NIVEAU_RAMPE, 3),
            ('verifier_orientation', 0, 3),
            ('aller_etage', etage, 360),
            ('tourner', position, 30),
            ('deployer', 2, 30),
            ('verifier_orientation', position, 3),
            ('soulever', etage, 6),
            ('retracter', 1, 30),
            ('attendre_place_libre', 0, 10),
            ('tourner', 0, 30),
            ('aller_etage', NIVEAU_RAMPE, 360),
            ('deployer', 2, 30),
            ('verifier_orientation', 0, 3),
            ('abaisser', NIVEAU_RAMPE, 6),
            ('retracter', 1, 30),
            ('attendre_arrivee', 1, 10),
            ('attendre_retrait', 0, 300),
        ]
        self._index = 0
        self._lancer()
        return self.etat != 'defaut'

    def _lancer(self):
        if self.etat == 'defaut':
            return
        action, cible, delai = self._plan[self._index]
        self.etat = action
        self.commande = None
        self._limite = self.horloge() + delai
        if action == 'attendre_place_libre':
            if not self._place_presente:
                self._suivant()
            return
        if action == 'attendre_arrivee':
            if self._arrivee and self._sortie_presente:
                self._suivant()
            return
        if action == 'attendre_retrait':
            return
        self._numero = (self._numero + 1) % 255
        self.commande = Commande(self._numero, action, cible)
        try:
            self.envoyer(self.commande)
        except Exception as exc:
            self.arreter(f'Envoi {action} impossible : {exc}')

    def _suivant(self):
        self.commande = None
        self._index += 1
        self._lancer()

    def reponse(self, sequence, resultat, position):
        cmd = self.commande
        if cmd is None or sequence != cmd.numero:
            return
        if self.horloge() >= self._limite:
            self.arreter(f'Delai depasse : {cmd.action}')
            return
        if resultat == 'accepte':
            return
        if resultat != 'termine' or position != cmd.cible:
            self.arreter(f'{cmd.action} : {resultat}, position {position}')
            return
        self._suivant()

    def presence_ir_place(self, indice, present):
        if indice != self.indice_ir or self.etat in ('repos', 'termine', 'defaut'):
            return
        if type(present) is not bool:
            self.arreter('Etat IR place invalide')
            return
        if not present and self._index < 7:
            self.arreter('Place liberee avant la prise du vehicule')
            return
        if present and self._index > 9:
            self.arreter('Place redevenue occupee pendant le retrait')
            return
        self._place_presente = present
        if self.etat == 'attendre_place_libre' and not present:
            self._suivant()

    def presence_ir_sortie(self, present):
        if self.etat in ('repos', 'termine', 'defaut'):
            return
        if type(present) is not bool:
            self.arreter('Etat IR rampe invalide')
            return
        ancien = self._sortie_presente
        self._sortie_presente = present
        if present:
            if self._index < 14:
                self.arreter('Rampe occupee avant la restitution')
                return
            self._arrivee = True
            if self.etat == 'attendre_arrivee':
                self._suivant()
        elif ancien and self._arrivee:
            if self.etat != 'attendre_retrait':
                self.arreter('Vehicule retire avant la fin mecanique')
                return
            try:
                self.confirmer_sortie(self.transaction)
            except Exception as exc:
                self.arreter(f'Cloture impossible : {exc}')
                return
            self.etat = 'termine'
            self.commande = None
            self._limite = None

    def mettre_a_jour(self):
        if self.etat in ('repos', 'termine', 'defaut'):
            return
        if self._limite is not None and self.horloge() >= self._limite:
            self.arreter(f'Delai depasse : {self.etat}')

    def arreter(self, raison):
        if self.etat in ('repos', 'termine', 'defaut'):
            return
        self.erreur = str(raison)
        self.etat = 'defaut'
        self.commande = None
        self._limite = None
        print(f'[T12] DEFAUT : {self.erreur}')
        try:
            self.arret_physique()
        except Exception as exc:
            print(f'[T12] Envoi arret impossible : {exc}')
