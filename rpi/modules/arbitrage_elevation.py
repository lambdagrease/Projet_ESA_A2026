"""Arbitrage commun aux déplacements et aux transferts utilisant le même transport."""
def reserver(transport, proprietaire):
    if getattr(transport, "_proprietaire_elevation", None) is not None:
        raise RuntimeError("Mouvement déjà en cours")
    transport._proprietaire_elevation = proprietaire


def liberer(transport, proprietaire):
    if getattr(transport, "_proprietaire_elevation", None) is proprietaire:
        transport._proprietaire_elevation = None


def sequence_suivante(transport):
    numero = getattr(transport, "_sequence_elevation", 0)
    transport._sequence_elevation = (numero + 1) % 255
    return numero
