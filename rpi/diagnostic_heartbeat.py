import socket
import time

from depot_physique import DepotCAN


with socket.socket(
    socket.AF_CAN,
    socket.SOCK_RAW,
    socket.CAN_RAW
) as bus:

    bus.bind(("can0",))

    depot = DepotCAN(bus, None)

    print("Diagnostic heartbeat RPi actif")

    try:
        while True:
            depot.envoyer_heartbeat()
            time.sleep(0.05)

    except KeyboardInterrupt:
        print("Diagnostic terminé.")