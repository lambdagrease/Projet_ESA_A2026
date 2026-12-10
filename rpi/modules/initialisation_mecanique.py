"""Référencement commun ESA, séquentiel, sans deuxième émetteur heartbeat."""
import fcntl
import secrets
from pathlib import Path
from time import monotonic

from modules.memoire_defauts import MemoireDefauts


class InitialisationMecanique:
    def __init__(self, envoyer, dossier, informer=print, horloge=monotonic):
        self.envoyer = envoyer
        self.dossier = Path(dossier)
        self.memoire = MemoireDefauts(self.dossier)
        self.informer = informer
        self.horloge = horloge
        self.etat = 'attente_operateur'
        self.message = 'Confirmer la zone dégagée, la plateforme vide et le banc prêt.'
        self.hb = None
        self.verrou = None
        self.numero = secrets.randbelow(255)
        self.attente = None
        self.echeance = 0
        self.mouvement_demande = False
        self.ir = {}

    @property
    def pret(self):
        return (self.etat == 'termine' and self.hb is not None
                and self.hb[0] in (1, 2) and self.horloge() - self.hb[1] < 1.5)

    @property
    def actif(self):
        return self.verrou is not None

    def _etat(self, etat, message, delai=5):
        self.etat = etat
        self.message = message
        self.echeance = self.horloge() + delai
        self.informer(message)

    def _liberer(self):
        if self.verrou is not None:
            self.verrou.close()
            self.verrou = None

    def demarrer(self):
        if self.etat != 'attente_operateur':
            return False
        try:
            fichier = open(self.dossier / 'depot_t11.lock', 'a+b')
            try:
                fcntl.flock(fichier, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BaseException:
                fichier.close()
                raise
            self.verrou = fichier
            mem = self.memoire.lire()
            if mem.blocage:
                raise RuntimeError(mem.message)
            self._etat('heartbeat', 'Attente du heartbeat HAUT disponible…')
        except (OSError, RuntimeError) as erreur:
            self._echec(str(erreur))
            return False
        return True

    def _commande(self, ident, action, cible, phase, message, delai, mouvement=False):
        self.numero = (self.numero + 1) % 255
        self.attente = (ident + 0x100, self.numero, phase, False)
        self._etat(phase, message, delai)
        if mouvement:
            self.mouvement_demande = True
        self.envoyer(ident, bytes((self.numero, action, cible)))

    def _demande_ir(self, phase):
        self.ir.clear()
        self._etat(phase, 'Vérification des capteurs IR…')
        self.envoyer(0x302, b'\xff')

    def _echec(self, raison):
        if self.etat == 'defaut':
            return
        if self.actif and self.mouvement_demande:
            try:
                self.envoyer(0x001, bytes((0, 3, 0)))
            except OSError as erreur:
                raison += f' | arrêt CAN non transmis : {erreur}'
            try:
                self.memoire.signaler('T11', f'Initialisation commune : {raison}')
            except (OSError, ValueError) as erreur:
                raison += f' | mémoire défaut non écrite : {erreur}'
        self.attente = None
        self._liberer()
        self._etat('defaut', f'Initialisation interrompue : {raison}. Vérification du banc requise.')

    def annuler(self):
        if self.etat not in ('termine', 'defaut'):
            self._echec('annulation opérateur')

    def confirmer_load(self):
        if self.etat != 'confirmation_load' or not self.actif:
            return False
        if self.hb is None or self.hb[0] != 1 or self.horloge() - self.hb[1] >= 1.5:
            self._echec('heartbeat HAUT non disponible pour la référence LOAD')
            return False
        self._etat('avant_load', 'Origine LOAD confirmée par l’opérateur.')
        return True

    def tick(self):
        if self.etat in ('attente_operateur', 'defaut'):
            return
        now = self.horloge()
        recent = self.hb is not None and now - self.hb[1] < 1.5
        if self.etat == 'termine':
            if not recent or self.hb[0] not in (1, 2):
                self._echec('heartbeat HAUT perdu après initialisation')
            return
        if self.etat != 'heartbeat' and (not recent or self.hb[0] not in (1, 2)):
            self._echec('heartbeat HAUT perdu ou défaut signalé')
            return
        if now >= self.echeance:
            self._echec(f'délai dépassé ({self.etat})')
            return
        if not recent or self.hb[0] != 1:
            return
        try:
            if self.etat == 'heartbeat':
                self._demande_ir('ir_initial')
            elif self.etat == 'avant_lecture_bras':
                self._commande(0x120, 3, 0, 'lecture_bras', 'Lecture de la position du bras…', 2)
            elif self.etat == 'avant_bras':
                self._commande(0x120, 2, 0, 'bras', 'Rétraction du bras…', 30, True)
            elif self.etat == 'avant_lecture_etage':
                self._commande(0x100, 2, 0, 'lecture_etage', 'Lecture de l’étage…', 2)
            elif self.etat == 'avant_etage':
                self._commande(0x100, 1, 0, 'etage', 'Référencement de l’ascenseur…', 360, True)
            elif self.etat == 'avant_load':
                self._commande(0x110, 3, 0, 'load', 'Mémorisation de la référence LOAD…', 2, True)
            elif self.etat == 'avant_ir':
                self._demande_ir('ir_final')
        except OSError as erreur:
            self._echec(str(erreur))

    def recevoir(self, ident, data):
        if ident == 0x041:
            self.hb = (data[1], self.horloge()) if len(data) == 2 else None
            if self.actif and (self.hb is None or self.hb[0] in (3, 4)):
                self._echec('STM32 HAUT arrêté ou en défaut')
            return
        if not self.actif:
            return
        if ((1 <= ident <= 4 and len(data) == 3) or
                (0x10 <= ident <= 0x13 and len(data) == 4 and data[2] == 2)):
            self._echec('arrêt ou défaut reçu sur CAN')
            return
        if ident == 0x311 and len(data) == 3 and data[2] == 1 and data[0] == 1:
            self._echec('rampe occupée pendant le référencement')
            return
        if self.etat in ('ir_initial', 'ir_final'):
            if ident == 0x301 and len(data) == 4 and data[3] == 1 and not data[1] & 0xC0:
                self.ir[ident] = True
            elif ident == 0x311 and len(data) == 3 and data[2] == 1 and data[0] in (0, 1):
                self.ir[ident] = data[0] == 0
            if 0x301 in self.ir and 0x311 in self.ir:
                if self.ir[0x311] is not True:
                    self._echec('rampe occupée pendant le référencement')
                elif self.etat == 'ir_initial':
                    self._etat('avant_lecture_bras', 'Capteurs valides ; rampe libre.')
                else:
                    self._liberer()
                    self._etat('termine', 'Initialisation terminée : bras rétracté, étage 0, LOAD, IR valides.')
            return
        if self.attente is None:
            return
        rep, numero, phase, accepte = self.attente
        if ident != rep or not data or data[0] != numero:
            return
        if len(data) != (5 if rep == 0x200 else 4):
            self._echec('réponse axe de taille invalide')
            return
        _, resultat, position, defaut = data[:4]
        if phase == 'lecture_etage' and (resultat, position, defaut, data[4]) == (0, 255, 0x12, 0):
            self.attente = None
            self._etat('avant_etage', 'Origine de l’ascenseur inconnue.')
            return
        if defaut or resultat not in (1, 2):
            self._echec(f'{phase} refusé : résultat {resultat:02X}, défaut {defaut:02X}')
            return
        if resultat == 1:
            if phase not in ('bras', 'etage'):
                self._echec(f'{phase} : axe déjà en mouvement')
                return
            self.attente = (rep, numero, phase, True)
            return
        self.attente = None
        if phase in ('bras', 'etage') and not accepte:
            self._echec(f'{phase} : confirmation sans acceptation préalable')
            return
        if phase == 'lecture_bras' and position in (0, 1, 2):
            self._etat('avant_lecture_etage' if position == 1 else 'avant_bras',
                       'Bras déjà rétracté.' if position == 1 else 'Bras à référencer.')
        elif phase == 'bras' and position == 1:
            self._etat('avant_lecture_etage', 'Bras rétracté confirmé.')
        elif phase == 'lecture_etage' and data[4] in (1, 2) and position in (0, 1, 2):
            if position == 0:
                self._etat('confirmation_load', 'Confirmer que la plateforme est réellement alignée LOAD.', 120)
            else:
                self._etat('avant_etage', 'Ascenseur à ramener à 0.')
        elif phase == 'etage' and position == 0 and data[4] in (1, 2):
            self._etat('confirmation_load', 'Étage 0 confirmé. Vérifier physiquement l’alignement LOAD.', 120)
        elif phase == 'load' and position == 0:
            self._etat('avant_ir', 'Référence LOAD enregistrée.')
        else:
            self._echec(f'{phase} : position ou validité inattendue')
