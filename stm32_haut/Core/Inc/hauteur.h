#ifndef HAUTEUR_H
#define HAUTEUR_H

#include "stepper_driver.h"

/* Appels depuis la boucle principale. Le moteur deja initialise est reserve a cet axe. */
bool Hauteur_Init(StepperDriver *moteur, float impulsions_par_mm,
                  float course_mm, float vitesse_max_mm_s, int sens_montee);
/* A appeler a l'arret, a une position physiquement connue. */
bool Hauteur_Referencer(float position_mm);
/* Cible absolue depuis le zero, vitesse positive. Retour immediat. */
bool Hauteur_AllerA(float cible_mm, float vitesse_mm_s);
bool Hauteur_DeplacerPas(int32_t delta, float vitesse_mm_s);
void Hauteur_Update(void);
bool Hauteur_EnMouvement(void);
/* Interrompt le mouvement et invalide la reference. */
void Hauteur_Arreter(void);

#endif
