#ifndef ASCENSEUR_H
#define ASCENSEUR_H
#include "tca6416a.h"
#include "stepper_driver.h"

// Une fois au demarrage, avec le moteur deja initialise.
void Ascenseur_Init(StepperDriver *moteur, I2C_HandleTypeDef *bus);
// A chaque passage dans la boucle principale.
void Ascenseur_Update(void);
// Depuis la boucle principale. true = demande acceptee, y compris deja a destination.
bool Ascenseur_DemanderEtage(uint8_t etage);
const char *Ascenseur_Message(void);
bool Ascenseur_LireEtageConfirme(uint8_t *etage);
bool Ascenseur_DeplacementEnCours(void);
bool Ascenseur_OrigineRequise(void);
uint8_t Ascenseur_LirePosition(uint8_t *etage);
bool Ascenseur_Interrompre(void);
bool Ascenseur_MouvementCourt(bool monter);
#endif
