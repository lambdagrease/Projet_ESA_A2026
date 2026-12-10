"""Demi-cycle de transfert à un étage. Un seul contrôleur de mouvement sur le Pi."""
from .arbitrage_elevation import liberer, reserver, sequence_suivante
from PyQt6.QtCore import QObject, QTimer, pyqtSignal


class TransfertVoiture(QObject):
    termine = pyqtSignal()
    echec = pyqtSignal(str)

    def __init__(self, transport, parent=None):
        super().__init__(parent)
        self.transport = transport
        self.etapes = []
        self.sequence = 0x40
        self.etage = None
        self.minuterie = QTimer(self)
        self.minuterie.setSingleShot(True)
        self.minuterie.timeout.connect(lambda: self.interrompre("Délai dépassé"))
        transport.elevation_etat_recu.connect(self._elevation)
        transport.bras_etat_recu.connect(self._bras)

    def deposer_voiture(self, etage):
        self._demarrer(etage, monter=True)

    def retirer_voiture(self, etage):
        self._demarrer(etage, monter=False)

    def _demarrer(self, etage, monter):
        if self.etapes:
            raise RuntimeError("Transfert déjà en cours")
        if type(etage) is not int or etage not in (0, 1, 2):
            raise ValueError("Étage invalide")
        reserver(self.transport, self)
        self.etage = etage
        # Lire bras et niveau, puis deux courts mouvements autour du déploiement.
        if etage == 0 and not monter:
            # Prendre la voiture à l'entrée.
            self.etapes = [
                (0x120, 3),  # Vérifier que le bras est rétracté
                (0x100, 2),  # Vérifier que le chariot est à l'étage 0
                (0x120, 1),  # Allonger le bras
                (0x100, 3),  # Monter de 900 pas
                (0x120, 2),  # Rétracter le bras
                (0x120, 3),  # Relire et vérifier sa position avant le trajet
            ]
        elif monter:
            # Déposer la voiture une fois aligné avec la place.
            self.etapes = [
                (0x120, 3),  # Vérifier que le bras est rétracté
                (0x100, 2),  # Vérifier l'étage demandé
                (0x120, 1),  # Allonger directement le bras
                (0x100, 4),  # Descendre de 900 pas
                (0x120, 2),  # Rétracter le bras
            ]
        else:
            # Reprendre une voiture déjà stationnée à un étage.
            self.etapes = [
                (0x120, 3),
                (0x100, 2),
                (0x100, 4),  # Descendre avant de passer sous la voiture
                (0x120, 1),
                (0x100, 3),  # Soulever la voiture
                (0x120, 2),
            ]

        self._envoyer()

    def _envoyer(self):
        identifiant, action = self.etapes[0]
        self.sequence = sequence_suivante(self.transport)
        self.minuterie.start(360_000)
        try:
            self.transport.envoyer(identifiant, bytes((self.sequence, action, 0)))
        except OSError as erreur:
            self.interrompre(str(erreur))

    def _elevation(self, sequence, etat, niveau, erreur, fiabilite):
        self._retour(0x100, sequence, etat, erreur,
                     niveau == self.etage and fiabilite in (1, 2))

    def _bras(self, sequence, etat, position, erreur):
        if self.etapes:
            attendu = 2 if self.etapes[0] == (0x120, 1) else 1
            self._retour(0x120, sequence, etat, erreur, position == attendu)

    def _retour(self, identifiant, sequence, etat, erreur, position_ok):
        if not self.etapes or sequence != self.sequence or identifiant != self.etapes[0][0]:
            return
        if etat == 1 and erreur == 0:
            return
        if etat != 2 or erreur or not position_ok:
            self.interrompre(f"Réponse inattendue : état {etat}, défaut {erreur}")
            return
        self.minuterie.stop()
        self.etapes.pop(0)
        if self.etapes:
            self._envoyer()
        else:
            liberer(self.transport, self)
            self.termine.emit()

    def interrompre(self, raison="Interruption demandée"):
        if not self.etapes:
            return
        identifiant, action = self.etapes[0]
        self.etapes.clear()
        self.minuterie.stop()
        if (identifiant, action) not in ((0x120, 3), (0x100, 2)):
            self.sequence = sequence_suivante(self.transport)
            try:
                self.transport.envoyer(identifiant, bytes((self.sequence, 0, 0)))
            except OSError:
                raison += " | envoi de l'arrêt impossible"
        liberer(self.transport, self)
        self.echec.emit(raison)
