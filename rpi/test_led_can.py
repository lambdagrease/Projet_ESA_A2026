"""Test manuel sans commande moteur. Linux SocketCAN, sans python-can ni Qt."""
import argparse
import secrets
import socket
import struct
import time
from communications.led_can import encoder_eclairage, encoder_place, decoder_reponse

TRAME = struct.Struct("=IB3x8s")
CIBLES = {"bas": 0, "haut": 1, "borne": 2}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cible", choices=CIBLES)
    p.add_argument("fonction", choices=("place", "plafond"))
    p.add_argument("--place", type=int, default=1)
    p.add_argument("--rgb", nargs=3, type=int, default=[0, 255, 0])
    p.add_argument("--blanc", type=int, help="Intensité blanche de 0 à 255")
    p.add_argument("--clignote", action="store_true")
    p.add_argument("--interface", default="can0")
    p.add_argument("--sequence", type=int, default=None)
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    cible = CIBLES[a.cible]
    sequence = secrets.randbelow(256) if a.sequence is None else a.sequence
    rgb = [a.blanc] * 3 if a.blanc is not None else a.rgb
    try:
        if a.fonction == "plafond":
            identifiant = 0x130
            data = encoder_eclairage(sequence, cible, *rgb)
        else:
            identifiant = 0x131
            data = encoder_place(sequence, cible, a.place, *rgb, int(a.clignote))
    except ValueError as exc:
        p.error(str(exc))
    print(f"CAN {identifiant:03X}#{data.hex().upper()}")
    if a.dry_run:
        return 0
    try:
        with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as bus:
            bus.bind((a.interface,))
            bus.send(TRAME.pack(identifiant, len(data), data))
            limite = time.monotonic() + 2
            while time.monotonic() < limite:
                bus.settimeout(max(0.001, limite - time.monotonic()))
                brut = bus.recv(TRAME.size)
                if len(brut) != TRAME.size:
                    continue
                ident, n, d = TRAME.unpack(brut)
                if ident != 0x350 + cible:
                    continue
                try:
                    seq, _, resultat = decoder_reponse(ident, d[:n])
                except ValueError:
                    continue
                if seq != sequence:
                    continue
                print({0: "REFUS : commande non prise en charge.",
                       1: "OK : transmission SPI effectuée; vérifier les LED visuellement.",
                       2: "ERREUR SPI : vérifier le STM32."}[resultat])
                return 0 if resultat == 1 else 1
    except (OSError, AttributeError) as exc:
        print(f"Échec ou absence de réponse CAN : {exc}")
        return 1
    print("Aucune réponse LED en 2 secondes.")
    return 1

if __name__ == "__main__":
    raise SystemExit(main())
