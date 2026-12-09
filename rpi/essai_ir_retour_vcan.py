"""Confirmation IR et retour du dépôt à E1.3, sur bus virtuel exclusivement."""
import socket
import sys

from essai_orientation_vcan import COMMANDES, TRAME, recevoir
from modules.controleur_depot import ControleurDepot, Preparation


def scenario(pi, stm, voiture_presente):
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

    factures = []
    temps = 0.0
    depot = ControleurDepot(envoyer, factures.append, horloge=lambda: temps)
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

    terminer_mouvement(0x100, 1, 1, 0, 1)
    terminer_mouvement(0x110, 1, 3, 0, 3)
    terminer_mouvement(0x120, 1, 0, 3, 2)
    avant_retour = len(journal)
    terminer_mouvement(0x100, 4, 0, 1, 1)

    def simuler_ir(indice, present, compteur):
        donnees = bytes([indice, int(present), compteur])
        stm.send(TRAME.pack(0x300, 3, donnees))
        capteur, valeur, _ = recevoir(pi, 0x300, 3)
        depot.presence_ir(capteur, bool(valeur))

    def verifier_attente():
        if depot.etat != "attendre_ir" or factures or len(journal) != avant_retour:
            raise ValueError("T11 devait attendre le capteur de la place")

    verifier_attente()
    simuler_ir(8, True, 1)  # Autre place
    simuler_ir(9, False, 2)  # E1.3 encore libre sur ce banc simulé
    temps = depot.delai_ir - 0.1
    depot.mettre_a_jour()
    verifier_attente()

    if not voiture_presente:
        temps += 1
        depot.mettre_a_jour()
        if depot.etat != "defaut":
            raise ValueError("Défaut attendu après expiration du délai IR")
        simuler_ir(9, True, 3)  # Détection tardive
        if factures or len(journal) != avant_retour or depot.etat != "defaut":
            raise ValueError("Facturation ou reprise après expiration du délai")
        print("OK — IR absent à temps : défaut, aucune facturation ni retour.")
        return

    simuler_ir(9, True, 3)
    simuler_ir(9, True, 3)  # Même événement reçu deux fois
    if factures != [42] or journal[avant_retour:] != ["retracter"]:
        raise ValueError("Une facturation et une seule rétraction attendues")
    terminer_mouvement(0x120, 2, 0, 3, 1)
    terminer_mouvement(0x110, 1, 0, 3, 0)
    terminer_mouvement(0x100, 1, 0, 1, 0)
    if depot.etat != "termine" or factures != [42]:
        raise ValueError("Fin de dépôt ou facturation incorrecte")
    print("OK — IR confirmé : facturation simulée une fois, retour à l’origine terminé.")


if __name__ == "__main__":
    try:
        with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as pi, \
             socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as stm:
            for bus in (pi, stm):
                bus.bind(("vcan0",))
                bus.settimeout(2)
            for presence in (True, False):
                scenario(pi, stm, presence)
    except (KeyError, OSError, ValueError) as erreur:
        sys.exit(f"Essai non validé : {erreur}")
