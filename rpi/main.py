
import os
import sys
from pathlib import Path

# Paquet commun T13, partagé avec pc_supervision.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtWidgets import QApplication

from communications.recepteur_can import RecepteurCAN
from communications.can_simule import CANSimule

from interface.interface_principale import InterfacePrincipale
from interface.navigation_transactions import NavigationTransactions
from interface.navigation_reservation import NavigationReservation
from interface.controleur_rfid import ControleurRFID
from interface.vue_rfid import VueRFID

from modules.gestion_luminosite import GestionLuminosite
from modules.gestion_transactions import GestionTransactions
from modules.gestion_billets import GestionBillets
from modules.gestion_comptes import GestionComptes, ComptesT04
from modules.gestion_depot import GestionDepot
from modules.surveillance_rfid import SurveillanceRFID
from modules.simulation_rfid import BancRFID
from PyQt6.QtCore import QTimer
from retrait_physique import RetraitCAN
from depot_physique import destination


def initialiser_can(app, fenetre, simulation):

    if simulation:

        scenario = (
            "erreur" if "--impression-erreur" in sys.argv else
            "silence" if "--impression-silence" in sys.argv else
            "succes"
        )

        return CANSimule(scenario, fenetre)

    gestion_luminosite = GestionLuminosite()

    interface_can = os.getenv(
        "INTERFACE_CAN", "can0"
    )

    transport = None

    try:

        transport = RecepteurCAN(
            interface_can,
            fenetre
        )

    except OSError as erreur:

        print(
            f"CAN indisponible sur {interface_can} : {erreur}"
        )

    else:

        transport.luminosite_recue.connect(
            gestion_luminosite.traiter_luminosite
        )

        gestion_luminosite.consigne_calculee.connect(
            fenetre.afficher_luminosite
        )

        gestion_luminosite.consigne_calculee.connect(
            transport.envoyer_eclairage_borne
        )

        transport.gestion_luminosite = gestion_luminosite

    try:

        from modules.surveillance_radar import SurveillanceRadar

    except ImportError as erreur:

        print(f"Radar indisponible : {erreur}")

    else:

        radar = SurveillanceRadar(fenetre)

        radar.presence_detectee.connect(
            fenetre.signaler_activite
        )

        app.aboutToQuit.connect(
            radar.arreter
        )

        radar.demarrer()

    return transport

def traiter_paiement_retrait(numero, transactions, retrait, initialisation_prete=lambda: True):

    try:
        if not initialisation_prete():
            print("[T12] Initialisation mécanique requise.", flush=True)
            return
        ligne = transactions.obtenir_transaction(numero)

        if ligne is None or ligne["etat"] != "PAYEE":
            print("[T12] Transaction non admissible.")
            return

        if retrait is None:
            print("[T12] Transport physique indisponible.")
            return

        if retrait.ctrl.etat not in ("repos", "termine"):
            print("[T12] Retrait indisponible.")
            return

        retrait.synchronisation_ir = False
        retrait.demander_synchronisation()

        print("[T12] Synchronisation IR demandee.")

        QTimer.singleShot(
            500,
            lambda: lancer_retrait(numero, transactions, retrait, initialisation_prete)
        )

    except (OSError, ValueError, KeyError, RuntimeError) as erreur:
        print(f"[T12] Erreur : {erreur}")


def lancer_retrait(numero, transactions, retrait, initialisation_prete=lambda: True):

    try:
        if not initialisation_prete():
            print("[T12] Initialisation mécanique requise.", flush=True)
            return
        ligne = transactions.obtenir_transaction(numero)

        if ligne is None or ligne["etat"] != "PAYEE":
            return

        if not retrait.synchronisation_ir:
            print("[T12] Aucune synchronisation IR valide.")
            return

        etage, position, indice = destination(ligne["place"])

        accepte = retrait.demarrer(
            numero=numero,
            etage=etage,
            position=position,
            indice_ir=indice,
            sortie_libre=retrait.sortie_presente is False,
            place_occupee=retrait.places_ir[indice] is True,
            mecanique_disponible=retrait.etat_stm == 1
        )

        if accepte:
            print("[T12] Retrait lance.")
        else:
            print("[T12] Conditions de retrait non satisfaites.")

    except (OSError, ValueError, KeyError, RuntimeError) as erreur:
        print(f"[T12] Erreur : {erreur}")

def main():

    app = QApplication(sys.argv)

    fenetre = InterfacePrincipale()

    simulation = "--simuler-depot" in sys.argv

    banc = BancRFID() if simulation else None

    try:

        # ===================================
        # MODELES
        # ===================================

        comptes = (
            banc.comptes if banc
            else GestionComptes()
        )

        fichier = (
            banc.fichier_transactions if banc
            else os.getenv("FICHIER_TRANSACTIONS")
        )

        transactions = GestionTransactions(
            25,
            fichier=fichier,
            comptes=ComptesT04(comptes)
        )

        transport = initialiser_can(
            app,
            fenetre,
            simulation
        )

        billets = GestionBillets(
            transport,
            fenetre
        )

        initialisation = None
        if transport is not None:

            transport.impression_etat_recu.connect(
                billets.traiter_etat_impression
            )

            app.aboutToQuit.connect(
                lambda: (initialisation.fermer() if initialisation is not None else None,
                         transport.fermer())
            )

        # ===================================
        # CONTROLEURS DE NAVIGATION
        # ===================================

        navigation = NavigationTransactions(
            fenetre,
            transactions
        )
        retrait = None
        if not simulation and transport is not None:

            retrait = RetraitCAN(
                transport.bus,
                transactions
            )

            transport.trame_recue.connect(
                retrait.recevoir
            )

            minuterie_retrait = QTimer(fenetre)
            minuterie_retrait.setInterval(50)

            minuterie_retrait.timeout.connect(
                retrait.mettre_a_jour
            )

            minuterie_retrait.start()

# T12 - Retrait du vehicule.
        navigation.paiement_confirme.connect(
            lambda numero: traiter_paiement_retrait(
                numero,
                transactions,
                retrait,
                lambda: initialisation is None or initialisation.pret
            )
        )

        depot = NavigationReservation(
            fenetre,
            transactions,
            billets,
            comptes=comptes,
            rangement_simule=(
                banc.confirmer_rangement if banc
                else None
            )
        )
        # En physique, aucun état IR disponible = refus de réservation.
        if not simulation:
            depot.lecture_place_ir = lambda place: None
        # T11 : observation physique, sans lancement du cycle.
        if not simulation and transport is not None:
            from modules.diagnostic_t11_qt import DiagnosticT11Qt
            diagnostic_t11 = DiagnosticT11Qt(transport, depot.page)
            depot.lecture_place_ir = lambda place: (
                diagnostic_t11.diagnostic.etat.bilan(place)["place_libre"]
            )
            from modules.bilan_confirmation_t11 import bilan_confirmation
            depot.bilan_depot_physique = lambda numero, zone: bilan_confirmation(
                transactions, numero, diagnostic_t11.diagnostic.etat, zone
            )
            app.aboutToQuit.connect(diagnostic_t11.arreter)
            # T07 : affichage des places, sans agir sur les réservations/moteurs.
            # E1.1..7 = STM bas, E2.1..7 = STM haut.
            if "--sans-led-auto" not in sys.argv:
                from modules.gestion_led_auto_qt import GestionLEDAutoQt
                leds_auto = GestionLEDAutoQt(
                    transport, depot.gestion, transactions,
                    diagnostic_t11.diagnostic.etat, fenetre
                )
                app.aboutToQuit.connect(leds_auto.arreter)

            # Activation explicite : le lancement normal reste en diagnostic seul.
            if "--depot-physique" in sys.argv:
                from modules.gestion_depot_physique import GestionDepotPhysique
                gestion_physique = GestionDepotPhysique(
                    transactions, diagnostic_t11.diagnostic.etat,
                    os.getenv("INTERFACE_CAN", "can0"), fenetre
                )
                from modules.initialisation_mecanique_qt import InitialisationMecaniqueQt
                initialisation = InitialisationMecaniqueQt(
                    transport, transactions.fichier.parent, fenetre
                )
                gestion_physique.initialisation_prete = lambda: initialisation.pret
                depot.raccorder_rangement_physique(gestion_physique)
                app.aboutToQuit.connect(gestion_physique.fermer)

        gestion_depot = None

        if simulation:
            gestion_depot = GestionDepot(
                transactions,
                fenetre
            )

            depot.rangement_demande.connect(
                gestion_depot.demarrer
            )

            gestion_depot.progression.connect(
                depot.afficher_rangement
            )

            gestion_depot.termine.connect(
                depot.rangement_termine
            )

            app.aboutToQuit.connect(
                gestion_depot.timer.stop
            )

        # T13 est optionnel : sans --mqtt, lancement historique inchangé.
        if "--mqtt" in sys.argv:
            from modules.supervision_mqtt import demarrer_supervision
            supervision = demarrer_supervision(
                depot, transactions, comptes, fenetre,
                broker=os.getenv("MQTT_BROKER", "10.50.86.13"),
                port=int(os.getenv("MQTT_PORT", "1883")),
                equipe=int(os.getenv("MQTT_EQUIPE", "3")),
                simulation=simulation,
            )
            app.aboutToQuit.connect(supervision.fermer)

        # ===================================
        # VUE RFID
        # ===================================

        vue_rfid = VueRFID(
            fenetre,
            fenetre
        )

        # ===================================
        # SOURCE RFID
        # ===================================

        source_rfid = (
            None if simulation else
            SurveillanceRFID(
                os.getenv(
                    "PORT_RFID",
                    "/dev/ttyAMA0"
                ),
                fenetre
            )
        )

        # ===================================
        # CONTROLEUR RFID
        # ===================================

        controleur_rfid = ControleurRFID(
            vue_rfid,
            depot,
            navigation,
            source_rfid,
            fenetre
        )

        app.aboutToQuit.connect(
            controleur_rfid.arreter
        )

        # ===================================
        # DEMARRAGE
        # ===================================

        if banc:

            vue_rfid.afficher_simulation(
                banc.CARTES
            )

            fenetre.show()

        else:

            fenetre.showFullScreen()
            if initialisation is not None:
                initialisation.terminee.connect(controleur_rfid.demarrer)
                QTimer.singleShot(0, initialisation.ouvrir)
            else:
                controleur_rfid.demarrer()

        return app.exec()

    finally:

        if banc is not None:

            banc.fermer()


if __name__ == "__main__":

    sys.exit(main())
