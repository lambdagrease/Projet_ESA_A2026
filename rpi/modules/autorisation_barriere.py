class AutorisationBarriere:
    def __init__(self, barriere):
        self.barriere = barriere

    def demander_ouverture(
        self,
        transaction_id: int | None,
        billet_confirme: bool,
        securite_validee: bool
    ) -> bool:
        # Le dépôt doit avoir une transaction.
        if transaction_id is None:
            return False

        # L'utilisateur doit avoir confirmé le billet ou noté le numéro.
        if billet_confirme is not True:
            return False

        # La sécurité doit être explicitement validée.
        if securite_validee is not True:
            return False

        return self.barriere.ouvrir()