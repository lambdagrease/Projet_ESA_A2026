"""T12 - Adaptateur CAN pour le controleur de retrait."""

import struct
import fcntl
from time import monotonic

from modules.controleur_retrait import ControleurRetrait
from modules.memoire_defauts import MemoireDefauts



TRAME = struct.Struct("=IB3x8s")

COMMANDES = {
    "verifier_bras_retracte": (0x120, 3, 0),
    "verifier_etage": (0x100, 2, 0),
    "verifier_orientation": (0x110, 2, 0xFF),

    "deployer": (0x120, 1, 0),
    "retracter": (0x120, 2, 0),

    "soulever": (0x100, 3, 0),
    "abaisser": (0x100, 4, 0),

    "aller_etage": (0x100, 1, None),
    "tourner": (0x110, 1, None)
}

RESULTATS = {
    0: "refuse",
    1: "accepte",
    2: "termine",
    3: "interrompu",
    4: "defaut"
}


class RetraitCAN:

    def __init__(self, bus, transactions, horloge=monotonic):
        self.bus = bus
        self.transactions = transactions
        self.horloge = horloge

        self.heartbeat = None
        self.etat_stm = None
        self.indice_ir = None

        # Etats IR des 14 places.
        # None signifie que la presence est inconnue.
        self.places_ir = [None] * 14
        self.compteurs_ir = [None] * 14
        self.derniere_mesure_ir = [None] * 14
        self.synchronisation_ir = False

        # Etat de la rampe de sortie.
        self.sortie_presente = None
        self.derniere_mesure_sortie = None
        self.compteur_sortie = None
        self.derniere_demande_sortie = None

        # Validations necessaires avant activation physique.
        self.sequence_mecanique_validee = False
        self.arbitrage_commun_valide = False
        self.verrou_mecanique = None

        self.ctrl = ControleurRetrait(
            envoyer=self.envoyer,
            confirmer_sortie=self.confirmer_sortie,
            arret_physique=self.arret_physique,
            horloge=horloge
        )

    def acquerir_verrou(self):
        """Reserve la mecanique avec le meme verrou que T11."""
        if self.verrou_mecanique is not None:
            return False

        chemin = (
            self.transactions.fichier.parent
            / "depot_t11.lock"
        )

        fichier = open(chemin, "a+b")

        try:
            fcntl.flock(
                fichier,
                fcntl.LOCK_EX | fcntl.LOCK_NB
            )

        except BlockingIOError:
            fichier.close()
            print("[T12] Mecanique deja reservee.")
            return False

        except OSError:
            fichier.close()
            raise

        etat_defaut = MemoireDefauts(self.transactions.fichier.parent).lire()
        if etat_defaut.blocage:
            fichier.close()
            print(f"[T12] {etat_defaut.message}")
            return False
        self.verrou_mecanique = fichier
        return True

    def liberer_verrou(self):
        """Libere le verrou mecanique commun."""
        if self.verrou_mecanique is not None:
            self.verrou_mecanique.close()
            self.verrou_mecanique = None


    def emettre(self, identifiant, data):

        if not 0 <= identifiant <= 0x7FF:
            raise ValueError("Identifiant CAN invalide")

        if len(data) > 8:
            raise ValueError("Trame trop longue")

        trame = TRAME.pack(
            identifiant,
            len(data),
            data
        )

        if self.bus.send(trame) != TRAME.size:
            raise OSError("Envoi CAN incomplet")

    def demander_synchronisation(self):
        self.emettre(0x080, b"\x01")

    def envoyer(self, cmd):

        identifiant, action, parametre = COMMANDES[
            cmd.action
        ]

        if parametre is None:
            parametre = cmd.cible

        donnees = bytes((
            cmd.numero,
            action,
            parametre
        ))

        print(
            f"[T12] TX {identifiant:03X} "
            f"{donnees.hex(' ')} "
            f"| {cmd.action}"
        )

        self.emettre(identifiant, donnees)

    def arret_physique(self):

        try:
            self.emettre(
                0x001,
                bytes((0, 3, 0))
            )
        finally:
            MemoireDefauts(self.transactions.fichier.parent).signaler(
                "T12", self.ctrl.erreur or "Arret physique demande"
            )

    def confirmer_sortie(self, numero):

        if not self.transactions.confirmer_sortie(numero):
            raise RuntimeError(
                "Impossible de cloturer la transaction"
            )

        self.liberer_verrou()

        print(f"[T12] Transaction {numero} terminee.")

    def heartbeat_valide(self):

        return (
            self.heartbeat is not None
            and self.horloge() - self.heartbeat < 1.5
            and self.etat_stm in (1, 2)
        )

    def actif(self):

        return self.ctrl.etat not in (
            "repos",
            "termine",
            "defaut"
        )

    def obtenir_etat_place(self, indice):

        if not 0 <= indice <= 13:
            raise ValueError("Indice IR invalide")

        return self.places_ir[indice]

    def mesure_ir_recente(self, indice, delai=2.0):

        instant = self.derniere_mesure_ir[indice]

        return (
            instant is not None
            and self.horloge() - instant < delai
        )

    def actualiser_place(self, indice, presence, compteur):

        if not 0 <= indice <= 13:
            return

        if presence not in (0, 1):

            self.invalider_ir()

            return

        if (
            compteur == self.compteurs_ir[indice]
            and self.places_ir[indice] == bool(presence)
        ):
            return

        ancien_etat = self.places_ir[indice]

        self.places_ir[indice] = bool(presence)
        self.compteurs_ir[indice] = compteur
        self.derniere_mesure_ir[indice] = self.horloge()

        if ancien_etat != bool(presence):

            etat = "OCCUPEE" if presence else "LIBRE"

            print(f"[T12] IR {indice:02d} : {etat}")

        if self.actif() and indice == self.indice_ir:

            self.ctrl.presence_ir_place(
                indice,
                bool(presence)
            )

    def invalider_ir(self):

        self.places_ir = [None] * 14
        self.compteurs_ir = [None] * 14
        self.derniere_mesure_ir = [None] * 14
        self.synchronisation_ir = False

        if self.actif():
            self.ctrl.arreter("Etats IR invalides")

    def demarrer(
        self,
        numero,
        etage,
        position,
        indice_ir,
        sortie_libre,
        place_occupee,
        mecanique_disponible
    ):

        if self.ctrl.etat not in ("repos", "termine"):
            return False

        if etage not in (1, 2):
            return False

        if not 1 <= position <= 7:
            return False

        if not 0 <= indice_ir <= 13:
            return False

        ligne = self.transactions.obtenir_transaction(
            numero
        )

        if ligne is None or ligne["etat"] != "PAYEE":
            return False

        if ligne["place"] != f"E{etage}.{position}":
            return False

        if not self.heartbeat_valide():

            print("[T12] Heartbeat invalide.")

            return False

        if self.etat_stm != 1:

            print("[T12] STM Haut indisponible.")

            return False

        if not self.synchronisation_ir:

            print("[T12] Synchronisation IR requise.")

            return False

        if not self.mesure_ir_recente(indice_ir):

            print("[T12] Mesure IR trop ancienne.")

            return False

        if self.places_ir[indice_ir] is not True:

            print("[T12] Vehicule non detecte.")

            return False

        if (
            self.sortie_presente is not False
            or self.derniere_mesure_sortie is None
            or self.horloge() - self.derniere_mesure_sortie >= 2.0
        ):

            print("[T12] Sortie occupee ou inconnue.")

            return False

        if not all((
            sortie_libre,
            place_occupee,
            mecanique_disponible
        )):
            return False

        if not self.sequence_mecanique_validee:

            print("[T12] Sequence mecanique non validee.")

            return False

        if not self.acquerir_verrou():
            print("[T12] Mecanique occupee.")
            return False

        try:
            if not self.transactions.commencer_retrait(numero):
                self.liberer_verrou()
                return False

        except Exception:
            self.liberer_verrou()
            raise

        self.indice_ir = indice_ir

        return self.ctrl.demarrer(
            transaction=numero,
            etage=etage,
            position=position,
            indice_ir=indice_ir,
            paiement_confirme=True,
            sortie_libre=True,
            place_occupee=True,
            mecanique_disponible=True
        )

    def recevoir(self, identifiant, data):

        # Arrets prioritaires.
        if 0x001 <= identifiant <= 0x004:

            if len(data) == 3 and self.actif():
                self.ctrl.arreter("Arret CAN recu")

            return

        # Defauts critiques.
        if 0x010 <= identifiant <= 0x013:

            if (
                len(data) == 4
                and data[2] == 2
                and self.actif()
            ):
                self.ctrl.arreter("Defaut CAN critique")

            return

        # Heartbeat STM Haut.
        if identifiant == 0x041:

            if len(data) != 2:
                return

            self.heartbeat = self.horloge()
            self.etat_stm = data[1]

            if self.actif() and self.etat_stm not in (1, 2):

                self.ctrl.arreter(
                    "STM Haut indisponible"
                )

            return

        self.mettre_a_jour()

        # Etat individuel IR, meme au repos.
        if identifiant == 0x300:

            if len(data) != 3:
                self.invalider_ir()
                return

            indice, presence, compteur = data

            self.actualiser_place(
                indice,
                presence,
                compteur
            )

            return

        # Etat global des 14 places, meme au repos.
        if identifiant == 0x301:

            if len(data) != 4 or data[3] != 1:

                self.invalider_ir()

                return

            compteur = data[2]
            self.synchronisation_ir = True
            self.compteurs_ir = [None] * 14

            for indice in range(14):

                presence = (
                    data[indice // 8] >> (indice % 8)
                ) & 1

                self.actualiser_place(
                    indice,
                    presence,
                    compteur
                )

            return

        # T06 : etat de la rampe, meme au repos.
        if identifiant == 0x310:
            if len(data) != 3 or data[0] != 0 or data[1] not in (0, 1):
                self.invalider_sortie()
                return
            _, presence, compteur = data
            if self.sortie_presente is None:
                # Attendre un etat complet valide avant de faire confiance aux evenements.
                return
            if compteur == self.compteur_sortie:
                if bool(presence) != self.sortie_presente:
                    self.invalider_sortie()
                return
            if self.compteur_sortie is None or compteur != (self.compteur_sortie + 1) % 256:
                self.invalider_sortie()
                return
            self.compteur_sortie = compteur
            self.presence_sortie(bool(presence))
            return

        if identifiant == 0x311:
            if len(data) != 3 or data[0] not in (0, 1) or data[2] != 1:
                self.invalider_sortie()
                return
            presence, compteur, _ = data
            self.compteur_sortie = compteur
            self.presence_sortie(bool(presence))
            return

        # Les reponses mecaniques ne sont traitees
        # que pendant un retrait.
        if not self.actif():
            return

        cmd = self.ctrl.commande

        if cmd is None:
            return

        identifiant_attendu = (
            COMMANDES[cmd.action][0] + 0x100
        )

        if identifiant != identifiant_attendu:
            return

        longueur_attendue = (
            5 if identifiant == 0x200 else 4
        )

        if len(data) != longueur_attendue:

            self.ctrl.arreter(
                "Longueur de reponse CAN invalide"
            )

            return

        sequence, resultat, position, erreur = data[:4]

        if sequence != cmd.numero:
            return

        print(
            f"[T12] RX {identifiant:03X} "
            f"{data.hex(' ')}"
        )

        if resultat not in RESULTATS or erreur != 0:

            self.ctrl.arreter(
                f"{cmd.action} : erreur CAN {erreur}"
            )

            return

        if resultat == 1:
            return

        if identifiant == 0x200 and resultat == 2:

            fiabilite = data[4]

            if fiabilite not in (1, 2):

                self.ctrl.arreter(
                    "Position elevation non fiable"
                )

                return

        self.ctrl.reponse(
            sequence,
            RESULTATS[resultat],
            position
        )

    def invalider_sortie(self):
        self.sortie_presente = None
        self.derniere_mesure_sortie = None
        self.compteur_sortie = None
        if self.actif():
            self.ctrl.arreter("Etat IR rampe invalide")

    def presence_sortie(self, present):

        if type(present) is not bool:
            raise ValueError("Presence IR invalide")

        ancien = self.sortie_presente
        self.sortie_presente = present
        self.derniere_mesure_sortie = self.horloge()

        if ancien != present:
            print(f"[T12] Rampe : {'OCCUPEE' if present else 'LIBRE'}")
        if self.actif() and ancien != present:
            self.ctrl.presence_ir_sortie(present)

    def mettre_a_jour(self):

        if self.actif() and not self.heartbeat_valide():

            self.ctrl.arreter("Heartbeat perdu")

            return

        now = self.horloge()
        if self.actif() and (self.derniere_mesure_sortie is None or
                            now - self.derniere_mesure_sortie >= 2.0):
            self.invalider_sortie()
            return
        if self.heartbeat_valide() and (self.derniere_demande_sortie is None or
                now - self.derniere_demande_sortie >= 0.5):
            self.derniere_demande_sortie = now
            try:
                self.emettre(0x302, b"\x02")
            except OSError:
                self.invalider_sortie()
                return
        self.ctrl.mettre_a_jour()

    def lire_trame(self, trame):

        if len(trame) != TRAME.size:
            return

        identifiant, longueur, data = TRAME.unpack(
            trame
        )

        if longueur > 8 or identifiant > 0x7FF:
            return

        self.recevoir(
            identifiant,
            data[:longueur]
        )