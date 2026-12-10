#ifndef IR_CONFIG_H
#define IR_CONFIG_H

#define IR_NB_CAPTEURS          15u
#define IR_NB_BALAYAGE          15u
#define IR_INDICE_RAMPE         14u

#define IR_CIBLE                1u
#define IR_ID_CHANGEMENT        0x300u

/* 1 : acquisition sans transmission CAN.
 * 0 : fonctionnement normal. */
#define IR_MODE_TEST            0

#define IR_PRESENCE_NIVEAU_HAUT 1

#define IR_INTERVALLE_MS        4u
#define IR_TIMEOUT_LECTURE_MS   15u
#define IR_NB_CONFIRMATIONS     3u
#define IR_AGE_MAX_MS           120u
#define IR_INSTABILITE_MAX_MS   200u
#define IR_REESSAI_INIT_MS      100u
#define IR_PERIODE_CAN_MS       60000u
#define IR_STABILISATION_MS     2u

#endif
