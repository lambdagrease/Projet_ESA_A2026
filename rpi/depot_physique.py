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
        self.etat_stm = None
        self.compteur_heartbeat = 0
        self.prochain_heartbeat = 0
        self.etat_rpi = 0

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
        return (
            self.heartbeat is not None
            and not self.heartbeat_expire()
            and self.ctrl.etat != "defaut"
        )

    def emettre(self, ident, data):
        if self.bus.send(TRAME.pack(ident, len(data), data)) != TRAME.size:
            raise OSError("Trame incomplète")

    def envoyer(self, cmd):
        ident, action, param = COMMANDES[cmd.action]
        if not cmd.action.startswith("verifier"):
            self.mouvement = True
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

            if self.etat_stm not in (1, 2):
                raise RuntimeError(
                    f"STM Haut indisponible : état {self.etat_stm}"
                )

            if self.ctrl.etat == "repos" and self.etat_stm == 2:
                raise RuntimeError("STM Haut occupé")

        if ident == 0x301 and len(data) == 4:
            if data[3] != 1:
                if self.ctrl.etat == "repos":
                    self.ir_libre = False
                    return
                raise RuntimeError("État global IR invalide")
            presence = (data[self.indice // 8] >> (self.indice % 8)) & 1
            data = bytes((self.indice, presence, data[2]))
            ident = 0x300
        if ident == 0x300 and len(data) == 3 and data[0] == self.indice:
            if data[1] > 1:
                raise ValueError("Présence IR invalide")
            if data[2] == self.compteur_ir:
                return
            self.compteur_ir = data[2]
            if self.ctrl.etat == "repos":
                if data[1]:
                    raise RuntimeError("Place occupée")
                self.ir_libre = True
            else:
                self.ctrl.presence_ir(self.indice, bool(data[1]))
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
                self.ctrl.mettre_a_jour()

                if self.ctrl.etat == "defaut":
                    raise RuntimeError(self.ctrl.erreur)

                if self.heartbeat_expire():
                    raise RuntimeError("Heartbeat STM Haut perdu")

                self.envoyer_heartbeat()

                if self.ctrl.etat == "repos":
                    if time.monotonic() >= limite:
                        raise TimeoutError(
                            "Attente du heartbeat 041 et de la place libre 300/301"
                        )

                    if self.mecanique_disponible() and self.ir_libre:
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
                ident, taille, data = TRAME.unpack(trame)
                if taille <= 8:
                    self.recevoir(ident, data[:taille])
        finally:
            if self.mouvement and self.ctrl.etat != "termine":
                self.emettre(0x001, bytes((0, 3, 0)))
        print("Rangement confirmé et retour à l’origine terminé.")


def deposer_vehicule(transactions, numero, indice_ir=None, preparation=None, interface="can0"):
    """Appel bloquant à exécuter hors du fil graphique Qt."""
    if preparation is None:
        raise ValueError("Préparation du dépôt requise")
    with open(transactions.fichier.parent / "depot_t11.lock", "a+b") as verrou:
        fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as bus:
            bus.bind((interface,))
            DepotCAN(bus, transactions).executer(numero, indice_ir, preparation)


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
