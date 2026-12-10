"""Interface CAN T09 - Rotation."""

ROTATION_CMD = 0x110
ROTATION_ETAT = 0x210

# Actions
STOP = 0
MOVE = 1
READ = 2
MANUAL_REFERENCE = 3
AUTO_REFERENCE = 4

# Resultats
REFUSED = 0
ACCEPTED = 1
COMPLETED = 2
INTERRUPTED = 3
FAULT = 4

# Positions
LOAD = 0
UNKNOWN_POSITION = 0xFF


def encoder_commande(
    sequence, action, position=UNKNOWN_POSITION
):
    if not 0 <= sequence <= 0xFE:
        raise ValueError("Sequence invalide")

    if action not in (
        STOP,
        MOVE,
        READ,
        MANUAL_REFERENCE,
        AUTO_REFERENCE
    ):
        raise ValueError("Action invalide")

    if action == MOVE:
        if not 0 <= position <= 7:
            raise ValueError("Position invalide")

    elif action == MANUAL_REFERENCE:
        position = LOAD

    else:
        position = UNKNOWN_POSITION

    return bytes((sequence, action, position))


def decoder_etat_rotation(data):
    if len(data) != 4:
        raise ValueError("Longueur de trame T09 invalide")

    sequence, result, position, fault = data

    if result not in (
        REFUSED,
        ACCEPTED,
        COMPLETED,
        INTERRUPTED,
        FAULT
    ):
        raise ValueError("Resultat invalide")

    if position not in (*range(8), UNKNOWN_POSITION):
        raise ValueError("Position invalide")

    return sequence, result, position, fault