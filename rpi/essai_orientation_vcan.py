"""Vérifie l'orientation et le début de prise avec un STM simulé sur vcan0."""
import socket
import sys

from essai_origine_vcan import LECTURES, TRAME, recevoir
from modules.controleur_depot import ControleurDepot, Preparation

COMMANDES = {**LECTURES, "deployer": (0x120, 1, 0), "soulever": (0x100, 3, 0)}


def scenario(pi, stm, orientation):
    print(f"Orientation simulée {orientation:02X}")
    actions = []

    def envoyer(cmd):
        actions.append(cmd.action)
        ident, action, param = COMMANDES[cmd.action]
        pi.send(TRAME.pack(ident, 3, bytes([cmd.numero, action, param])))

    depot = ControleurDepot(envoyer, lambda transaction: None)
    depot.demarrer(42, 1, 3, 9, Preparation(True, True, True, True, True))

    def repondre(ident_etat, donnees):
        stm.send(TRAME.pack(ident_etat, len(donnees), donnees))
        etat = recevoir(pi, ident_etat, len(donnees))
        if etat != donnees:
            raise ValueError("Réponse simulée inattendue")
        resultat = {1: "accepte", 2: "termine"}[etat[1]]
        depot.reponse(etat[0], resultat, etat[2])

    for ident, action, param, position in (
        (0x120, 3, 0, 1), (0x100, 2, 0, 0), (0x110, 2, 0xFF, orientation)
    ):
        requete = recevoir(stm, ident, 3)
        if requete[1:] != bytes([action, param]):
            raise ValueError("Commande de lecture inattendue")
        etat = bytes([requete[0], 2, position, 0])
        if ident == 0x100:
            etat += bytes([1])  # Étage estimé
        repondre(ident + 0x100, etat)

    if orientation != 0:
        if depot.etat != "defaut" or actions != list(LECTURES):
            raise ValueError("Le dépôt devait être bloqué après les trois lectures")
        print(f"OK — Orientation {orientation:02X} : dépôt bloqué.")
        return

    demande = recevoir(stm, 0x120, 3)
    if demande[1:] != bytes([1, 0]):
        raise ValueError("Déploiement attendu")
    sequence = demande[0]
    repondre(0x220, bytes([sequence, 1, 3, 0]))  # Accepté, bras en mouvement
    if actions != [*LECTURES, "deployer"] or depot.commande.action != "deployer":
        raise ValueError("T11 doit attendre la fin du déploiement")
    repondre(0x220, bytes([sequence, 2, 2, 0]))  # Terminé, bras déployé
    demande = recevoir(stm, 0x100, 3)
    if demande[1:] != bytes([3, 0]) or actions[-1] != "soulever":
        raise ValueError("Soulèvement attendu après le déploiement")
    print("OK — Orientation 00 : soulèvement demandé après la fin du déploiement.")


if __name__ == "__main__":
    try:
        with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as pi, \
             socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as stm:
            for bus in (pi, stm):
                bus.bind(("vcan0",))
                bus.settimeout(2)
            for orientation in (0, 1, 0xFF):
                scenario(pi, stm, orientation)
    except (KeyError, OSError, ValueError) as erreur:
        sys.exit(f"Essai non validé : {erreur}")
