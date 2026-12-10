"""Adaptateur Qt du cycle physique existant. Un seul worker par demande."""
from threading import Event
from PyQt6.QtCore import QObject, QThread, pyqtSignal, pyqtSlot
from depot_physique import deposer_vehicule
from modules.preparation_depot_physique import preparer_depot


class TravailDepot(QThread):
    progression = pyqtSignal(str)

    def __init__(self, transactions, numero, preparation, interface, parent=None):
        super().__init__(parent)
        self.transactions = transactions
        self.numero = numero
        self.preparation = preparation
        self.interface = interface
        self.annulation = Event()
        self.resultat = (False, "Cycle T11 non terminé.")

    def run(self):
        try:
            deposer_vehicule(self.transactions, self.numero, preparation=self.preparation,
                             interface=self.interface, annulation=self.annulation.is_set,
                             progression=self.progression.emit)
        except Exception as erreur:
            self.resultat = (False, f"T11 interrompu : {erreur}. Vérification requise.")
        else:
            self.resultat = (True, "Rangement physique confirmé, retour à l'origine terminé.")


class GestionDepotPhysique(QObject):
    progression = pyqtSignal(str)
    termine = pyqtSignal(bool, str)
    actif_modifie = pyqtSignal(bool)

    def __init__(self, transactions, etat, interface, parent=None):
        super().__init__(parent)
        self.transactions = transactions
        self.etat = etat
        self.interface = interface
        self.travail = None
        self.initialisation_prete = None

    @property
    def actif(self):
        return self.travail is not None

    def demarrer(self, numero, *, zone_confirmee, entree_confirmee):
        if self.actif:
            return False
        if self.initialisation_prete is not None and not self.initialisation_prete():
            self.progression.emit("T11 refusé : initialisation mécanique requise.")
            return False
        try:
            preparation = preparer_depot(self.transactions, numero, self.etat,
                                         zone_confirmee=zone_confirmee,
                                         entree_confirmee=entree_confirmee)
        except (OSError, ValueError, RuntimeError, KeyError) as erreur:
            self.progression.emit(f"T11 refusé : {erreur}")
            return False
        travail = TravailDepot(self.transactions, numero, preparation, self.interface, self)
        self.travail = travail
        travail.progression.connect(self._progression)
        travail.finished.connect(self._fini)
        self.actif_modifie.emit(True)
        self.progression.emit("T11 : vérification du verrou et des capteurs réels…")
        travail.start()
        return True

    @pyqtSlot(str)
    def _progression(self, message):
        self.progression.emit(message)

    @pyqtSlot()
    def _fini(self):
        travail = self.travail
        if travail is None:
            return
        self.travail = None
        self.actif_modifie.emit(False)
        self.termine.emit(*travail.resultat)
        travail.deleteLater()

    def arreter(self):
        if self.travail is not None:
            self.travail.annulation.set()
            self.progression.emit("T11 : arrêt demandé ; attendre l'arrêt confirmé sur le banc.")

    def fermer(self):
        if self.travail is not None:
            self.travail.annulation.set()
            # Ne pas détruire un worker qui possède encore le verrou mécanique.
            self.travail.wait()
