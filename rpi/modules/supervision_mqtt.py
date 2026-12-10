"""Raccord T13 : lecture des modèles existants, comptes T02, mécanique non raccordée."""
from datetime import datetime
from pathlib import Path
from t13.service import Service, Journal, Refus
from t13.transport import TransportMQTT
from t13.serveur import ServeurMQTT


class StationnementExistant:
    def __init__(self, depot, transactions, simulation=False):
        self.depot, self.transactions, self.simulation = depot, transactions, simulation

    def commander(self, nom, message):
        raise Refus('NON_RACCORDE', 'Contrôleur global / ARRET_RPI / REARMEMENT_CMD non intégrés. Aucune action mécanique effectuée.')

    def instantanes(self):
        lignes = self.transactions.lister_transactions()
        places = self.depot.gestion.obtenir_places()
        places.update(self.transactions.places_actives())
        aujourd_hui = datetime.now().date()
        du_jour = lambda instant: instant is not None and datetime.fromtimestamp(instant).date() == aujourd_hui
        return {
            'etat': {'etat': 'INCONNU', 'commandes_disponibles': [],
                     'source': 'Modèles RPi — contrôleur global non raccordé'},
            'places': {'places': places, 'source': 'modèle logiciel; occupation capteurs non confirmée'},
            'transactions': {'transactions': list(reversed(lignes[-100:])),
                'statistiques': {'depots': sum(du_jour(l.get('rangement')) for l in lignes),
                                 'retraits': sum(du_jour(l.get('sortie')) for l in lignes),
                                 'recettes_centimes': None},
                'periode': 'aujourd’hui — heure locale du Pi'},
            'anomalies': {'anomalies': [{'code': 'INTEGRATION',
                'message': 'Commandes générales non raccordées. États des places issus des modèles logiciels.'}]}
        }


def demarrer_supervision(depot, transactions, comptes, parent, *, broker, port=1883, equipe=3, simulation=False):
    # Même instance GestionComptes que la borne; aucun second modèle de comptes.
    fichier = Path(comptes.fichiers.dossier) / 't13_commandes.sqlite3'
    service = Service(StationnementExistant(depot, transactions, simulation), comptes, Journal(fichier))
    transport = TransportMQTT('rpi', broker, port, equipe, parent)
    serveur = ServeurMQTT(transport, service, parent)
    serveur.demarrer()
    return serveur
