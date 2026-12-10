from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from smbus import SMBus

from .radar_presence import BUS_I2C, initialiser_radar, lire_presence


class SurveillanceRadar(QObject):
    presence_detectee = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.bus = None
        self.minuterie = QTimer(self)
        self.minuterie.setInterval(250)
        self.minuterie.timeout.connect(self.verifier_presence)

    def demarrer(self):
        try:
            self.bus = SMBus(BUS_I2C)
            initialiser_radar(self.bus)
        except (OSError, RuntimeError) as erreur:
            self.arreter()
            print(f"Radar indisponible : {erreur}")
            return

        self.minuterie.start()

    def verifier_presence(self):
        try:
            presence = lire_presence(self.bus)
        except OSError as erreur:
            self.arreter()
            print(f"Lecture du radar interrompue : {erreur}")
            return

        if presence:
            self.presence_detectee.emit()

    def arreter(self):
        self.minuterie.stop()
        if self.bus is not None:
            self.bus.close()
            self.bus = None