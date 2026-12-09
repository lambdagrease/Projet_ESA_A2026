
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
from modules.surveillance_rfid import SurveillanceRFID
from modules.simulation_rfid import BancRFID
from modules.gestion_elevation import GestionElevation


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
        elevation = GestionElevation(transport, parent=fenetre)
        elevation.etage_atteint.connect(
            lambda etage: print(f"Ascenseur arrivé à l’étage {etage}.")
        )
        elevation.trajet_echoue.connect(
            lambda message: print(f"Échec du trajet : {message}")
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

        if transport is not None:

            transport.impression_etat_recu.connect(
                billets.traiter_etat_impression
            )

            app.aboutToQuit.connect(
                transport.fermer
            )

        # ===================================
        # CONTROLEURS DE NAVIGATION
        # ===================================

        navigation = NavigationTransactions(
            fenetre,
            transactions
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

            controleur_rfid.demarrer()

            fenetre.showFullScreen()

        return app.exec()

    finally:

        if banc is not None:

            banc.fermer()


if __name__ == "__main__":

    sys.exit(main())
