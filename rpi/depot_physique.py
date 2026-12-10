"""T11 sur SocketCAN. Le service de heartbeat existant reste propriétaire de 0x040."""
import argparse
import fcntl
import os
import re
import secrets
import socket
import struct
import time
from modules.controleur_depot import ControleurDepot, Preparation
from modules.gestion_transactions import GestionTransactions

TRAME = struct.Struct("=IB3x8s")
COMMANDES = {
    "verifier_bras_retracte": (0x120, 3, 0),
    "verifier_etage": (0x100, 2, 0),
    "verifier_orientation": (0x110, 2, 255),
    "deployer": (0x120, 1, 0),
    "retracter": (0x120, 2, 0),
    "soulever": (0x100, 3, 0),
    "abaisser": (0x100, 4, 0),
    "aller_etage": (0x100, 1, None),
    "tourner": (0x110, 1, None),
}


def destination(place, indice_ir=None):
    resultat = re.fullmatch(r"E([12])\.([1-7])", place)
    if not resultat:
        raise ValueError("Place invalide, attendu E1.1 à E2.7")
    etage, position = map(int, resultat.groups())
    if indice_ir is None:
        indice_ir = (etage - 1) * 7 + position - 1
    if type(indice_ir) is not int or not 0 <= indice_ir <= 13:
        raise ValueError("Indice IR invalide")
    return etage, position, indice_ir


class DepotCAN:
    def __init__(self, bus, transactions):
        self.bus = bus
        self.transactions = transactions
        self.ctrl = ControleurDepot(self.envoyer, self.facturer, physique=True)
        self.ctrl.numero = secrets.randbelow(255)
        self.heartbeat = None
        self.ir_libre = False
        self.mouvement = False
        self.compteur_ir = None
        self.etat_places = None
        self.derniere_mesure_ir = None
        self.prochaine_lecture_ir = 0
        self.etat_stm = None
        self.compteur_heartbeat = 0
        self.prochain_heartbeat = 0
        self.etat_rpi = 0
        self.rampe = None
        self.annulation = lambda: False
        self.progression = lambda message: None

    def heartbeat_expire(self):
        return (
            self.heartbeat is not None
            and time.monotonic() - self.heartbeat >= 1.5
        )
    
    def envoyer_heartbeat(self):
        maintenant = time.monotonic()

        if self.ctrl.etat == "defaut":
            return

        if self.heartbeat_expire():
            return

        if maintenant < self.prochain_heartbeat:
            return

        self.emettre(
            0x040,
            bytes((self.compteur_heartbeat, 0))
        )

        self.compteur_heartbeat = (
            self.compteur_heartbeat + 1
        ) % 256

        self.prochain_heartbeat = maintenant + 0.5

    def communication_valide(self):
        return (
            self.heartbeat is not None
            and not self.heartbeat_expire()
        )
    def mecanique_disponible(self):
        return (
            self.communication_valide()
            and self.etat_stm == 1
            and self.ctrl.etat != "defaut"
        )

    def supervision_valide(self):
        return self.communication_valide() and self.ctrl.etat != "defaut"

    def emettre(self, ident, data):
        if not 0 <= ident <= 0x7FF or len(data) > 8:
            raise ValueError("Trame CAN standard invalide")
        if self.bus.send(TRAME.pack(ident, len(data), data)) != TRAME.size:
            raise OSError("Trame incomplète")

    def verifier_annulation(self):
        if self.annulation():
            raise RuntimeError("Arrêt demandé par l'opérateur T11")

    def rampe_occupee_recente(self):
        return (self.rampe is not None and self.rampe[0] is True
                and time.monotonic() - self.rampe[2] < 2.0)

    def conditions_depart(self):
        return (self.mecanique_disponible() and self.ir_recente()
                and self.etat_places is not None and not self.etat_places[self.indice]
                and self.rampe_occupee_recente())

    def recevoir_rampe(self, ident, data):
        if ident == 0x310:
            # Une transition invalide la photographie complète jusqu'à sa relecture.
            if (len(data) != 3 or data[0] != 0 or data[1] not in (0, 1)
                    or self.rampe is None or data[2] != self.rampe[1]
                    or bool(data[1]) != self.rampe[0]):
                self.rampe = None
            return
        if len(data) != 3 or data[0] not in (0, 1) or data[2] != 1:
            self.rampe = None
            return
        present, compteur, _ = data
        if (self.rampe is not None and self.rampe[1] == compteur
                and self.rampe[0] != bool(present)):
            self.rampe = None
            raise RuntimeError("États de rampe contradictoires")
        self.rampe = (bool(present), compteur, time.monotonic())

    def envoyer(self, cmd):
        self.verifier_annulation()
        ident, action, param = COMMANDES[cmd.action]
        if not cmd.action.startswith("verifier"):
            if not self.mouvement and not self.conditions_depart():
                raise RuntimeError("Conditions physiques de départ perdues avant le premier mouvement")
            self.mouvement = True
        self.progression(f"T11 : {cmd.action}" + (f" ({cmd.cible})" if cmd.cible is not None else ""))
        print(cmd.numero, cmd.action, cmd.cible, flush=True)
        self.emettre(ident, bytes((cmd.numero, action, cmd.cible if param is None else param)))

    def facturer(self, numero):
        if not self.transactions.confirmer_rangement(numero, time.time()):
            raise ValueError("Transaction déjà traitée ou introuvable")

    def recevoir(self, ident, data):
        if (1 <= ident <= 4 and len(data) == 3) or (
                0x10 <= ident <= 0x13 and len(data) == 4 and data[2] == 2):
            raise RuntimeError("Arrêt ou défaut reçu")
        
        if ident == 0x041 and len(data) == 2:

            self.etat_stm = data[1]
            self.heartbeat = time.monotonic()

            if self.etat_stm == 0 and self.ctrl.etat == "repos":
                return  # Communication presente, mecanique non autorisee.

            if self.etat_stm not in (1, 2):
                raise RuntimeError(
                    f"STM Haut indisponible : état {self.etat_stm}"
                )

            if self.ctrl.etat == "repos" and self.etat_stm == 2:
                raise RuntimeError("STM Haut occupé")

        if ident in (0x310, 0x311):
            self.recevoir_rampe(ident, data)
            return
        if ident in (0x300, 0x301):
            self.recevoir_ir(ident, data)
            return
        cmd = self.ctrl.commande
        if not cmd or ident != COMMANDES[cmd.action][0] + 0x100:
            return
        if len(data) != (5 if ident == 0x200 else 4) or data[0] != cmd.numero:
            return
        _, resultat, position, erreur = data[:4]
        if erreur or resultat not in (1, 2):
            raise RuntimeError(f"{cmd.action} refus ou défaut {data.hex(' ')}")
        if resultat == 1:
            return
        if ident == 0x200:
            cible = cmd.cible
            if cmd.action in ("soulever", "abaisser"):
                cible = 0 if cmd.action == "soulever" else self.etage
            if position != cible or data[4] not in (1, 2):
                raise RuntimeError("Étage ou fiabilité incorrecte")
        self.ctrl.reponse(cmd.numero, "termine", position)

    def invalider_ir(self, motif):
        self.ir_libre = False
        self.etat_places = None
        self.compteur_ir = None
        self.derniere_mesure_ir = None
        if self.ctrl.etat not in ("repos", "termine"):
            self.ctrl.arreter(motif)
            raise RuntimeError(motif)

    def ir_recente(self):
        return (self.derniere_mesure_ir is not None and
                time.monotonic() - self.derniere_mesure_ir < 2.0)

    def recevoir_ir(self, ident, data):
        # 0x301 est un instantane complet, 0x300 un evenement du groupe.
        # Le compteur est commun aux 14 places, pas a chaque indice.
        if ident == 0x301:
            if len(data) != 4 or data[3] != 1 or data[1] & 0xC0:
                self.invalider_ir("Etat global IR invalide")
                return
            nouveau = [bool(data[i // 8] & (1 << (i % 8))) for i in range(14)]
            compteur = data[2]
            if (self.etat_places is not None and compteur == self.compteur_ir
                    and nouveau != self.etat_places):
                self.invalider_ir("Etats IR contradictoires pour un meme compteur")
                return
            if (self.etat_places is not None and compteur != self.compteur_ir
                    and self.ctrl.etat not in ("repos", "termine")):
                self.invalider_ir("Instantane IR apres perte d'evenement")
                return
            self.etat_places = nouveau
            self.compteur_ir = compteur
            self.derniere_mesure_ir = time.monotonic()
        else:
            if len(data) != 3 or data[0] >= 14 or data[1] not in (0, 1):
                self.invalider_ir("Evenement IR invalide")
                return
            indice, presence, compteur = data
            if self.etat_places is None:
                return  # attendre un etat complet valide
            presence = bool(presence)
            if compteur == self.compteur_ir:
                if self.etat_places[indice] != presence:
                    self.invalider_ir("Evenements IR contradictoires")
                return
            if compteur != (self.compteur_ir + 1) % 256:
                self.invalider_ir("Perte de sequence IR")
                return
            self.compteur_ir = compteur
            self.etat_places[indice] = presence
        present = self.etat_places[self.indice]
        if self.ctrl.etat == "repos":
            self.ir_libre = not present
            if present:
                raise RuntimeError("Place occupee")
        else:
            self.ctrl.presence_ir(self.indice, present)

    def executer(self, numero, indice, preparation):
        ligne = self.transactions.obtenir_transaction(numero)
        if not ligne or ligne["etat"] != "CREEE":
            raise ValueError("Billet T04 en attente de rangement requis")
        self.etage, position, self.indice = destination(ligne["place"], indice)
        self.bus.settimeout(0.05)
        limite = time.monotonic() + 5
        self.emettre(0x080, b"\x01")
        try:
            while self.ctrl.etat != "termine":
                self.verifier_annulation()
                self.ctrl.mettre_a_jour()

                if self.ctrl.etat == "defaut":
                    raise RuntimeError(self.ctrl.erreur)

                if self.heartbeat_expire():
                    raise RuntimeError("Heartbeat STM Haut perdu")

                # Aucun 0x040 ici : le proprietaire supervise du heartbeat
                # est externe, selon le contrat historique de ce module.
                # Le diagnostic a etat 00 ne doit jamais concurrencer ce service.
                maintenant = time.monotonic()
                if maintenant >= self.prochaine_lecture_ir:
                    self.emettre(0x302, b"\xff")
                    self.prochaine_lecture_ir = maintenant + 0.5
                if self.ctrl.etat != "repos" and not self.ir_recente():
                    raise RuntimeError("Etat complet IR trop ancien")

                if self.ctrl.etat == "repos":
                    if time.monotonic() >= limite:
                        raise TimeoutError(
                            f"Conditions T11 non satisfaites : STM={self.etat_stm}, "
                            f"communication={self.communication_valide()}, "
                            f"place_libre={self.ir_libre}, IR_recent={self.ir_recente()}, "
                            f"rampe_occupee_recente={self.rampe_occupee_recente()}"
                        )

                    if self.conditions_depart():
                        if not self.ctrl.demarrer(
                            numero,
                            self.etage,
                            position,
                            self.indice,
                            preparation
                        ):
                            raise TimeoutError(
                                f"Conditions T11 non satisfaites : "
                                f"communication={self.communication_valide()}, "
                                f"etat_stm={self.etat_stm}, "
                                f"place_libre={self.ir_libre}"
                            )

                        continue
                try:
                    trame = self.bus.recv(TRAME.size)
                except socket.timeout:
                    continue
                self.verifier_annulation()
                if len(trame) != TRAME.size:
                    raise RuntimeError("Trame SocketCAN de taille invalide")
                ident, taille, data = TRAME.unpack(trame)
                if ident <= 0x7FF and taille <= 8:
                    self.recevoir(ident, data[:taille])
        except (Exception, KeyboardInterrupt) as erreur:
            self.ctrl.arreter(str(erreur) or "Interruption utilisateur")
            raise
        finally:
            if self.mouvement and self.ctrl.etat != "termine":
                try:
                    self.emettre(0x001, bytes((0, 3, 0)))
                except OSError as erreur:
                    print(f"[T11] Envoi arret impossible : {erreur}", flush=True)
        print("Rangement confirmé et retour à l’origine terminé.")


from modules.memoire_defauts import MemoireDefauts


def deposer_vehicule(transactions, numero, indice_ir=None, preparation=None, interface="can0",
                     *, annulation=None, progression=None):
    """Appel bloquant à exécuter hors du fil graphique Qt."""
    if preparation is None:
        raise ValueError("Préparation du dépôt requise")
    with open(transactions.fichier.parent / "depot_t11.lock", "a+b") as verrou:
        fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
        memoire = MemoireDefauts(transactions.fichier.parent)
        etat_defaut = memoire.lire()
        if etat_defaut.blocage:
            raise RuntimeError(etat_defaut.message)
        try:
            with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as bus:
                bus.bind((interface,))
                depot = DepotCAN(bus, transactions)
                if annulation is not None:
                    depot.annulation = annulation
                if progression is not None:
                    depot.progression = progression
                depot.executer(numero, indice_ir, preparation)
        except (Exception, KeyboardInterrupt) as erreur:
            # Conservateur : toute exception apres acquisition est memorisee.
            memoire.signaler("T11", str(erreur) or type(erreur).__name__)
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Dépôt réel T11 pour un billet existant")
    parser.add_argument("billet", type=int)
    parser.add_argument("--ir", type=int, choices=range(14), help="Indice manuel si le câblage diffère")
    args = parser.parse_args()
    transactions = GestionTransactions(25, os.getenv("FICHIER_TRANSACTIONS") or None)
    ligne = transactions.obtenir_transaction(args.billet)
    if not ligne or ligne["etat"] != "CREEE":
        parser.error("Billet en attente de rangement requis")
    try:
        _, _, indice = destination(ligne["place"], args.ir)
    except ValueError as erreur:
        parser.error(str(erreur))
    print(f"Billet {args.billet}, place {ligne['place']}, IR {indice}")
    print("Confirmer la réservation, l’entrée détectée, le dépôt autorisé, la voiture sur la rampe,")
    print("la mécanique disponible et la correspondance entre la place et le capteur.")
    if input("Écrire DEPOSER pour lancer le cycle physique : ") == "DEPOSER":
        try:
            deposer_vehicule(transactions, args.billet, args.ir,
                             Preparation(True, True, True, True, True),
                             os.getenv("INTERFACE_CAN", "can0"))
        except (OSError, RuntimeError, ValueError, KeyboardInterrupt) as erreur:
            raise SystemExit(f"Dépôt interrompu : {erreur or 'arrêt utilisateur'}")
