"""Deux essais T11 de la vérification d'origine, exclusivement sur vcan0."""
import socket
import sys

from essai_bras_retracte_vcan import TRAME, recevoir
from modules.controleur_depot import ControleurDepot, Preparation


LECTURES = {
    "verifier_bras_retracte": (0x120, 3, 0),
    "verifier_etage": (0x100, 2, 0),
    "verifier_orientation": (0x110, 2, 0xFF),
}


def scenario(pi, stm, etage):
    print(f"Essai avec le chariot à l'étage {etage}")
    commandes = []

    def envoyer(commande):
        commandes.append(commande.action)
        ident, action, parametre = LECTURES[commande.action]
        pi.send(TRAME.pack(ident, 3, bytes([commande.numero, action, parametre])))

    depot = ControleurDepot(envoyer, lambda transaction: None)
    depot.demarrer(42, 1, 3, 9, Preparation(True, True, True, True, True))

    for ident, action, position in [(0x120, 3, 1), (0x100, 2, etage)]:
        requete = recevoir(stm, ident, 3)
        if requete[1:] != bytes([action, 0]):
            raise ValueError("Demande de lecture incorrecte")
        reponse = bytes([requete[0], 2, position, 0])
        if ident == 0x100:
            reponse += bytes([1])  # Position estimée
        stm.send(TRAME.pack(ident + 0x100, len(reponse), reponse))
        etat = recevoir(pi, ident + 0x100, len(reponse))
        if etat != reponse:
            raise ValueError("Réponse reçue différente de la réponse simulée")
        depot.reponse(etat[0], "termine", etat[2])

    if etage == 0:
        lecture = recevoir(stm, 0x110, 3)
        if lecture[1:] != bytes([2, 0xFF]) or depot.commande.cible != 0:
            raise ValueError("Lecture de l'orientation attendue")
        print("OK — Étage 0 : T11 demande la lecture de l’orientation.")
    else:
        if depot.etat != "defaut" or commandes != ["verifier_bras_retracte", "verifier_etage"]:
            raise ValueError("Le dépôt devait s'arrêter après la lecture de l'étage")
        print("OK — Étage 1 : dépôt bloqué avant le déploiement du bras.")


if __name__ == "__main__":
    try:
        with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as pi, \
             socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as stm:
            for bus in (pi, stm):
                bus.bind(("vcan0",))
                bus.settimeout(2)
            for etage in (0, 1):
                scenario(pi, stm, etage)
    except (OSError, KeyError, ValueError) as erreur:
        sys.exit(f"Essai non validé : {erreur}")
