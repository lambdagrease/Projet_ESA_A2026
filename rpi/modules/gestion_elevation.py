"""Suivi d'une demande d'étage sur le transport CAN de la borne."""
from .arbitrage_elevation import liberer, reserver, sequence_suivante
from PyQt6.QtCore import QObject, QTimer, pyqtSignal


class GestionElevation(QObject):
    etage_atteint = pyqtSignal(int)
    trajet_echoue = pyqtSignal(str)

    def __init__(self, transport, parent=None, delai_ms=360_000):
        super().__init__(parent)
        self.transport = transport
        self._sequence = None
        self._cible = None
        self._minuterie = QTimer(self)
        self._minuterie.setSingleShot(True)
        self._minuterie.setInterval(delai_ms)
        self._minuterie.timeout.connect(self._delai_depasse)
        transport.elevation_etat_recu.connect(self._traiter_etat)

    def aller_a_etage(self, etage):
        """Envoie une demande. Le résultat du trajet arrive par signal."""
        if type(etage) is not int or etage not in (0, 1, 2):
            raise ValueError("Étage attendu : 0, 1 ou 2.")
        if self._sequence is not None:
            raise RuntimeError("Un trajet est déjà en attente.")
        reserver(self.transport, self)
        self._sequence = sequence_suivante(self.transport)
        self._cible = etage
        self._minuterie.start()
        try:
            self.transport.demander_etage(self._sequence, etage)
        except OSError as erreur:
            self._echec(f"Envoi CAN incertain : {erreur}")

    def _traiter_etat(self, sequence, etat, etage, erreur, fiabilite):
        if sequence != self._sequence:
            return
        if etat == 1 and erreur == 0:
            return
        if etat == 2 and etage == self._cible and erreur == 0 and fiabilite in (1, 2):
            self._terminer()
            self.etage_atteint.emit(etage)
            return
        motif = {0: "Demande refusée", 2: "Arrivée non confirmée",
                 3: "Trajet interrompu", 4: "Défaut du STM"}.get(etat, "Réponse invalide")
        self._echec(f"{motif} (état {etat}, étage {etage}, erreur {erreur}, fiabilité {fiabilite}).")

    def _delai_depasse(self):
        self._echec("Délai dépassé. Position du chariot à vérifier.")

    def _echec(self, message):
        self._terminer()
        self.trajet_echoue.emit(message)

    def _terminer(self):
        liberer(self.transport, self)
        self._minuterie.stop()
        self._sequence = None
        self._cible = None
