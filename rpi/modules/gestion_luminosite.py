from PyQt6.QtCore import QObject, pyqtSignal


class GestionLuminosite(QObject):
    consigne_calculee = pyqtSignal(int)

    def __init__(self):
        super().__init__()
        self._pourcentage = 0

    def traiter_luminosite(self, adc: int) -> None:
        if not 0 <= adc <= 4095:
            raise ValueError(f"Mesure ADC hors plage : {adc}")

        self._pourcentage = round(adc * 100 / 4095)
        self.consigne_calculee.emit(self._pourcentage)

    def obtenir_luminosite_ecran(self) -> int:
        return self._pourcentage