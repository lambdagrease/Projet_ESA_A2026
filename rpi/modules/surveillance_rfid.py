
"""Lecture RFID T02 non bloquante pour l'interface Qt."""

from PyQt6.QtCore import QObject, QTimer, pyqtSignal


class SurveillanceRFID(QObject):

    carte_detectee = pyqtSignal(object)
    erreur = pyqtSignal(str)

    def __init__(self, port="/dev/ttyAMA0", parent=None):

        super().__init__(parent)

        self.port = port
        self.lecteur = None

        self.minuterie = QTimer(self)
        self.minuterie.setInterval(20)
        self.minuterie.timeout.connect(self.verifier_carte)

    def demarrer(self):

        if self.lecteur is not None:
            return True

        try:

            from .lecteur_rfid import LecteurRFID

            self.lecteur = LecteurRFID(self.port)

        except (ImportError, OSError, ValueError) as exc:

            self.erreur.emit(f"RFID indisponible : {exc}")
            return False

        self.minuterie.start()

        return True

    def verifier_carte(self):

        if self.lecteur is None:
            return

        try:

            identifiant = self.lecteur.lire_identifiant()

        except (OSError, ValueError) as exc:

            self.arreter()
            self.erreur.emit(f"Lecture RFID interrompue : {exc}")
            return

        if identifiant is not None:

            self.carte_detectee.emit(identifiant)

    def arreter(self):

        self.minuterie.stop()

        if self.lecteur is not None:

            lecteur = self.lecteur
            self.lecteur = None

            try:

                lecteur.fermer()

            except OSError as exc:

                self.erreur.emit(f"Fermeture RFID : {exc}")
