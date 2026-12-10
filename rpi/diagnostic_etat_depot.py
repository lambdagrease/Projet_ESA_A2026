"""Écoute passive SocketCAN : aucune trame émise."""
import argparse
import socket
import struct
from modules.etat_depot import EtatDepot

TRAME = struct.Struct('=IB3x8s')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--interface', default='can0')
    parser.add_argument('--place', default='E1.3')
    args = parser.parse_args()
    etat = EtatDepot()
    precedent = None
    with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as bus:
        bus.bind((args.interface,))
        bus.settimeout(0.25)
        while True:
            try:
                trame = bus.recv(TRAME.size)
            except socket.timeout:
                trame = None
            if trame is not None and len(trame) == TRAME.size:
                ident, taille, data = TRAME.unpack(trame)
                if ident <= 0x7FF and taille <= 8:
                    etat.recevoir(ident, data[:taille])
            bilan = etat.bilan(args.place)
            if bilan != precedent:
                print(bilan, flush=True)
                precedent = bilan


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
