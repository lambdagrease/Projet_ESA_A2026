import tempfile
import unittest
from pathlib import Path
from modules.memoire_defauts import MemoireDefauts


class TestMemoireDefauts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dossier = Path(self.tmp.name)
        self.memoire = MemoireDefauts(self.dossier)

    def test_aucun_defaut_enregistre(self):
        self.assertFalse(self.memoire.lire().blocage)

    def test_defaut_persistant(self):
        self.assertTrue(self.memoire.signaler('T11', 'Défaut fictif').blocage)
        etat = MemoireDefauts(self.dossier).lire()
        self.assertTrue(etat.blocage)
        self.assertEqual(etat.message, 'T11 : Défaut fictif')

    def test_premier_defaut_conserve(self):
        self.memoire.signaler('T12', 'Premier défaut')
        self.memoire.signaler('T11', 'Deuxième défaut')
        self.assertEqual(self.memoire.lire().message, 'T12 : Premier défaut')

    def test_json_corrompu(self):
        self.memoire.chemin.write_text('{')
        self.assertTrue(self.memoire.lire().blocage)

    def test_marqueur_vide(self):
        self.memoire.chemin.touch()
        self.assertTrue(self.memoire.lire().blocage)

    def test_dossier_absent(self):
        memoire = MemoireDefauts(self.dossier / 'absent')
        self.assertTrue(memoire.lire().blocage)
        with self.assertRaises(OSError):
            memoire.signaler('T11', 'Défaut fictif')

    def test_marqueur_non_regulier(self):
        self.memoire.chemin.mkdir()
        self.assertTrue(self.memoire.lire().blocage)


if __name__ == '__main__':
    unittest.main(verbosity=2)
