class CommandeBarriere:
    """
    Simulation de la barrière pour les essais sur Windows.

    Aucun signal GPIO ou PWM n'est envoyé.

    L'état mémorisé représente une estimation :
        None  : position inconnue;
        True  : ouverte;
        False : fermée.

    Les autorisations de dépôt et de billet devront être vérifiées
    avant d'appeler ouvrir() dans la séquence complète.
    """

    def __init__(self):
        # Au démarrage, aucune position n'a encore été commandée.
        self._ouverte = None

    def ouvrir(self) -> bool:
        """
        Simule une ouverture instantanée.

        Retourne True : la commande simulée a réussi.
        Cela ne constitue pas une mesure physique de position.
        """
        self._ouverte = True
        return True

    def fermer(self) -> bool:
        """
        Simule une fermeture instantanée.

        Retourne True : la commande simulée a réussi.
        """
        self._ouverte = False
        return True

    def est_ouverte(self) -> bool | None:
        """
        Retourne l'état estimé sans commander de mouvement.

        True  : ouverte.
        False : fermée.
        None  : inconnue.
        """
        return self._ouverte