from time import monotonic


class GestionReservation:
    """
    Gère les réservations temporaires et leur confirmation.

    Utilisation de base :
        gestion = GestionReservation(modele_places)
        gestion.reserver_place("E1.3", "session_1")
        gestion.obtenir_places()
        gestion.annuler_reservation("session_1")

    Pour confirmer un dépôt, fournir également :
        - creer_transaction(place, session_id) -> int | None
        - verifier_conditions(place, session_id) -> bool

    Ces fonctions permettent de raccorder T03 aux autres modules.
    Leur contrat exact reste à harmoniser lors de l'intégration.

    Cette classe ne commande pas la barrière et ne lance aucun minuteur.
    Un QTimer externe doit appeler expiration_reservation() régulièrement.

    Version actuelle :
        - données conservées en mémoire;
        - appels prévus dans un même fil d'exécution;
        - un seul gestionnaire partagé dans l'application.
    """

    def __init__(
        self,
        modele_places: dict,
        creer_transaction=None,
        verifier_conditions=None,
        horloge=monotonic
    ):
        """
        Prépare le gestionnaire.

        modele_places :
            Dictionnaire partagé des états des places.
            Exemple : {"E1.1": "libre", "E1.2": "occupe"}.
            Il est utilisé directement, sans créer un deuxième modèle.

        creer_transaction :
            Fonction qui demande une transaction à T04.
            Retour attendu : numéro de transaction, ou None si refusé.

        verifier_conditions :
            Fonction qui vérifie les conditions nécessaires au dépôt.
            Retour attendu : True si permis, False sinon.
            Elle doit tenir compte des états réels lors de l'intégration.

        horloge :
            Fonction retournant un temps en secondes.
            Par défaut : monotonic, adaptée aux mesures de durée.
            Peut être remplacée par une horloge simulée pour les tests.
        """
        self.places = modele_places

        # Réservations indexées par identifiant de session.
        # Exemple :
        # {
        #     "session_1": {
        #         "place": "E1.3",
        #         "confirmee": False,
        #         "expiration": 160.0
        #     }
        # }
        # La clé "transaction_id" est ajoutée après confirmation.
        self.reservations = {}

        self.creer_transaction = creer_transaction
        self.verifier_conditions = verifier_conditions
        self.horloge = horloge

        # Durée accordée pour confirmer la sélection, en secondes.
        self.delai_confirmation = 60

    def obtenir_places(self) -> dict:
        """
        Retourne un instantané des états des places.

        Exemple :
            etats = gestion.obtenir_places()
            print(etats["E1.3"])

        La copie évite de modifier le dictionnaire partagé en modifiant
        le résultat retourné. Elle suffit pour nos états en texte.
        """
        return self.places.copy()

    def reserver_place(self, place: str, session_id: str) -> bool:
        """
        Réserve une place libre pour une session.

        Exemple :
            succes = gestion.reserver_place("E1.3", "session_1")

        Retour :
            True : réservation créée avec une échéance de 60 secondes.
            False : session vide, réservation déjà active pour la session,
                    place inexistante ou place non libre.

        La disponibilité repose ici sur l'état du modèle partagé.
        Ce modèle devra refléter les informations validées du système.
        """
        if not session_id.strip():
            return False

        # Une session ne peut posséder qu'une réservation active.
        if session_id in self.reservations:
            return False

        if place not in self.places:
            return False

        if self.places[place] != "libre":
            return False

        # Enregistrer le propriétaire et l'échéance avant de retourner.
        self.reservations[session_id] = {
            "place": place,
            "confirmee": False,
            "expiration": self.horloge() + self.delai_confirmation
        }

        self.places[place] = "reserve"
        return True

    def annuler_reservation(self, session_id: str) -> bool:
        """
        Supprime une réservation temporaire.

        Exemple :
            succes = gestion.annuler_reservation("session_1")

        Retour :
            True : réservation supprimée.
            False : réservation absente ou déjà confirmée.

        La place redevient libre seulement si son état est "reserve".
        Un état "defaut" ou "maintenance" est conservé.
        """
        if session_id not in self.reservations:
            return False

        reservation = self.reservations[session_id]

        # Protéger une réservation déjà associée à un dépôt confirmé.
        if reservation["confirmee"]:
            return False

        place = reservation["place"]

        if self.places[place] == "reserve":
            self.places[place] = "libre"

        del self.reservations[session_id]
        return True

    def expiration_reservation(self, session_id: str) -> None:
        """
        Annule une réservation temporaire si son délai est écoulé.

        Exemple :
            gestion.expiration_reservation("session_1")

        Ne retourne aucune valeur utile.
        Ne fait rien si la réservation :
            - n'existe pas;
            - est confirmée;
            - n'a pas encore atteint son échéance.

        Cette méthode ne provoque aucune attente.
        Elle doit être appelée par le programme, notamment via QTimer.
        """
        reservation = self.reservations.get(session_id)

        if reservation is None:
            return

        if reservation["confirmee"]:
            return

        if self.horloge() < reservation["expiration"]:
            return

        self.annuler_reservation(session_id)

    def confirmer_depot(self, session_id: str) -> int | None:
        """
        Vérifie la réservation et demande une transaction à T04.

        Exemple :
            numero = gestion.confirmer_depot("session_1")
            if numero is not None:
                print("Transaction :", numero)

        Retour :
            int : numéro fourni par T04.
            None : confirmation impossible.

        Après confirmation :
            - le numéro est enregistré;
            - l'annulation et l'expiration sont refusées;
            - un deuxième appel retourne le même numéro sans rappeler T04.

        Les fonctions fournies doivent retourner rapidement.
        Cette méthode n'ouvre pas la barrière et ne confirme pas
        le rangement physique du véhicule.
        """
        if session_id not in self.reservations:
            return None

        reservation = self.reservations[session_id]

        # Traiter un double clic sans créer une deuxième transaction.
        if reservation["confirmee"]:
            return reservation.get("transaction_id")

        # Refuser une confirmation à l'échéance ou après.
        if self.horloge() >= reservation["expiration"]:
            self.expiration_reservation(session_id)
            return None

        place = reservation["place"]

        # Ne pas confirmer si l'état a changé depuis la sélection.
        if self.places.get(place) != "reserve":
            return None

        # Sans les services nécessaires, aucune confirmation.
        if self.verifier_conditions is None:
            return None

        if self.creer_transaction is None:
            return None

        if not self.verifier_conditions(place, session_id):
            return None

        transaction_id = self.creer_transaction(place, session_id)

        if transaction_id is None:
            return None

        # Confirmer seulement après réception du numéro.
        reservation["transaction_id"] = transaction_id
        reservation["confirmee"] = True

        return transaction_id

    def terminer_session(self, session_id: str) -> bool:
        """Libère la session client après remise du billet. La place reste réservée."""
        reservation = self.reservations.get(session_id)
        if reservation is None or not reservation["confirmee"]:
            return False
        del self.reservations[session_id]
        return True
