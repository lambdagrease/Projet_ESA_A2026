import serial
import time
import re


class LecteurRFID:

    def __init__(self, port="/dev/ttyAMA0"):
        self.uart = serial.Serial(
            port=port,
            baudrate=9600,
            timeout=0
        )

        self.buffer = bytearray()
        self.reception = False
        self.identifiant = None
        self.debut_reception = 0

    def est_disponible(self) -> bool:
        return self.uart.is_open

    def est_carte_presente(self) -> bool:
        self.actualiser()
        return self.identifiant is not None

    def lire_identifiant(self) -> int | None:
        self.actualiser()

        identifiant = self.identifiant
        self.identifiant = None

        return identifiant

    def actualiser(self):

        if not self.est_disponible():
            return

        # Vérification du délai de réception
        if self.reception:
            if time.monotonic() - self.debut_reception > 0.1:
                self.buffer.clear()
                self.reception = False
                print("RFID : trame incomplète")

        donnees = self.uart.read(self.uart.in_waiting)

        for octet in donnees:

            # Début de trame (STX)
            if octet == 0x02:
                self.buffer.clear()
                self.reception = True
                self.debut_reception = time.monotonic()

            # Fin de trame (ETX)
            elif octet == 0x03 and self.reception:
                self.valider_trame()
                self.buffer.clear()
                self.reception = False

            # Réception des données
            elif self.reception:
                self.buffer.append(octet)

                if len(self.buffer) > 14:
                    self.buffer.clear()
                    self.reception = False
                    print("RFID : trame trop longue")

    def valider_trame(self):

        # Validation du format ASCII
        if re.fullmatch(
            rb"[0-9A-Fa-f]{12}\r\n", self.buffer
        ) is None:
            print("RFID : format invalide")
            return

        donnees = bytes.fromhex(
            self.buffer[:10].decode("ascii")
        )

        checksum_recu = int(
            self.buffer[10:12].decode("ascii"), 16
        )

        # Calcul du checksum XOR
        checksum_calcule = 0

        for octet in donnees:
            checksum_calcule ^= octet

        if checksum_calcule != checksum_recu:
            print("RFID : checksum invalide")
            return

        # Conversion de l'identifiant en entier
        self.identifiant = int.from_bytes(
            donnees, byteorder="big"
        )

    def fermer(self):
        self.uart.close()