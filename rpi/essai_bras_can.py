"""Essai T11 sur can0. Seule la lecture initiale du bras est transmise."""
import socket
import struct
import sys
import time

from modules.controleur_depot import ControleurDepot, Preparation

TRAME = struct.Struct("=IB3x8s")


def verifier(bus):
    commandes = []
    factures = []

    def envoyer(cmd):
        commandes.append(cmd)
        if len(commandes) != 1 or cmd.action != "verifier_bras_retracte":
            raise RuntimeError(f"Étape suivante demandée pendant le test : {cmd.action}")
        bus.send(TRAME.pack(0x120, 3, bytes([cmd.numero, 3, 0])))

    depot = ControleurDepot(envoyer, factures.append)
    # Préconditions simulées uniquement pour atteindre la première lecture.
    depot.demarrer(42, 1, 3, 9, Preparation(True, True, True, True, True))
    if depot.etat == "defaut":
        raise RuntimeError(depot.erreur)
    numero = commandes[0].numero
    fin = time.monotonic() + 2
    while True:
        restant = fin - time.monotonic()
        if restant <= 0:
            raise TimeoutError("Aucune réponse finale correspondante en 2 s")
        bus.settimeout(restant)
        identifiant, longueur, donnees = TRAME.unpack(bus.recv(TRAME.size))
        if identifiant != 0x220 or longueur != 4 or donnees[0] != numero:
            continue
        _, resultat, position, erreur = donnees[:4]
        print(f"RX 220 [{longueur}] {donnees[:4].hex(' ').upper()}")
        if erreur or resultat not in (1, 2):
            raise RuntimeError(f"Résultat STM {resultat}, code de défaut {erreur}")
        if resultat == 1:
            depot.reponse(numero, "accepte", position)
            continue
        depot.reponse(numero, "termine", position)
        if position != 0 or depot.etat != "defaut" or len(commandes) != 1 or factures:
            raise RuntimeError("Le résultat diffère du scénario bras inconnu")
        print("OK — Position du bras inconnue. T11 a bloqué le dépôt avant le premier mouvement.")
        return


if __name__ == "__main__":
    try:
        with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as bus:
            bus.bind(("can0",))
            verifier(bus)
    except (OSError, RuntimeError) as exc:
        sys.exit(f"Essai non validé : {exc}")
