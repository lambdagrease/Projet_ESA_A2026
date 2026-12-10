
"""Parcours de dépôt T03 avec identification T02 et billet T04."""

from uuid import uuid4
from datetime import datetime

from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtWidgets import QMessageBox, QPushButton

from interface.page_confirmation_depot import PageConfirmationDepot
from interface.page_reservation import PageReservation

from modules.autorisation_barriere import AutorisationBarriere
from modules.commande_barriere import CommandeBarriere
from modules.gestion_reservation import GestionReservation


class NavigationReservation(QObject):

    rangement_demande = pyqtSignal(int)
    def __init__(self, fenetre, transactions, billets=None,
                 *, comptes=None, rangement_simule=None):

        super().__init__(fenetre)

        self.fenetre = fenetre
        self.transactions = transactions
        self.billets = billets
        self.comptes = comptes
        self.rangement_simule = rangement_simule
        # None : simulation / usage historique ; fonction : lecture IR physique.
        self.lecture_place_ir = None
        self.bilan_depot_physique = None
        self.rangement_physique = None
        self.bouton_arret_physique = None
        self.depot_physique_interrompu = False

        self.sequence_billet = None
        self.session = None
        self.rfid = None
        self.numero = None

        self.barriere = CommandeBarriere()

        self.autorisation = AutorisationBarriere(
            self.barriere
        )

        places = {
            f"E{etage}.{n}": "libre"
            for etage in (1, 2)
            for n in range(1, 8)
        }

        places.update(
            transactions.places_actives()
        )

        self.gestion = GestionReservation(
            places,
            self.creer_billet,
            self.conditions_banc
        )

        self.page = PageReservation()

        self.confirmation = PageConfirmationDepot()

        if self.billets is not None:

            self.billets.etat_modifie.connect(
                self.actualiser_impression
            )

        fenetre.enregistrer_page(
            "reservation", self.page
        )

        fenetre.enregistrer_page(
            "confirmation_depot", self.confirmation
        )

        self.page.retour_demande.connect(
            self.quitter
        )

        self.page.selection_demandee.connect(
            self.reserver
        )

        self.page.confirmation_demandee.connect(
            self.recapitulatif
        )

        self.page.annulation_demandee.connect(
            self.quitter
        )

        self.confirmation.annulation_demandee.connect(
            self.quitter
        )

        self.confirmation.confirmation_demandee.connect(
            self.confirmer
        )

        self.confirmation.billet_confirme.connect(
            self.remettre_billet
        )

        self.timer = QTimer(self)

        self.timer.setInterval(250)

        self.timer.timeout.connect(
            self.verifier_expiration
        )

        self.actualiser()

    def raccorder_rangement_physique(self, gestion):
        self.rangement_physique = gestion
        self.confirmation.securite.setText("Zone de déplacement dégagée (contrôle opérateur)")
        self.bouton_arret_physique = QPushButton("Demander l'arrêt T11", self.confirmation)
        self.bouton_arret_physique.setEnabled(False)
        self.confirmation.layout().addWidget(self.bouton_arret_physique)
        self.bouton_arret_physique.clicked.connect(lambda: gestion.arreter())
        gestion.actif_modifie.connect(self.bouton_arret_physique.setEnabled)
        gestion.progression.connect(self.confirmation.afficher_message)
        gestion.termine.connect(self.rangement_termine)

    def afficher_rangement(self, message):
        self.confirmation.afficher_message(message)
        self.confirmation.autoriser_confirmation_billet(False)

    def rangement_termine(self, succes, message):

        self.confirmation.afficher_message(message)

        if not succes:
            if self.rangement_physique is not None:
                self.depot_physique_interrompu = True
                self.confirmation.autoriser_confirmation_billet(False)
            return

        if self.rangement_simule is None:
            if self.rangement_physique is None or self.numero is None:
                return
            try:
                ligne = self.transactions.obtenir_transaction(self.numero)
                if ligne is None or ligne.get("etat") != "EN_STATIONNEMENT":
                    raise ValueError("Transaction non confirmée par T11")
            except (OSError, ValueError) as erreur:
                self.confirmation.afficher_message(f"T11 : {erreur}")
                return
            self.gestion.terminer_session(self.session)
            self.reinitialiser()
            self.fenetre.afficher_accueil()
            return

        try:
            confirme = self.rangement_simule(
                self.transactions,
                self.numero
            )

        except (OSError, ValueError) as erreur:

            self.confirmation.afficher_message(
                f"Rangement simulé impossible : {erreur}"
            )

            return

        if not confirme:
            self.confirmation.afficher_message(
                "Rangement simulé non confirmé."
            )
            return

        self.gestion.terminer_session(self.session)

        self.reinitialiser()

        self.fenetre.afficher_accueil()

    def motif_place_ir(self, place):
        """Refus commercial uniquement : ne donne aucune autorisation moteur."""
        if self.lecture_place_ir is None:
            return None
        try:
            libre = self.lecture_place_ir(place)
        except (OSError, ValueError):
            libre = None
        if libre is True:
            return None
        if libre is False:
            return f"{place} : place occupée selon les IR."
        return f"{place} : état IR inconnu ou expiré."

    def conditions_banc(self, place, session):

        return (
            session == self.session
            and self.rfid is not None
            and self.motif_place_ir(place) is None
        )

    def creer_billet(self, place, session):

        if not self.conditions_banc(place, session):

            return None

        return self.transactions.creer_transaction(
            place,
            self.rfid
        )

    def actualiser(self):

        self.page.afficher_places(
            self.gestion.obtenir_places()
        )

        active = (
            self.session is not None
            and self.numero is None
        )

        self.page.autoriser_annulation(active)

        self.page.autoriser_confirmation(active)

        self.confirmation.autoriser_actions(active)

        self.confirmation.autoriser_confirmation_depot(
            active and self.rfid is not None
        )

        self.confirmation.autoriser_confirmation_billet(
            self.numero is not None and not self.depot_physique_interrompu
            and (self.rangement_physique is None or not self.rangement_physique.actif)
        )

    def reserver(self, place):

        if self.session is not None:

            self.page.afficher_message(
                "Annule la réservation avant de choisir "
                "une autre place."
            )

            return

        motif = self.motif_place_ir(place)
        if motif is not None:
            self.page.afficher_message(motif)
            return

        session = str(uuid4())

        if self.gestion.reserver_place(place, session):

            self.session = session

            self.rfid = None

            self.page.afficher_message(
                f"{place} réservée pour 60 secondes."
            )

            self.fenetre.definir_transaction_active(True)

            self.timer.start()

        self.actualiser()

    def verifier_expiration(self):

        if self.session is None:

            return

        self.gestion.expiration_reservation(
            self.session
        )

        if self.session not in self.gestion.reservations:

            self.reinitialiser()

            self.page.afficher_message(
                "Réservation expirée. Choisis une place."
            )

            self.fenetre.afficher_page(
                "reservation"
            )

    def recapitulatif(self):

        self.verifier_expiration()

        if self.session is not None:

            place = self.gestion.reservations[
                self.session
            ]["place"]

            self.confirmation.afficher_place(place)

            self.confirmation.afficher_message(
                "Présentez votre carte RFID."
            )

            self.actualiser()

            self.fenetre.afficher_page(
                "confirmation_depot"
            )

    def presenter_carte(self, rfid):

        """Accepte une carte connue avant le dépôt."""

        self.verifier_expiration()

        if (
            not self.confirmation.isVisible()
            or self.session is None
            or self.numero is not None
            or self.rfid is not None
        ):

            return False

        try:

            if self.comptes is None:

                raise RuntimeError(
                    "Service T02 indisponible"
                )

            solde = self.comptes.obtenir_solde(rfid)

        except (OSError, ValueError, RuntimeError) as erreur:

            self.confirmation.afficher_message(
                f"Lecture du compte impossible : {erreur}"
            )

            return False

        if solde is None:

            self.confirmation.afficher_message(
                "Carte inconnue. Présentez une autre carte."
            )

            return False

        self.rfid = rfid

        self.confirmation.afficher_message(
            "Carte reconnue. Confirmez le dépôt."
        )

        self.actualiser()

        return True

    def confirmer(self):

        if self.numero is not None:

            return

        self.verifier_expiration()

        if self.session is None:

            return

        if self.rfid is None:

            self.confirmation.afficher_message(
                "Présentez votre carte RFID."
            )

            return

        reservation = self.gestion.reservations.get(self.session)
        if reservation is None:
            return
        motif = self.motif_place_ir(reservation["place"])
        if motif is not None:
            self.confirmation.afficher_message(motif)
            return

        try:

            numero = self.gestion.confirmer_depot(
                self.session
            )

        except (OSError, ValueError) as erreur:

            self.confirmation.afficher_message(
                f"Création du billet impossible : {erreur}"
            )

            return

        if numero is None:

            self.verifier_expiration()

            self.confirmation.afficher_message(
                "Dépôt refusé."
            )

            return

        self.numero = numero

        self.timer.stop()

        self.confirmation.afficher_message(
            f"Note ton numéro de billet : {numero:06d}"
        )

        self.actualiser()

        if self.billets is not None:

            try:

                ligne = self.transactions.obtenir_transaction(
                    numero
                )

                if ligne is None:

                    raise ValueError(
                        "Transaction introuvable après création."
                    )

                self.sequence_billet = (
                    self.billets.demander_impression(
                        numero,
                        ligne["place"],
                        datetime.fromtimestamp(
                            ligne["creation"]
                        )
                    )
                )

                self.actualiser_impression(
                    self.sequence_billet, ""
                )

            except (OSError, ValueError, RuntimeError) as erreur:

                self.confirmation.afficher_impression(
                    f"Impression indisponible : {erreur}. "
                    "Note ton numéro."
                )

    def actualiser_impression(self, sequence, etat):

        if (
            sequence == self.sequence_billet
            and self.billets is not None
        ):

            self.confirmation.afficher_impression(
                self.billets.message(sequence)
            )

    def remettre_billet(self):

        if self.numero is None:
            return

        if self.rangement_physique is not None:
            if self.rangement_physique.actif or self.depot_physique_interrompu:
                return
            if not self.confirmation.zone_libre():
                self.confirmation.afficher_message("T11 : confirmer la zone dégagée.")
                return
            confirmation = QMessageBox.question(
                self.confirmation, "Dépôt réel T11",
                "Le véhicule est-il entré et placé sur la rampe, la zone est-elle "
                "dégagée et le banc prêt pour le rangement physique ?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if confirmation != QMessageBox.StandardButton.Yes:
                return
            if self.rangement_physique.demarrer(
                    self.numero, zone_confirmee=self.confirmation.zone_libre(),
                    entree_confirmee=True):
                self.confirmation.autoriser_confirmation_billet(False)
            return

        if self.rangement_simule is None:
            # Lecture seule : aucune emission ni modification du billet.
            message = "Rangement physique non disponible (diagnostic absent)."
            if self.bilan_depot_physique is not None:
                message = self.bilan_depot_physique(
                    self.numero, self.confirmation.zone_libre()
                )
            self.confirmation.afficher_message(message)
            return

        if not self.autorisation.demander_ouverture(
            self.numero,
            True,
            self.confirmation.zone_libre()
        ):

            self.confirmation.afficher_message(
                f"Billet {self.numero:06d}. "
                "Zone à valider avant l’ouverture simulée."
            )

            return

        print(
            f"Dépôt simulé | billet {self.numero:06d} "
            f"| RFID {self.rfid}",
            flush=True
        )

        self.barriere.fermer()

        self.confirmation.autoriser_confirmation_billet(False)

        self.rangement_demande.emit(self.numero)

    def reinitialiser(self):

        self.timer.stop()

        self.session = None
        self.rfid = None
        self.numero = None
        self.sequence_billet = None
        self.depot_physique_interrompu = False

        self.confirmation.reinitialiser_zone()

        self.page.afficher_message(
            "Choisis une place libre."
        )

        self.actualiser()

        self.fenetre.definir_transaction_active(False)

    def quitter(self):

        if self.numero is None:

            if self.session is not None:

                self.gestion.annuler_reservation(
                    self.session
                )

            self.reinitialiser()

            self.fenetre.afficher_accueil()
