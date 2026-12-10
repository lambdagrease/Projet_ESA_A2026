"""Raccordement au transport, aux réservations et au diagnostic IR existants."""
from PyQt6.QtCore import QObject, QTimer
from modules.gestion_led_auto import GestionLEDAuto, PLACES, etats_logiques


class GestionLEDAutoQt(QObject):
    def __init__(self, transport, gestion, transactions, etat_ir, parent=None):
        super().__init__(parent)
        self.transport = transport
        self.gestion = gestion
        self.transactions = transactions
        self.etat_ir = etat_ir
        self.derniere_erreur = None
        self.controleur = GestionLEDAuto(transport.envoyer_place,
                                        transport.prochaine_sequence_led)
        transport.led_etat_recu.connect(self.controleur.recevoir_ack)
        self.lecture = QTimer(self)
        self.lecture.setInterval(250)
        self.lecture.timeout.connect(self.lire_etats)
        self.envoi = QTimer(self)
        self.envoi.setInterval(100)
        self.envoi.timeout.connect(self.controleur.actualiser)
        self.lire_etats()
        self.lecture.start()
        self.envoi.start()

    def lire_etats(self):
        try:
            etats = etats_logiques(self.gestion, self.transactions)
            libres = {place: self.etat_ir.bilan(place)["place_libre"] for place in PLACES}
        except (OSError, ValueError, KeyError) as erreur:
            message = str(erreur)
            if message != self.derniere_erreur:
                print(f"[LED] Lecture des états indisponible : {message}", flush=True)
            self.derniere_erreur = message
            etats, libres = {}, {}  # état inconnu, jamais libre par défaut
        else:
            if self.derniere_erreur is not None:
                print("[LED] Lecture des états rétablie.", flush=True)
            self.derniere_erreur = None
        self.controleur.definir_etats(etats, libres)

    def arreter(self):
        self.lecture.stop()
        self.envoi.stop()
        self.transport.led_etat_recu.disconnect(self.controleur.recevoir_ack)
