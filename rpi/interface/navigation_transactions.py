"""Navigation T04 de la borne. La réservation reste sous la responsabilité de T03."""
from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget)

from interface.page_saisie_billet import PageSaisieBillet
from modules.lecteur_code_barres import LecteurCodeBarres
from interface.page_paiement import PagePaiement
from interface.page_tarification import PageTarification


class NavigationTransactions(QObject):
    paiement_confirme = pyqtSignal(int)
    def __init__(self, fenetre, gestion):
        super().__init__(fenetre)
        self.fenetre = fenetre
        self.gestion = gestion
        self.numero = None
        self.garde_eveil = False

        billet = PageSaisieBillet()
        self.saisie = billet.champ
        self.message = billet.message
        self.bouton(billet.layout(), "Retour à l’accueil", self.accueil)
        billet.numero_saisi.connect(lambda numero: self.consulter())

        self.tarification = PageTarification(gestion)
        self.paiement = PagePaiement(gestion)
        self.bouton(self.tarification.layout(), "Demander le retrait", self.ouvrir_paiement)
        self.bouton(self.tarification.layout(), "Retour à l’accueil", self.accueil)
        self.bouton(self.paiement.layout(), "Retour à l’accueil", self.accueil)

        # L'accueil T01 émet déjà "paiement" quand on touche Retrait.
        fenetre.enregistrer_page("paiement", billet)
        fenetre.enregistrer_page("tarification", self.tarification)
        fenetre.enregistrer_page("paiement_rfid", self.paiement)

        self.suivi = QTimer(self)
        self.suivi.setInterval(500)
        self.suivi.timeout.connect(self.verifier_paiement)

    @staticmethod
    def bouton(layout, texte, action):
        bouton = QPushButton(texte)
        bouton.clicked.connect(action)
        layout.addWidget(bouton)

    def afficher_erreur(self, texte):
        self.message.setText(texte)
        self.fenetre.afficher_page("paiement")

    def consulter(self):
        texte = self.saisie.text()
        if LecteurCodeBarres().traiter_saisie(texte) is None:
            self.afficher_erreur("Entre les six chiffres du billet.")
            return
        numero = int(texte)
        try:
            ligne = self.gestion.obtenir_transaction(numero)
        except (OSError, ValueError) as erreur:
            self.afficher_erreur(str(erreur))
            return
        if ligne is None:
            self.afficher_erreur("Numéro de transaction inconnu.")
            return
        self.message.clear()
        self.numero = numero
        if ligne["etat"] in ("PAIEMENT_EN_ATTENTE", "SUSPENDUE", "PAYEE"):
            self.montrer_paiement(ligne["etat"])
        else:
            self.tarification.afficher_transaction(numero)
            self.fenetre.afficher_page("tarification")

    def ouvrir_paiement(self):
        try:
            self.gestion.demander_retrait(self.numero)
        except (KeyError, ValueError, OSError) as erreur:
            self.afficher_erreur(str(erreur))
            return
        self.montrer_paiement("PAIEMENT_EN_ATTENTE")

    def montrer_paiement(self, etat):
        self.paiement.afficher_transaction(self.numero)
        self.fenetre.afficher_page("paiement_rfid")
        if etat in ("PAIEMENT_EN_ATTENTE", "SUSPENDUE"):
            self.garde_eveil = True
            self.fenetre.definir_transaction_active(True)
            self.suivi.start()

    def verifier_paiement(self):
        try:
            ligne = self.gestion.obtenir_transaction(self.numero)
        except (OSError, ValueError):
            return
        if ligne and ligne["etat"] in ("PAIEMENT_EN_ATTENTE", "SUSPENDUE"):
            return
        self.liberer_veille()

    def liberer_veille(self):
        self.suivi.stop()
        if self.garde_eveil:
            self.garde_eveil = False
            self.fenetre.definir_transaction_active(False)

    def presenter_carte(self, rfid):
        """Traite le paiement RFID et informe T12."""

        if (
            self.fenetre.pile.currentWidget() is not self.paiement
            or not self.garde_eveil
        ):
            return False

        numero = self.numero

        try:
            accepte = self.gestion.confirmer_paiement(
                numero, rfid
            )

        except (RuntimeError, OSError, ValueError) as erreur:
            self.accueil_erreur(str(erreur))
            return False

        self.paiement.signaler_resultat(numero, accepte)
        self.verifier_paiement()

        if accepte:
            self.paiement_confirme.emit(numero)

        return accepte

    def accueil_erreur(self, texte):
        self.liberer_veille()
        self.afficher_erreur(texte)

    def accueil(self):
        if self.garde_eveil:
            try:
                self.gestion.annuler_demande_retrait(self.numero)
            except (OSError, ValueError) as erreur:
                self.accueil_erreur(str(erreur))
                return
        self.liberer_veille()
        self.numero = None
        self.saisie.clear()
        self.message.clear()
        self.fenetre.afficher_accueil()
