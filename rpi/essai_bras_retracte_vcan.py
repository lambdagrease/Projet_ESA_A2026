"""Essai T11 sur vcan0. Le second socket joue le rôle du STM32 Haut."""
import socket
import sys

from essai_bras_can import TRAME
from modules.controleur_depot import ControleurDepot, Preparation


def recevoir(bus, identifiant, taille):
    ident, dlc, donnees = TRAME.unpack(bus.recv(TRAME.size))
    if (ident, dlc) != (identifiant, taille):
        raise ValueError(f"Trame inattendue : {ident:03X} [{dlc}]")
    print(f"{ident:03X} [{dlc}] {donnees[:dlc].hex(' ').upper()}")
    return donnees[:dlc]


def essai(pi, stm):
    lectures = {"verifier_bras_retracte": (0x120, 3), "verifier_etage": (0x100, 2)}

    def envoyer(cmd):
        ident, action = lectures[cmd.action]
        pi.send(TRAME.pack(ident, 3, bytes([cmd.numero, action, 0])))

    depot = ControleurDepot(envoyer, lambda transaction: None)
    depot.demarrer(42, 1, 3, 9, Preparation(True, True, True, True, True))
    demande = recevoir(stm, 0x120, 3)
    if demande[1:] != bytes([3, 0]):
        raise ValueError("Lecture du bras attendue")
    stm.send(TRAME.pack(0x220, 4, bytes([demande[0], 2, 1, 0])))
    numero, resultat, position, defaut = recevoir(pi, 0x220, 4)
    if (numero, resultat, position, defaut) != (demande[0], 2, 1, 0):
        raise ValueError("Réponse du bras inattendue")
    depot.reponse(numero, "termine", position)
    lecture = recevoir(stm, 0x100, 3)
    if lecture[1:] != bytes([2, 0]) or depot.commande.cible != 0:
        raise ValueError("Lecture de l'étage pour vérifier l'origine attendue")
    print("OK — Bras rétracté. T11 demande la lecture de l’étage.")


if __name__ == "__main__":
    try:
        with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as pi, \
             socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as stm:
            for bus in (pi, stm):
                bus.bind(("vcan0",))
                bus.settimeout(2)
            essai(pi, stm)
    except (OSError, ValueError, KeyError) as erreur:
        sys.exit(f"Essai vcan0 non validé : {erreur}")
