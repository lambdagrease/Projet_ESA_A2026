#ifndef GESTION_LED_H
#define GESTION_LED_H
#include "main.h"
/* Appels depuis la boucle principale uniquement. */
void initialiser_leds(void);
void regler_place(uint8_t place, uint8_t r, uint8_t v, uint8_t b);
void regler_eclairage(uint8_t r, uint8_t v, uint8_t b);
void regler_clignotement(uint8_t place, uint8_t actif);
void actualiser_clignotement(void);
void LED_CAN_Recevoir(uint16_t id, const uint8_t *data, uint8_t dlc);
void LED_CAN_Task(CAN_HandleTypeDef *bus);
#endif
