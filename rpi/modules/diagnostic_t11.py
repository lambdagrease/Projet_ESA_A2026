"""Diagnostic T11 uniquement : aucune commande d'actionneur ni autorisation."""
from modules.etat_depot import EtatDepot


class DiagnosticT11:
    def __init__(self, envoyer, etat=None):
        self.envoyer = envoyer
        self.etat = etat if etat is not None else EtatDepot(delai_ir=5)

    def recevoir(self, ident, data):
        self.etat.recevoir(ident, data)

    def demander_ir(self):
        self.envoyer(0x302, b'\xff')

    def texte(self, place="E1.3"):
        bilans = [self.etat.bilan(f'E{e}.{p}') for e in (1, 2) for p in range(1, 8)]
        b = bilans[0]
        libres = sum(x['place_libre'] is True for x in bilans)
        occupees = sum(x['place_libre'] is False for x in bilans)
        inconnues = 14 - libres - occupees
        def rep(val):
            return 'inconnu' if val is None else ('oui' if val else 'non')
        hb = b['heartbeat_haut']
        return (f"T11 — Diagnostic seulement | HAUT : {hb if hb is not None else 'inconnu'}\n"
                f"IR : {libres} libres, {occupees} occupées, {inconnues} inconnues | "
                f"Rampe occupée : {rep(b['rampe_occupee'])}\n"
                f"Dernières réponses : bras rétracté {rep(b['derniere_reponse_bras_retracte'])} | "
                f"étage 0 {rep(b['derniere_reponse_etage_0'])} | "
                f"LOAD {rep(b['derniere_reponse_rotation_load'])}\n"
                f"Conflits IR détectés : {', '.join(b['conflits_ir']) or 'aucun observé'}\n"
                + self.texte_conditions(place))

    def texte_conditions(self, place):
        """Bilan de lecture, jamais une autorisation de déplacement."""
        b = self.etat.bilan(place)
        def rep(v):
            return 'inconnu' if v is None else ('oui' if v else 'non')
        return (f"Conditions observées — {place} (diagnostic seulement)\n"
                f"Place libre : {rep(b['place_libre'])} | "
                f"Véhicule sur rampe : {rep(b['rampe_occupee'])}\n"
                "Entrée et confirmation utilisateur : non raccordées\n"
                "Disponibilité mécanique : non certifiée")
