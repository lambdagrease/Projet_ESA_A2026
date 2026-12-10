import fcntl
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from modules.memoire_defauts import MemoireDefauts
from rearmer_mecanique import rearmer, CONFIRMATION

class TestRearmement(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dossier = Path(tmp.name)
        self.mem = MemoireDefauts(self.dossier)
        self.mem.signaler('T11', 'Défaut fictif')

    def appeler(self, *reponses):
        it = iter(reponses)
        return rearmer(self.dossier, lambda _: next(it), lambda _: None)

    def test_archive_et_rearmement(self):
        archive = self.appeler('Correction fictive vérifiée', CONFIRMATION)
        self.assertFalse(self.mem.lire().blocage)
        data = json.loads(archive.read_text())
        self.assertEqual(data['defaut_original']['raison'], 'Défaut fictif')
        self.assertEqual(data['verification_operateur'], 'Correction fictive vérifiée')

    def test_refus_sans_correction(self):
        with self.assertRaises(RuntimeError): self.appeler('')
        self.assertTrue(self.mem.lire().blocage)

    def test_refus_sans_confirmation(self):
        with self.assertRaises(RuntimeError): self.appeler('Correction fictive', 'non')
        self.assertTrue(self.mem.lire().blocage)

    def test_verrou_occupe(self):
        with (self.dossier / 'depot_t11.lock').open('a+b') as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(RuntimeError): self.appeler()
        self.assertTrue(self.mem.lire().blocage)

    def test_marqueur_corrompu(self):
        self.mem.chemin.write_text('{')
        with self.assertRaises(RuntimeError): self.appeler()
        self.assertTrue(self.mem.lire().blocage)

    def test_archive_echec(self):
        with patch('rearmer_mecanique._sync_dossier', side_effect=OSError('fictif')):
            with self.assertRaises(OSError): self.appeler('Correction fictive', CONFIRMATION)
        self.assertTrue(self.mem.lire().blocage)

    def test_absence_defaut(self):
        self.appeler('Correction fictive', CONFIRMATION)
        self.assertIsNone(self.appeler())

if __name__ == '__main__': unittest.main(verbosity=2)
