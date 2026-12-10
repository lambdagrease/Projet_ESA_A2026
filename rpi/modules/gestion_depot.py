from PyQt6.QtCore import QObject, QTimer, pyqtSignal


class GestionDepot(QObject):

    progression = pyqtSignal(str)
    termine = pyqtSignal(bool, str)

    def __init__(self, transactions, parent=None):
        super().__init__(parent)

        self.transactions = transactions
        self.actif = False
        self.numero = None

        self.etapes = [
            "Vérification des conditions...",
            "Prise du véhicule...",
            "Déplacement vers l'étage...",
            "Rotation vers la place...",
            "Rangement du véhicule...",
            "Confirmation IR...",
            "Retour à l'origine..."
        ]

        self.indice = 0

        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.avancer)

    def demarrer(self, numero):

        if self.actif:
            return False

        self.numero = numero
        self.actif = True
        self.indice = 0

        self.avancer()
        self.timer.start()

        return True

    def avancer(self):
        
        if self.indice < len(self.etapes):

            self.progression.emit(
                self.etapes[self.indice]
            )

            self.indice += 1

        else:

            self.timer.stop()
            self.actif = False

            self.termine.emit(
                True,
                "Simulation du rangement terminée."
            )
    
    def arreter(self, motif):
        if not self.actif:
            return

        self.timer.stop()
        self.actif = False

        self.termine.emit(False, motif)