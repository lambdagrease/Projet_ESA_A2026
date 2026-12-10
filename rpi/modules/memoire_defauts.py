"""Mémoire persistante de diagnostic T11/T12, indépendante du CAN.
L'absence de marqueur ne constitue pas une autorisation de mouvement.
Aucun effacement automatique ni commande d'actionneur.
"""
from dataclasses import dataclass
from pathlib import Path
from datetime import datetime, timezone
import json
import os
import stat


@dataclass(frozen=True)
class EtatDefaut:
    blocage: bool
    message: str


class MemoireDefauts:
    def __init__(self, dossier):
        self.dossier = Path(dossier)
        self.chemin = self.dossier / 'defaut_mecanique.json'

    def lire(self):
        try:
            if not stat.S_ISDIR(self.dossier.stat().st_mode):
                return EtatDefaut(True, 'Dossier de diagnostic invalide')
            try:
                info = self.chemin.lstat()
            except FileNotFoundError:
                return EtatDefaut(False, 'Aucun défaut enregistré (diagnostic seulement)')
            if not stat.S_ISREG(info.st_mode):
                return EtatDefaut(True, 'Marqueur de défaut invalide')
            data = json.loads(self.chemin.read_text(encoding='utf-8'))
            if data['origine'] not in ('T11', 'T12') or not isinstance(data['raison'], str):
                raise ValueError('Contenu invalide')
            return EtatDefaut(True, f"{data['origine']} : {data['raison']}")
        except (OSError, ValueError, KeyError, TypeError, UnicodeError):
            return EtatDefaut(True, 'Mémoire de défaut inaccessible ou invalide')

    def signaler(self, origine, raison):
        """Conserve le premier défaut; lève OSError si écriture impossible."""
        if origine not in ('T11', 'T12') or not isinstance(raison, str) or not raison.strip():
            raise ValueError('Origine ou raison invalide')
        data = {'origine': origine, 'raison': raison,
                'date_utc': datetime.now(timezone.utc).isoformat()}
        try:
            fd = os.open(self.chemin, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return self.lire()
        with os.fdopen(fd, 'w', encoding='utf-8') as fichier:
            json.dump(data, fichier, ensure_ascii=False)
            fichier.flush()
            os.fsync(fichier.fileno())
        fd_dossier = os.open(self.dossier, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd_dossier)
        finally:
            os.close(fd_dossier)
        return self.lire()
