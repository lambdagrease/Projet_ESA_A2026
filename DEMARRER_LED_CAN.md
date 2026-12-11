# LED par CAN — intégration des trois STM32

## Répartition confirmée

Les trois cartes pilotent chacune la même chaîne de 15 LED sur SPI1.
Le mapping du pilote fourni est conservé : indices 0,2,4,6,8,10,12,14 = plafond;
indices 1,3,5,7,9,11,13 = places locales 1 à 7.

| Carte | Cible CAN | Places | Plafond | Réponse |
|---|---:|---|---|---|
| STM bas | 0 | Couleurs + clignotement | Toujours éteint | 0x350 |
| STM haut | 1 | Couleurs + clignotement | Blanc, R=V=B | 0x351 |
| STM borne | 2 | Toujours éteintes | Éclairage RGB; application en blanc | 0x352 |

SPI1 : PA5 vers CIN/horloge; PA7 vers DIN/données. GND commun.
Conserver le câblage d'alimentation et l'interface électrique du montage déjà validé.
Le SPI du haut et du bas utilise maintenant le diviseur 256 comme la borne.
Les fichiers .ioc sont ajustés aussi.

## Installer et tester

1. Extraire ce projet dans un nouveau dossier pour conserver la version initiale.
2. Importer les trois projets dans STM32CubeIDE (ou copier les fichiers modifiés
   dans les projets existants). Fermer l'ancien projet de même nom avant import.
3. Faire Refresh, puis Project > Clean et Build pour chacun. Vérifier que
   Core/Src/gestion_led.c est compilé et que Core/Inc/led_config.h est présent.
   Les anciens dossiers Debug/Release ne sont pas livrés : CubeIDE les régénère.
4. Programmer chaque STM avec SON projet : bas, haut, borne.
5. Copier le dossier rpi sur le Raspberry Pi. Utiliser le can0 déjà configuré
   pour le projet à 500 kbit/s. Aucun nouveau package Python pour le test CLI.
6. Pour les premiers essais, fermer l'application du parking : elle envoie ses
   propres consignes de plafond. Depuis le dossier rpi, lancer les commandes ci-dessous.

```bash
# Place 1 du bas : vert fixe
python3 test_led_can.py bas place --place 1 --rgb 0 255 0

# Place 1 du haut : rouge fixe
python3 test_led_can.py haut place --place 1 --rgb 255 0 0

# Place 5 du haut : bleu clignotant à 1 Hz
python3 test_led_can.py haut place --place 5 --rgb 0 0 255 --clignote

# Arrêter son clignotement en conservant le bleu
python3 test_led_can.py haut place --place 5 --rgb 0 0 255

# Plafonds blancs
python3 test_led_can.py haut plafond --blanc 100
python3 test_led_can.py borne plafond --blanc 100

# Éteindre une place et un plafond
python3 test_led_can.py bas place --place 1 --rgb 0 0 0
python3 test_led_can.py haut plafond --blanc 0
```

Le programme attend la réponse pendant 2 secondes et termine avec un code non nul
si elle manque, si la commande est refusée ou si le SPI échoue. Un OK confirme le
retour HAL du SPI, pas le câblage ni l'allumage physique. Vérifier visuellement.
La commande `--dry-run --sequence 1` affiche seulement la trame sans l'envoyer.

## Application Raspberry Pi

La liaison existante de luminosité est conservée. La méthode
`envoyer_eclairage_borne(pourcentage)` transmet désormais aux cibles 1 ET 2.
Le bas ne reçoit aucune consigne de plafond. Les consignes sont blanches.
Les ACK sont accessibles par le signal `led_etat_recu(sequence,cible,resultat)`.
L'envoi automatique de plafond conserve le comportement sans reprise automatique
sur absence d'ACK de l'application initiale; le script CLI vérifie les ACK.

Pour commander une place depuis un contrôleur existant :

```python
# transport est le RecepteurCAN déjà créé par main.py.
transport.envoyer_place(sequence=10, cible=0, place=3,
                       rouge=0, vert=255, bleu=0, clignotement=0)
```

Cette version fournit la commande CAN des places et le test manuel. Elle ne relie
pas automatiquement les réservations/IR aux couleurs : les indicateurs restent
éteints au démarrage jusqu'à une commande explicite. Cela permet de valider d'abord
le mapping physique sans afficher de faux états de disponibilité.

## Protocole

Trames standard de données, pas RTR ni CAN FD. Octets dans l'ordre ci-dessous.
La commande 0x130 de la borne reste compatible. 0x131 et les réponses 0x350/0x351
sont des ajouts de cette intégration, sans conflit trouvé dans le code applicatif
fourni. Aucun dossier docs/protocole n'était présent dans l'archive reçue.

| ID | DLC | Octets |
|---|---:|---|
| 0x130 | 5 | séquence, cible, rouge, vert, bleu |
| 0x131 | 7 | séquence, cible, place 1..7, rouge, vert, bleu, clignotement 0/1 |
| 0x350 + cible | 3 | séquence reçue, cible, résultat |

Résultat : 0 = refus (format/capacité), 1 = SPI terminé sans erreur HAL,
2 = erreur SPI. Trames trop courtes pour identifier la cible, trop longues ou
adressées à une autre cible : ignorées. Le plafond du haut refuse une couleur
non blanche. Une commande fixe enlève le clignotement précédent de cette place.

Exemples can-utils, à envoyer séparément en observant la réponse :

```bash
candump can0
# Dans un autre terminal :
cansend can0 131#01000100FF0000
# séquence 1, bas, place 1, vert, fixe -> 350#010001
cansend can0 130#0201646464
# séquence 2, haut, blanc 100 -> 351#020101
cansend can0 130#0302646464
# séquence 3, borne, blanc 100 -> 352#030201
```

Utiliser une séquence distincte par commande en vol et attendre sa réponse.
Ne pas envoyer des rafales : la file LED contient 15 commandes et le bus reste
partagé avec les moteurs. Compteurs de diagnostic au débogueur :
`led_rx_debordements`, `led_spi_erreurs`, `led_ack_expirees`.
Les ACK attendent une mailbox disponible pendant au plus 500 ms avant abandon.
Pas de déduplication : rejouer une consigne la réapplique.

## Organisation du code

- Chaque STM reçoit gestion_led.c/.h et led_config.h (mêmes algorithmes, capacités différentes).
- Bas : CAN_Bas_Dispatch transmet les commandes au module LED.
- Haut : la distribution existante de BrasCAN_HAL_Update transmet les commandes
  au module LED. Les arrêts et la gestion des moteurs existants sont conservés.
- Borne : le filtre accepte 0x130 et 0x131; le décodeur partagé remplace l'ancien
  traitement de plafond dans main.c.
- LED_CAN_Task tourne dans la boucle principale, jamais dans une interruption.
  Les couleurs/clignotements sont envoyés en une seule trame SPI de 68 octets.
- Les erreurs SPI sont signalées sans appeler Error_Handler ni arrêter la boucle.
  Le transfert reste synchrone avec un timeout de 5 ms; ce n'est pas du DMA.

## Vérifications effectuées

- Tests C avec HAL simulé pour bas, haut et borne : mapping SPI, isolation des
  fonctions, clignotement, validation, attente d'ACK et erreur SPI : réussis.
- Tests Python des encodeurs/décodeur : réussis.
- Vérification syntaxique C des fichiers modifiés avec les vrais en-têtes HAL
  de chaque projet : réussie. Vérification syntaxique Python : réussie.
- Le script historique tests/t10/run.sh n'a pas pu exécuter sa suite : fins de
  ligne Windows, puis chemin d'inclusion tca6416a.h manquant dans sa commande de
  compilation. Ce test historique n'est pas annoncé comme réussi.
- Pas de compilation ARM complète ni de flash/test physique : compilateur
  arm-none-eabi-gcc absent ici. Faire Build dans CubeIDE puis les essais ci-dessus.

Pour rejouer les tests LED sur une machine avec GCC et Python :

```bash
bash tests/t07/run.sh
```
