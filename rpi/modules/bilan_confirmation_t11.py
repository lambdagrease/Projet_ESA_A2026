"""Bilan de confirmation T11 en lecture seule, aucune autorisation moteur."""
from modules.memoire_defauts import MemoireDefauts


def bilan_confirmation(transactions, numero, etat, zone_confirmee):
    try:
        ligne = transactions.obtenir_transaction(numero)
        if ligne is None or ligne.get('etat') != 'CREEE':
            return 'T11 : transaction absente ou non en attente de rangement.'
        place = ligne['place']
        b = etat.bilan(place)
        def rep(val):
            return 'oui' if val is True else 'non' if val is False else 'inconnu'
        mem = MemoireDefauts(transactions.fichier.parent).lire()
        return (f'T11 — Billet {numero:06d}, place {place}\n'
                f"Place libre : {rep(b['place_libre'])} | Rampe occupée : {rep(b['rampe_occupee'])}\n"
                f"Zone déclarée libre : {rep(zone_confirmee)} | HAUT : "
                f"{'reçu' if b['heartbeat_haut'] is not None else 'inconnu'}\n"
                f"Conflits IR : {', '.join(b['conflits_ir']) or 'aucun observé'}\n"
                f"Mémoire : {mem.message}\n"
                'Rangement physique non activé — aucun mouvement.')
    except (OSError, ValueError, KeyError, TypeError) as erreur:
        return f'T11 : bilan indisponible ({erreur}). Aucun mouvement.'
