"""Diagnostic T11 en lecture seule : aucune trame CAN n'est envoyee."""
import argparse
import socket
import struct
import time
from collections import Counter

TRAME = struct.Struct('=IB3x8s')
IDS = (0x040, 0x041, 0x200, 0x210, 0x220, 0x300, 0x301, 0x310, 0x311)


def decrire(ident, d):
    if ident in (0x040, 0x041) and len(d) == 2:
        return f'compteur={d[0]:02X} etat={d[1]:02X}'
    if ident == 0x301 and len(d) == 4:
        if d[3] != 1:
            return 'Places : mesure INVALIDE'
        occupees = [f'E{i//7+1}.{i%7+1}' for i in range(14)
                    if d[i//8] & (1 << (i%8))]
        return 'Places occupees : ' + (', '.join(occupees) or 'aucune')
    if ident == 0x311 and len(d) == 3:
        if d[2] != 1 or d[0] not in (0, 1):
            return 'Rampe : mesure INVALIDE'
        return f'Rampe : {"occupee" if d[0] else "libre"}, compteur={d[1]:02X}'
    if ident in (0x200, 0x210, 0x220) and len(d) == (5 if ident == 0x200 else 4):
        return f'resultat={d[1]:02X} position={d[2]:02X} defaut={d[3]:02X}' + (f' fiabilite={d[4]:02X}' if ident == 0x200 else '')
    return ''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--interface', default='can0')
    parser.add_argument('--duree', type=float, default=10)
    args = parser.parse_args()
    if args.duree <= 0:
        parser.error('Duree positive requise')
    compte = Counter()
    derniers = {}
    anomalies = Counter()
    with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as bus:
        bus.bind((args.interface,))
        bus.settimeout(0.2)
        debut = time.monotonic()
        print('Ecoute passive uniquement; aucune commande envoyee.', flush=True)
        while time.monotonic() - debut < args.duree:
            try:
                brut = bus.recv(TRAME.size)
            except socket.timeout:
                continue
            if len(brut) != TRAME.size:
                continue
            ident, dlc, data = TRAME.unpack(brut)
            if ident not in IDS or dlc > 8:
                continue
            d = data[:dlc]
            compte[ident] += 1
            now = time.monotonic()
            if ident in (0x040, 0x041) and len(d) == 2:
                if ident in derniers:
                    ancien, instant = derniers[ident]
                    if d[0] != (ancien[0] + 1) % 256:
                        anomalies[ident] += 1
                        print(f'ATTENTION {ident:03X}: discontinuite compteur; perte, reset ou sources multiples possibles', flush=True)
                    if now - instant >= 1.5:
                        print(f'ATTENTION {ident:03X}: intervalle >= 1,5 s', flush=True)
            derniers[ident] = (d, now)
            print(f'{now-debut:6.3f} {ident:03X} [{dlc}] {d.hex(" ")} | {decrire(ident, d)}', flush=True)
    print('\n--- Resume de la capture ---')
    for ident in IDS:
        print(f'{ident:03X}: {compte[ident]} trame(s)' + (f', {anomalies[ident]} discontinuite(s)' if ident in (0x040, 0x041) else ''))
    print('Absence de trame dans cette capture != preuve de panne; certains etats sont emis sur demande.')
    print('Aucune autorisation de mouvement ni validation mecanique fournie par ce diagnostic.')


if __name__ == '__main__':
    main()
