"""Conditions de départ T11 : mesures récentes et constat explicite de l'opérateur."""
from modules.controleur_depot import Preparation
from modules.memoire_defauts import MemoireDefauts


def preparer_depot(transactions, numero, etat, *, zone_confirmee, entree_confirmee):
    ligne = transactions.obtenir_transaction(numero)
    if ligne is None or ligne.get("etat") != "CREEE":
        raise ValueError("Billet absent ou déjà traité.")
    if zone_confirmee is not True or entree_confirmee is not True:
        raise ValueError("Confirmer l'entrée du véhicule et la zone de déplacement dégagée.")
    mem = MemoireDefauts(transactions.fichier.parent).lire()
    if mem.blocage:
        raise RuntimeError(mem.message)
    bilan = etat.bilan(ligne["place"])
    if bilan["conflits_ir"]:
        raise RuntimeError("Conflit de données IR : dépôt refusé.")
    if bilan["place_libre"] is not True:
        raise ValueError("Place occupée, inconnue ou mesure expirée.")
    if bilan["rampe_occupee"] is not True:
        raise ValueError("Véhicule non détecté sur la rampe ou mesure inconnue.")
    if bilan["heartbeat_haut"] != 1:
        raise RuntimeError("STM32 HAUT non disponible.")
    # L'entrée est constatée par l'opérateur, pas inventée comme un second capteur.
    # Le verrou, la rampe, la place et les états des axes sont recontrôlés par
    # l'adaptateur physique ; ce bilan seul ne constitue pas une sécurité matérielle.
    return Preparation(bilan["place_libre"], entree_confirmee, zone_confirmee,
                       bilan["rampe_occupee"], bilan["heartbeat_haut"] == 1)
