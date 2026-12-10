"""Réarmement opérateur du défaut persistant, hors application et hors CAN."""
import argparse
import fcntl
import json
import os
import stat
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from modules.memoire_defauts import MemoireDefauts

CONFIRMATION = 'CAUSE CORRIGEE ET BANC VERIFIE'


def _sync_dossier(dossier):
    fd = os.open(dossier, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def rearmer(dossier, demander=input, afficher=print):
    dossier = Path(dossier)
    memoire = MemoireDefauts(dossier)
    if not dossier.is_dir():
        raise RuntimeError('Dossier des transactions introuvable.')
    with (dossier / 'depot_t11.lock').open('a+b') as verrou:
        try:
            fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as e:
            raise RuntimeError('Mécanique réservée : réarmement refusé.') from e
        etat = memoire.lire()
        afficher(etat.message)
        if not etat.blocage:
            return None
        try:
            info = memoire.chemin.lstat()
            if not stat.S_ISREG(info.st_mode):
                raise ValueError('marqueur non régulier')
            brut = memoire.chemin.read_bytes()
            ancien = json.loads(brut)
            if not isinstance(ancien, dict) or ancien.get('origine') not in ('T11', 'T12') or not isinstance(ancien.get('raison'), str) or not ancien['raison'].strip():
                raise ValueError('marqueur invalide')
        except (OSError, ValueError, TypeError) as e:
            raise RuntimeError('Défaut illisible : intervention nécessaire, aucun effacement.') from e
        afficher('Application fermée, mécanique immobilisée, rampe vide : à vérifier sur le banc.')
        afficher('La cause doit être corrigée avant le réarmement. Aucun ordre CAN ne sera envoyé.')
        raison = demander('Cause identifiée et correction/vérification réalisée : ').strip()
        if not raison:
            raise RuntimeError('Correction non documentée : réarmement annulé.')
        if demander(f'Taper exactement {CONFIRMATION} : ').strip() != CONFIRMATION:
            raise RuntimeError('Confirmation absente : défaut conservé.')
        if memoire.chemin.read_bytes() != brut:
            raise RuntimeError('Le défaut a changé : réarmement refusé.')
        archive = dossier / ('defaut_mecanique_archive_' + uuid4().hex + '.json')
        contenu = {'defaut_original': ancien, 'verification_operateur': raison,
                   'rearmement_utc': datetime.now(timezone.utc).isoformat()}
        fd = os.open(archive, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as fichier:
            json.dump(contenu, fichier, ensure_ascii=False, indent=2)
            fichier.write('\n')
            fichier.flush()
            os.fsync(fichier.fileno())
        _sync_dossier(dossier)
        # Le marqueur reste actif jusqu'à la sauvegarde durable de l'historique.
        if memoire.chemin.read_bytes() != brut:
            raise RuntimeError('Le défaut a changé : marqueur conservé.')
        memoire.chemin.unlink()
        _sync_dossier(dossier)
        afficher(f'Défaut archivé : {archive}')
        afficher('Réarmement logiciel effectué. Aucun mouvement demandé. Références à revalider.')
        return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--transactions', type=Path, default=Path(os.getenv('FICHIER_TRANSACTIONS') or Path(__file__).resolve().parent / 'donnees' / 'transactions.csv'))
    args = parser.parse_args()
    try:
        rearmer(args.transactions.parent)
    except (RuntimeError, OSError, EOFError, KeyboardInterrupt) as e:
        print(f'Réarmement interrompu : {e}')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
