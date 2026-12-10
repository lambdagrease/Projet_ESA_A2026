import time
from smbus import SMBus

BUS_I2C = 1
ADRESSE_RADAR = 0x2A

REG_ETAT = 0x00
REG_COMMANDE = 0x01
REG_CONFIGURATION = 0x02
REG_PRESENCE = 0x10

REG_RESULTAT_CIBLE = 0x10
SEUIL_DISTANCE_CM = 100


def initialiser_radar(bus):
    """Place le C4001 en mode distance/vitesse et démarre la mesure."""
    etat = bus.read_byte_data(ADRESSE_RADAR, REG_ETAT)

    # Bit 1 à zéro : le radar est en mode présence. On change de mode.
    if (etat & 0x02) == 0:
        bus.write_byte_data(ADRESSE_RADAR, REG_CONFIGURATION, 0x3B)
        time.sleep(1.5)

        etat = bus.read_byte_data(ADRESSE_RADAR, REG_ETAT)
        if (etat & 0x02) == 0:
            raise RuntimeError("Le radar est resté en mode présence.")

    bus.write_byte_data(ADRESSE_RADAR, REG_COMMANDE, 0x55)
    time.sleep(0.2)


def lire_distance_cm(bus):
    """Retourne la distance mesurée en cm, ou None si aucune cible."""
    donnees = bus.read_i2c_block_data(ADRESSE_RADAR, REG_RESULTAT_CIBLE, 7)
    if donnees[0] != 1:
        return None

    return int.from_bytes(donnees[1:3], byteorder="little", signed=True)


def lire_presence(bus):
    """Retourne True si une cible est mesurée à 100 cm ou moins."""
    distance_cm = lire_distance_cm(bus)
    return distance_cm is not None and 0 < distance_cm <= SEUIL_DISTANCE_CM


def tester_radar():
    bus = SMBus(BUS_I2C)
    try:
        initialiser_radar(bus)
        print("Radar démarré. Appuie sur Ctrl+C pour arrêter.")
        presence_precedente = None

        while True:
            presence = lire_presence(bus)

            if presence != presence_precedente:
                print("Présence détectée" if presence else "Aucune présence")
                presence_precedente = presence

            time.sleep(0.25)
    finally:
        bus.close()


if __name__ == "__main__":
    try:
        tester_radar()
    except KeyboardInterrupt:
        print("\nTest terminé.")
    except (OSError, RuntimeError) as erreur:
        print(f"Radar indisponible : {erreur}")