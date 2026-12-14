
import socket
import struct
import sys

from .led_can import (
    ECLAIRAGE_CMD,
    PLACE_CMD,
    encoder_eclairage,
    encoder_place,
    decoder_reponse
)

from PyQt6.QtCore import (
    QObject,
    QSocketNotifier,
    pyqtSignal,
    QTimer
)

from .billetterie_can import IMPRESSION_ETAT, decoder_etat
from .luminosite_can import ID_LUMINOSITE_ETAT, decoder_luminosite
from .bras_can import BRAS_CMD, BRAS_ETAT, encoder_commande, decoder_etat_bras

from .rotation_can import (
    ROTATION_CMD,
    ROTATION_ETAT,
    encoder_commande as encoder_commande_rotation,
    decoder_etat_rotation
)


TRAME_CAN = struct.Struct("=IB3x8s")


class RecepteurCAN(QObject):

    led_etat_recu = pyqtSignal(int, int, int)
    bras_etat_recu = pyqtSignal(int, int, int, int)
    luminosite_recue = pyqtSignal(int)
    impression_etat_recu = pyqtSignal(int, int, int)
    elevation_etat_recu = pyqtSignal(int, int, int, int, int)
    rotation_etat_recu = pyqtSignal(int, int, int, int)
    trame_recue = pyqtSignal(int, bytes)

    def __init__(self, interface_can, parent=None):

        super().__init__(parent)

        self.sequence_eclairage = 0
        self.compteur_heartbeat = 0

        # Etat du Raspberry Pi.
        # 0 : diagnostic seulement.
        # 1 : application physique disponible.
        self.etat_rpi = (
            1 if "--depot-physique" in sys.argv
            else 0
        )

        if not hasattr(socket, "AF_CAN"):
            raise OSError(
                "SocketCAN est disponible sur Linux; "
                "utiliser --simuler-depot sur Windows."
            )

        self.bus = socket.socket(
            socket.AF_CAN,
            socket.SOCK_RAW,
            socket.CAN_RAW
        )

        try:
            self.bus.bind((interface_can,))
            self.bus.setblocking(False)

        except OSError:
            self.bus.close()
            raise

        self.notification = QSocketNotifier(
            self.bus.fileno(),
            QSocketNotifier.Type.Read,
            self
        )

        self.notification.activated.connect(
            self.lire_trame
        )

        self.demander_synchronisation()

        # Heartbeat RPi toutes les 500 ms.
        self.minuterie_heartbeat = QTimer(self)

        self.minuterie_heartbeat.setInterval(500)

        self.minuterie_heartbeat.timeout.connect(
            self.envoyer_heartbeat
        )

        # Actif sur CAN physique et virtuel.
        self.minuterie_heartbeat.start()

        self.envoyer_heartbeat()

        print(
            f"[CAN] Heartbeat RPi actif sur {interface_can}, "
            f"etat={self.etat_rpi:02X}",
            flush=True
        )

    def envoyer(self, identifiant, donnees):

        if not 0 <= identifiant <= 0x7FF or len(donnees) > 8:
            raise ValueError(
                "Trame CAN classique standard invalide."
            )

        if self.bus.fileno() < 0:
            raise OSError("CAN ferme.")

        trame = TRAME_CAN.pack(
            identifiant,
            len(donnees),
            donnees
        )

        if self.bus.send(trame) != len(trame):
            raise OSError("Envoi CAN incomplet.")

    def demander_etage(self, sequence, etage):

        if not 0 <= sequence <= 0xFE:
            raise ValueError(
                "La sequence doit etre comprise entre 0 et 254."
            )

        if etage not in (0, 1, 2):
            raise ValueError(
                "L'etage doit etre 0, 1 ou 2."
            )

        self.envoyer(
            0x100,
            bytes((sequence, 0x01, etage))
        )

    def demander_synchronisation(self):

        try:
            self.envoyer(0x080, b"\x01")

        except OSError as erreur:
            print(
                f"Echec de la demande de synchronisation CAN : "
                f"{erreur}"
            )

    def lire_trame(self, *args):

        try:
            trame = self.bus.recv(TRAME_CAN.size)

        except BlockingIOError:
            return

        except OSError as erreur:
            print(f"Reception CAN interrompue : {erreur}")
            self.fermer()
            return

        if len(trame) != TRAME_CAN.size:
            return

        identifiant, longueur, donnees = TRAME_CAN.unpack(
            trame
        )

        if longueur > 8:
            return

        if identifiant > 0x7FF:
            return

        # Distribution des trames aux modules T11, T12,
        # initialisation mecanique et supervision.

        self.trame_recue.emit(
            identifiant,
            donnees[:longueur]
        )

        # Reponses LED.

        if identifiant in (0x350, 0x351, 0x352):

            try:
                self.led_etat_recu.emit(
                    *decoder_reponse(
                        identifiant,
                        donnees[:longueur]
                    )
                )

            except ValueError as erreur:
                print(f"Etat LED invalide : {erreur}")

            return

        # Reponses du bras.

        if identifiant == BRAS_ETAT:

            try:
                etat = decoder_etat_bras(
                    donnees[:longueur]
                )

            except ValueError as erreur:
                print(f"Etat bras invalide : {erreur}")
                return

            self.bras_etat_recu.emit(*etat)

            return

        # Reponses de rotation.

        if identifiant == ROTATION_ETAT:

            try:
                etat = decoder_etat_rotation(
                    donnees[:longueur]
                )

            except ValueError as erreur:
                print(f"Etat rotation invalide : {erreur}")
                return

            self.rotation_etat_recu.emit(*etat)

            return

        # Reponses d'elevation.

        if identifiant == 0x200:

            if longueur == 5:
                self.elevation_etat_recu.emit(
                    *donnees[:longueur]
                )

            return

        # Etat de l'imprimante.

        if identifiant == IMPRESSION_ETAT:

            try:
                etat = decoder_etat(
                    donnees[:longueur]
                )

            except ValueError as erreur:
                print(f"Etat impression invalide : {erreur}")
                return

            self.impression_etat_recu.emit(*etat)

            return

        # Luminosite.

        if identifiant != ID_LUMINOSITE_ETAT:
            return

        try:
            adc = decoder_luminosite(
                donnees[:longueur]
            )

        except ValueError as erreur:
            print(f"Trame de luminosite invalide : {erreur}")
            return

        self.luminosite_recue.emit(adc)

    def envoyer_commande_bras(self, sequence, action):

        self.envoyer(
            BRAS_CMD,
            encoder_commande(sequence, action)
        )

    def envoyer_commande_rotation(
        self,
        sequence,
        action,
        position=0xFF
    ):

        donnees = encoder_commande_rotation(
            sequence,
            action,
            position
        )

        self.envoyer(ROTATION_CMD, donnees)

    def prochaine_sequence_led(self):

        sequence = self.sequence_eclairage

        self.sequence_eclairage = (
            sequence + 1
        ) % 256

        return sequence

    def envoyer_place(
        self,
        sequence,
        cible,
        place,
        rouge,
        vert,
        bleu,
        clignotement=0
    ):

        self.envoyer(
            PLACE_CMD,
            encoder_place(
                sequence,
                cible,
                place,
                rouge,
                vert,
                bleu,
                clignotement
            )
        )

    def envoyer_eclairage(
        self,
        sequence,
        cible,
        rouge,
        vert,
        bleu
    ):

        self.envoyer(
            ECLAIRAGE_CMD,
            encoder_eclairage(
                sequence,
                cible,
                rouge,
                vert,
                bleu
            )
        )

    def envoyer_eclairage_borne(
        self,
        pourcentage: int
    ) -> None:

        if not 0 <= pourcentage <= 100:
            raise ValueError(
                f"Consigne hors plage : {pourcentage} %"
            )

        intensite = (
            pourcentage * 255 + 50
        ) // 100

        for cible in (1, 2):

            try:
                self.envoyer_eclairage(
                    self.prochaine_sequence_led(),
                    cible,
                    intensite,
                    intensite,
                    intensite
                )

            except OSError as erreur:
                print(
                    f"Echec eclairage CAN cible {cible} : "
                    f"{erreur}"
                )

    def envoyer_heartbeat(self):

        donnees = bytes((
            self.compteur_heartbeat,
            self.etat_rpi
        ))

        try:
            self.envoyer(0x040, donnees)

        except OSError as erreur:

            print(f"Erreur heartbeat : {erreur}")

            self.minuterie_heartbeat.stop()

            return

        self.compteur_heartbeat = (
            self.compteur_heartbeat + 1
        ) % 256

    def fermer(self):

        self.minuterie_heartbeat.stop()

        self.notification.setEnabled(False)

        self.bus.close()
