"""Arrivée et début du dépôt à E1.3, sur bus virtuel exclusivement."""
import socket
import sys

from essai_orientation_vcan import COMMANDES, TRAME, recevoir
from modules.controleur_depot import ControleurDepot, Preparation


def scenario(pi, stm, etage_final, orientation_finale):
    journal = []

    def envoyer(cmd):
        if cmd.action == "tourner":
            ident, action, cible = 0x110, 1, cmd.cible
        elif cmd.action == "abaisser":
            ident, action, cible = 0x100, 4, 0
        elif cmd.action == "aller_etage":
            ident, action, cible = 0x100, 1, cmd.cible
        elif cmd.action == "retracter":
            ident, action, cible = 0x120, 2, 0
        else:
            ident, action, cible = COMMANDES[cmd.action]
        journal.append(cmd.action)
        pi.send(TRAME.pack(ident, 3, bytes([cmd.numero, action, cible])))

    depot = ControleurDepot(envoyer, lambda transaction: None)
    depot.demarrer(42, 1, 3, 9, Preparation(True, True, True, True, True))

    def attendre_commande(ident, action, cible):
        donnees = recevoir(stm, ident, 3)
        if donnees[1:] != bytes([action, cible]):
            raise ValueError(f"Commande inattendue sur {ident:03X}")
        return donnees[0]

    def repondre(ident, numero, resultat, position):
        donnees = bytes([numero, resultat, position, 0])
        if ident == 0x200:
            donnees += bytes([int(resultat == 2)])
        stm.send(TRAME.pack(ident, len(donnees), donnees))
        etat = recevoir(pi, ident, len(donnees))
        if etat != donnees:
            raise ValueError("Réponse différente de celle du STM simulé")
        depot.reponse(etat[0], {1: "accepte", 2: "termine"}[etat[1]], etat[2])

    for ident, action, cible, position in (
        (0x120, 3, 0, 1), (0x100, 2, 0, 0), (0x110, 2, 0xFF, 0),
        (0x120, 1, 0, 2),
    ):
        numero = attendre_commande(ident, action, cible)
        repondre(ident + 0x100, numero, 2, position)

    def terminer_mouvement(ident, action, cible, en_cours, fin):
        numero = attendre_commande(ident, action, cible)
        avant = len(journal)
        repondre(ident + 0x100, numero, 1, en_cours)
        if len(journal) != avant or depot.commande is None or depot.commande.numero != numero:
            raise ValueError("T11 a progressé avant la fin du mouvement")
        repondre(ident + 0x100, numero, 2, fin)

    terminer_mouvement(0x100, 3, 0, 0, 0)
    terminer_mouvement(0x120, 2, 0, 3, 1)
    numero = attendre_commande(0x120, 3, 0)
    repondre(0x220, numero, 2, 1)

    avant = len(journal)
    terminer_mouvement(0x100, 1, 1, 0, etage_final)
    if etage_final != 1:
        if depot.etat != "defaut" or len(journal) != avant:
            raise ValueError("T11 devait bloquer la rotation")
        print("OK — Mauvais étage : dépôt bloqué avant la rotation.")
        return

    avant = len(journal)
    terminer_mouvement(0x110, 1, 3, 0, orientation_finale)
    if orientation_finale != 3:
        if depot.etat != "defaut" or len(journal) != avant:
            raise ValueError("T11 devait bloquer le déploiement")
        print("OK — Mauvaise orientation : dépôt bloqué avant le déploiement.")
        return

    terminer_mouvement(0x120, 1, 0, 3, 2)
    attendre_commande(0x100, 4, 0)
    if journal[avant:] != ["deployer", "abaisser"]:
        raise ValueError("Après la rotation, T11 doit déployer puis abaisser")
    print("OK — E1.3 : bras déployé, puis abaissement demandé.")


if __name__ == "__main__":
    try:
        with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as pi, \
             socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as stm:
            for bus in (pi, stm):
                bus.bind(("vcan0",))
                bus.settimeout(2)
            for etage, angle in ((1, 3), (2, 3), (1, 2)):
                scenario(pi, stm, etage, angle)
    except (KeyError, OSError, ValueError) as erreur:
        sys.exit(f"Essai non validé : {erreur}")
