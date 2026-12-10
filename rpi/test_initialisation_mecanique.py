import fcntl
import tempfile
import unittest
from pathlib import Path
from modules.initialisation_mecanique import InitialisationMecanique
from modules.memoire_defauts import MemoireDefauts

class TestInitialisation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dossier = Path(self.tmp.name)
        self.t = 0
        self.tx = []
        self.init = InitialisationMecanique(lambda i,d:self.tx.append((i,d)),self.dossier,lambda _:None,lambda:self.t)
        self.addCleanup(self.init.annuler)

    def hb(self,etat=1): self.init.recevoir(0x041,bytes((0,etat)))
    def ir(self,rampe=0):
        self.init.recevoir(0x301,bytes((0,0,0,1)))
        self.init.recevoir(0x311,bytes((rampe,0,1)))
    def reponse(self,*valeurs):
        ident,data = self.tx[-1]
        self.init.recevoir(ident+0x100,bytes((data[0],*valeurs)))
    def debut(self):
        self.assertTrue(self.init.demarrer()); self.hb(); self.init.tick(); self.ir(); self.init.tick()
    def load(self):
        self.debut(); self.reponse(2,1,0); self.init.tick(); self.reponse(2,0,0,1)
        self.assertEqual(self.init.etat,'confirmation_load')

    def test_cycle_reference_inconnue(self):
        self.debut(); self.reponse(2,0,0); self.init.tick(); self.reponse(1,3,0); self.reponse(2,1,0)
        self.init.tick(); self.reponse(0,255,0x12,0); self.init.tick(); self.reponse(1,255,0,0); self.reponse(2,0,0,1)
        self.assertEqual(self.init.etat,'confirmation_load'); self.assertFalse(self.init.pret)
        avant=len(self.tx); self.init.tick(); self.assertEqual(len(self.tx),avant)
        self.assertTrue(self.init.confirmer_load()); self.init.tick(); self.reponse(2,0,0); self.init.tick(); self.ir()
        self.assertTrue(self.init.pret); self.assertFalse(self.init.actif)
        self.assertEqual([(i,d[1] if len(d)>1 else d[0]) for i,d in self.tx],[(0x302,255),(0x120,3),(0x120,2),(0x100,2),(0x100,1),(0x110,3),(0x302,255)])

    def test_pas_de_mouvement_si_deja_reference(self):
        self.load(); self.assertTrue(self.init.confirmer_load()); self.init.tick(); self.reponse(2,0,0); self.init.tick(); self.ir(); self.assertTrue(self.init.pret)
        self.assertEqual([(i,d[1]) for i,d in self.tx if len(d)==3],[(0x120,3),(0x100,2),(0x110,3)])
    def test_heartbeat_absent(self):
        self.init.demarrer(); self.t=6; self.init.tick(); self.assertEqual(self.init.etat,'defaut'); self.assertEqual(self.tx,[])
    def test_rampe_occupee(self):
        self.init.demarrer(); self.hb(); self.init.tick(); self.ir(1); self.assertEqual(self.init.etat,'defaut'); self.assertEqual(len(self.tx),1)
    def test_verrou_occupe(self):
        with open(self.dossier/'depot_t11.lock','a+b') as f:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB); self.assertFalse(self.init.demarrer()); self.assertEqual(self.tx,[])
    def test_defaut_persistant(self):
        MemoireDefauts(self.dossier).signaler('T12','test'); self.assertFalse(self.init.demarrer()); self.assertEqual(self.tx,[])
    def test_refus_apres_mouvement(self):
        self.debut(); self.reponse(2,0,0); self.init.tick(); self.reponse(0,0,0x22); self.assertEqual(self.init.etat,'defaut'); self.assertEqual(self.tx[-1][0],1); self.assertTrue(MemoireDefauts(self.dossier).lire().blocage)
    def test_sequence_incorrecte_ignoree(self):
        self.debut(); self.init.recevoir(0x220,bytes(((self.tx[-1][1][0]+1)%255,2,1,0))); self.assertEqual(self.init.etat,'lecture_bras')
    def test_confirmation_sans_acceptation_refusee(self):
        self.debut(); self.reponse(2,0,0); self.init.tick(); self.reponse(2,1,0); self.assertEqual(self.init.etat,'defaut')
    def test_perte_heartbeat_pendant_mouvement(self):
        self.debut(); self.reponse(2,0,0); self.init.tick(); self.t=2; self.init.tick(); self.assertEqual(self.init.etat,'defaut'); self.assertEqual(self.tx[-1][0],1)
    def test_pas_de_reprise_auto_apres_perte_heartbeat(self):
        self.load(); self.init.confirmer_load(); self.init.tick(); self.reponse(2,0,0); self.init.tick(); self.ir(); self.t=2; self.init.tick(); self.hb(); self.init.tick(); self.assertFalse(self.init.pret)

if __name__=='__main__': unittest.main(verbosity=2)
