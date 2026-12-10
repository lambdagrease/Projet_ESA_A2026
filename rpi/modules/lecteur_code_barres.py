"""Le lecteur HID et la saisie manuelle partagent la meme validation."""
import re


class LecteurCodeBarres:
    def traiter_saisie(self, texte: str) -> int | None:
        if not isinstance(texte, str) or re.fullmatch(r"[0-9]{6}", texte) is None:
            return None
        numero = int(texte)
        return numero if 1 <= numero <= 999999 else None

    def est_disponible(self) -> bool | None:
        # Un clavier HID generique ne permet pas d'identifier le lecteur ici.
        # None signifie inconnu, pas un lecteur detecte ou absent.
        return None
