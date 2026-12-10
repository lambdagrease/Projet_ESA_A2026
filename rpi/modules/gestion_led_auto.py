"""Affichage des places, sans modification des réservations ni des actionneurs."""
from dataclasses import dataclass
from time import monotonic

PLACES = tuple(f"E{etage}.{place}" for etage in (1, 2) for place in range(1, 8))
VERT = (0, 255, 0, 0)
BLEU = (0, 0, 255, 0)
ROUGE = (255, 0, 0, 0)
ORANGE = (255, 100, 0, 0)
INCONNU = (255, 255, 0, 1)


def couleur_place(etat, libre_ir):
    """Un vert exige une mesure IR récente et aucune réservation/transaction."""
    if etat == "maintenance":
        return ORANGE
    if etat == "defaut" or libre_ir is None:
        return INCONNU
    if libre_ir is False or etat == "occupe":
        return ROUGE
    if etat == "reserve":
        return BLEU
    if etat == "libre" and libre_ir is True:
        return VERT
    return INCONNU


def etats_logiques(gestion, transactions):
    """Transactions actuelles + réservations temporaires, en lecture seule.

    Le dictionnaire gestion.places peut conserver un ancien 'occupe' après
    retrait. Les transactions courantes sont donc la source persistante.
    Les marqueurs explicites maintenance/defaut sont conservés.
    """
    actifs = transactions.places_actives()
    resultat = {place: actifs.get(place, "libre") for place in PLACES}
    maintenant = gestion.horloge()
    for reservation in gestion.reservations.values():
        place = reservation["place"]
        if (place in resultat and not reservation["confirmee"]
                and reservation["expiration"] > maintenant and place not in actifs):
            resultat[place] = "reserve"
    for place, etat in gestion.obtenir_places().items():
        if place in resultat and etat in ("maintenance", "defaut"):
            resultat[place] = etat
    return resultat


@dataclass
class EnAttente:
    sequence: int
    place: str
    couleur: tuple
    depart: float


class GestionLEDAuto:
    """Une commande maximum par tick, une attente par STM, ACK vérifiés.

    Les séquences sont allouées par le transport commun aux places/plafonds.
    Un rappel toutes les 10 s restaure les couleurs après redémarrage d'un STM.
    """
    def __init__(self, envoyer_place, prochaine_sequence, *, horloge=monotonic,
                 journal=print, delai_ack=0.8, rappel=10.0):
        self.envoyer_place = envoyer_place
        self.prochaine_sequence = prochaine_sequence
        self.horloge = horloge
        self.journal = journal
        self.delai_ack = delai_ack
        self.rappel = rappel
        self.desirees = {place: INCONNU for place in PLACES}
        self.confirmees = {}
        self.attentes = {}
        self.reessayer = {}
        self.derniers_messages = {}
        self.curseur = 0
        self.prochain_envoi = 0.0

    def definir_etats(self, etats, libres_ir):
        for place in PLACES:
            self.desirees[place] = couleur_place(etats.get(place, "inconnu"),
                                                 libres_ir.get(place))

    def _signaler(self, cible, message):
        if self.derniers_messages.get(cible) != message:
            self.journal(f"[LED {'bas' if cible == 0 else 'haut'}] {message}")
            self.derniers_messages[cible] = message

    def recevoir_ack(self, sequence, cible, resultat):
        attente = self.attentes.get(cible)
        if attente is None or sequence != attente.sequence or resultat not in (0, 1, 2):
            return
        maintenant = self.horloge()
        if maintenant - attente.depart >= self.delai_ack:
            return  # Une confirmation tardive ne valide pas la consigne courante.
        del self.attentes[cible]
        if resultat == 1:
            self.confirmees[attente.place] = (attente.couleur, maintenant)
            self.reessayer.pop(attente.place, None)
            if cible in self.derniers_messages:
                self._signaler(cible, "Communication rétablie.")
                self.derniers_messages.pop(cible, None)
        else:
            self.reessayer[attente.place] = maintenant + 2.0
            self._signaler(cible, "Commande refusée." if resultat == 0 else "Erreur SPI.")

    def actualiser(self):
        maintenant = self.horloge()
        for cible, attente in list(self.attentes.items()):
            if maintenant - attente.depart >= self.delai_ack:
                del self.attentes[cible]
                self.reessayer[attente.place] = maintenant + 2.0
                self._signaler(cible, "Aucune confirmation CAN; nouvelle tentative prévue.")
        if maintenant < self.prochain_envoi:
            return
        for _ in PLACES:
            place = PLACES[self.curseur]
            self.curseur = (self.curseur + 1) % len(PLACES)
            cible, numero = int(place[1]) - 1, 8 - int(place[3])
            if cible in self.attentes or maintenant < self.reessayer.get(place, 0):
                continue
            couleur = self.desirees[place]
            ancienne = self.confirmees.get(place)
            if ancienne is not None and ancienne[0] == couleur and maintenant - ancienne[1] < self.rappel:
                continue
            sequence = self.prochaine_sequence()
            attente = EnAttente(sequence, place, couleur, maintenant)
            self.attentes[cible] = attente
            self.prochain_envoi = maintenant + 0.1
            try:
                self.envoyer_place(sequence, cible, numero, *couleur)
            except OSError as erreur:
                self.attentes.pop(cible, None)
                self.reessayer[place] = maintenant + 2.0
                self._signaler(cible, f"Envoi CAN impossible : {erreur}")
            return
