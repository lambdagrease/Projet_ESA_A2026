"""Fin de prise pour E1.3, sur bus virtuel exclusivement."""
import socket
import sys

from essai_orientation_vcan import COMMANDES, TRAME, recevoir
from modules.controleur_depot import ControleurDepot, Preparation


def scenario(pi, stm, position_relue):
    journal = []

    def envoyer(cmd):
        if cmd.action == "aller_etage":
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

    for ident, action, en_cours, termine in (
        (0x100, 3, 0, 0),  # Soulèvement à l'origine
        (0x120, 2, 3, 1),  # Rétraction du bras
    ):
        numero = attendre_commande(ident, action, 0)
        avant = len(journal)
        repondre(ident + 0x100, numero, 1, en_cours)
        if len(journal) != avant or depot.commande is None or depot.commande.numero != numero:
            raise ValueError("T11 a progressé avant la fin du mouvement")
        repondre(ident + 0x100, numero, 2, termine)

    numero = attendre_commande(0x120, 3, 0)
    avant = len(journal)
    repondre(0x220, numero, 2, position_relue)
    if position_relue == 1:
        attendre_commande(0x100, 1, 1)
        print("OK — Bras rétracté après relecture. Montée à l’étage 1 demandée.")
    elif depot.etat == "defaut" and len(journal) == avant:
        print("OK — Bras inconnu après relecture. Dépôt bloqué avant la montée.")
    else:
        raise ValueError("T11 devait bloquer le dépôt")


if __name__ == "__main__":
    try:
        with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as pi, \
             socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as stm:
            for bus in (pi, stm):
                bus.bind(("vcan0",))
                bus.settimeout(2)
            for position in (1, 0):
                scenario(pi, stm, position)
    except (KeyError, OSError, ValueError) as erreur:
        sys.exit(f"Essai non validé : {erreur}")
