"""Suivi non bloquant T05; aucune creation de transaction ni de paiement."""
from time import monotonic
from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from communications.billetterie_can import encoder_demande


class GestionBillets(QObject):
    etat_modifie = pyqtSignal(int, str)

    def __init__(self, transport=None, parent=None, delai_ms=5000):
        super().__init__(parent)
        self.transport = transport
        self.delai_ms = delai_ms
        self.demandes = {}
        self.par_transaction = {}
        self.prochaine_sequence = 0
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.verifier_expirations)
        self.timer.start()

    def demander_impression(self, transaction_id, place, horodatage):
        if transaction_id in self.par_transaction:
            # Ni un double clic ni une reconnexion ne relancent l'impression.
            return self.par_transaction[transaction_id]
        if self.prochaine_sequence > 255:
            raise RuntimeError("256 sequences utilisees : arreter les demandes et "
                               "resynchroniser avec la Borne avant de reprendre.")
        sequence = self.prochaine_sequence
        trames = encoder_demande(sequence, transaction_id, place, horodatage)
        self.prochaine_sequence += 1
        self.par_transaction[transaction_id] = sequence
        self.demandes[sequence] = {"etat": "EN_ATTENTE", "erreur": 0,
            "echeance": monotonic() + self.delai_ms / 1000}
        self.etat_modifie.emit(sequence, "EN_ATTENTE")
        try:
            if self.transport is None:
                raise OSError("CAN indisponible")
            for identifiant, donnees in trames:
                self.transport.envoyer(identifiant, donnees)
        except OSError:
            self._changer(sequence, "ENVOI_INCERTAIN")
        return sequence

    def _changer(self, sequence, etat, erreur=0):
        self.demandes[sequence].update(etat=etat, erreur=erreur)
        self.etat_modifie.emit(sequence, etat)

    def traiter_etat_impression(self, sequence, resultat, erreur):
        demande = self.demandes.get(sequence)
        if demande is None or demande["etat"] not in ("EN_ATTENTE", "VALIDEE"):
            return
        if resultat not in (0, 1, 2, 3) or not 0 <= erreur <= 255:
            return
        if resultat in (1, 2) and erreur:
            return
        etat = {0: "REFUSEE", 1: "VALIDEE", 2: "ENVOYEE_UART", 3: "ERREUR"}[resultat]
        self._changer(sequence, etat, erreur)

    def verifier_expirations(self):
        for sequence, demande in list(self.demandes.items()):
            if (demande["etat"] in ("EN_ATTENTE", "VALIDEE")
                    and monotonic() >= demande["echeance"]):
                self._changer(sequence, "SANS_REPONSE")

    def obtenir_etat(self, sequence):
        return self.demandes[sequence]["etat"]

    def message(self, sequence):
        etat = self.obtenir_etat(sequence)
        textes = {
            "EN_ATTENTE": "Demande d'impression envoyee; attente de la Borne.",
            "VALIDEE": "Donnees validees par la Borne; impression en attente.",
            "ENVOYEE_UART": "Donnees envoyees sur UART. Verifiez la sortie du billet.",
            "REFUSEE": "Impression refusee par la Borne.",
            "ERREUR": "Erreur signalee par la Borne.",
            "SANS_REPONSE": "Aucune confirmation dans le delai. Notez votre numero.",
            "ENVOI_INCERTAIN": "CAN indisponible ou envoi incomplet. Notez votre numero."
        }
        message = textes[etat]
        if self.demandes[sequence]["erreur"]:
            message += f" Code erreur : {self.demandes[sequence]['erreur']}."
        if getattr(self.transport, "simulation", False):
            message = "SIMULATION - " + message
        return message
