"""Observation T11 : lecture uniquement, aucune autorisation de mouvement."""
from time import monotonic


class EtatDepot:
    def __init__(self, horloge=monotonic, *, delai_ir=65):
        self.horloge = horloge
        self.delai_ir = delai_ir
        self.heartbeat = None
        self.places = None
        self.rampe = None
        self.axes = {}
        self.conflits = set()

    def _complet(self, nom, valeur, compteur, valide):
        ancien = getattr(self, nom)
        if (ancien is not None and ancien[2] and valide
                and ancien[1] == compteur and ancien[0] != valeur):
            self.conflits.add(nom)
        setattr(self, nom, (valeur, compteur, valide, self.horloge()))

    def recevoir(self, ident, data):
        """Accepte les trames standard déjà décodées par RecepteurCAN."""
        t = self.horloge()
        if ident == 0x041:
            if self.heartbeat is None or t - self.heartbeat[1] >= 1.5 or len(data) != 2:
                self.axes.clear()
            self.heartbeat = (data[1], t) if len(data) == 2 else None
        elif ident == 0x301:
            if len(data) != 4 or data[3] not in (0, 1) or data[1] & 0xC0:
                self.places = None
                return
            self._complet('places', int.from_bytes(data[:2], 'little'), data[2], data[3] == 1)
        elif ident == 0x311:
            if len(data) != 3 or data[0] not in (0, 1) or data[2] not in (0, 1):
                self.rampe = None
                return
            self._complet('rampe', bool(data[0]), data[1], data[2] == 1)
        elif ident in (0x300, 0x310):
            nom = 'places' if ident == 0x300 else 'rampe'
            # Un événement seul n'est pas une photographie complète valide.
            # Attendre le prochain état complet pour afficher un état certain.
            setattr(self, nom, None)
        elif ident in (0x200, 0x210, 0x220):
            taille = 5 if ident == 0x200 else 4
            if len(data) != taille:
                self.axes.pop(ident, None)
                return
            _, resultat, position, defaut = data[:4]
            if resultat == 2 and defaut == 0 and (ident != 0x200 or data[4] in (1, 2)):
                self.axes[ident] = (position, t)
            else:
                self.axes.pop(ident, None)

    def _ir(self, nom):
        etat = getattr(self, nom)
        if etat is None or nom in self.conflits or not etat[2]:
            return None
        # Période complète du BAS : 60 s. Marge de diagnostic uniquement.
        if self.horloge() - etat[3] >= self.delai_ir:
            return None
        return etat[0]

    def bilan(self, place):
        if not isinstance(place, str) or len(place) != 4 or place[0] != 'E' or place[1] not in '12' or place[2] != '.' or place[3] not in '1234567':
            raise ValueError('Place attendue : E1.1 à E2.7')
        indice = (int(place[1]) - 1) * 7 + int(place[3]) - 1
        masque = self._ir('places')
        hb = self.heartbeat
        hb_recent = hb is not None and self.horloge() - hb[1] < 1.5
        def axe(ident, cible):
            # Dernière réponse observée, jamais une certification de position.
            return (self.axes[ident][0] == cible
                    if hb_recent and ident in self.axes
                    and self.horloge() - self.axes[ident][1] < 15 else None)
        return {
            'heartbeat_haut': hb[0] if hb_recent else None,
            'place_libre': None if masque is None else not bool(masque & (1 << indice)),
            'rampe_occupee': self._ir('rampe'),
            'derniere_reponse_bras_retracte': axe(0x220, 1),
            'derniere_reponse_etage_0': axe(0x200, 0),
            'derniere_reponse_rotation_load': axe(0x210, 0),
            'conflits_ir': sorted(self.conflits),
        }
