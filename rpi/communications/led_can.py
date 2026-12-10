"""Commandes LED : cibles 0=bas, 1=haut, 2=borne."""
ECLAIRAGE_CMD = 0x130
PLACE_CMD = 0x131

def _octet(valeur):
    if type(valeur) is not int or not 0 <= valeur <= 255:
        raise ValueError("Valeur attendue : entier de 0 à 255.")
    return valeur

def encoder_eclairage(sequence, cible, rouge, vert, bleu):
    if cible not in (1, 2):
        raise ValueError("Plafond disponible sur haut (1) ou borne (2).")
    if cible == 1 and not rouge == vert == bleu:
        raise ValueError("Le plafond du haut doit rester blanc (R=V=B).")
    return bytes(map(_octet, (sequence, cible, rouge, vert, bleu)))

def encoder_place(sequence, cible, place, rouge, vert, bleu, clignotement=0):
    if cible not in (0, 1) or type(place) is not int or not 1 <= place <= 7:
        raise ValueError("Places 1..7 sur bas (0) ou haut (1).")
    if type(clignotement) is not int or clignotement not in (0, 1):
        raise ValueError("Clignotement : 0 ou 1.")
    return bytes(map(_octet, (sequence, cible, place, rouge, vert, bleu, clignotement)))

def decoder_reponse(identifiant, donnees):
    if (identifiant not in (0x350, 0x351, 0x352) or len(donnees) != 3
            or donnees[1] != identifiant - 0x350 or donnees[2] not in (0, 1, 2)):
        raise ValueError("Réponse LED invalide.")
    return tuple(donnees)  # sequence, cible, resultat (0 refuse, 1 SPI OK, 2 SPI erreur)
