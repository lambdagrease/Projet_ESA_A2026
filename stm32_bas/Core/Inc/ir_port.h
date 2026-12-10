#ifndef IR_PORT_H
#define IR_PORT_H
#include <stdbool.h>
#include <stdint.h>

typedef enum { IR_LECTURE_ATTENTE, IR_LECTURE_OK, IR_LECTURE_ERREUR } IR_Lecture;
typedef enum { IR_DEFAUT_MATERIEL, IR_DEFAUT_LECTURE, IR_DEFAUT_FILE_CAN } IR_Defaut;

uint32_t IR_Port_Millis(void);
/* Demarrer le PWM 38 kHz / 50 % et preparer les entrees. Non bloquant. */
bool IR_Port_Init(void);
/* Selection TMUX/TCA ou entree directe. Retour false si echec. */
bool IR_Port_LancerLecture(uint8_t indice);
/* Attendre la selection/stabilisation sans boucle ni HAL_Delay. */
IR_Lecture IR_Port_ConsulterLecture(bool *niveauHaut);
void IR_Port_AnnulerLecture(void);
/* true seulement si la trame a ete acceptee par la couche CAN commune. */
bool IR_Port_EnvoyerCAN(uint16_t id, uint8_t dlc, const uint8_t *data);
/* Relier ces categories locales aux codes officiels de defaut communs. */
void IR_Port_SignalerDefaut(IR_Defaut defaut, uint8_t indice, bool actif);
/* Points de raccordement a la couche commune (a implementer hors T06). */
bool IR_CAN_CommunEnvoyer(uint16_t id, uint8_t dlc, const uint8_t *data);
void IR_DefautCommun(IR_Defaut defaut, uint8_t indice, bool actif);
/* Variables de diagnostic accessibles dans le debogueur. */
extern volatile uint8_t ir_raw[15], ir_raw_valid[15];
extern volatile uint32_t ir_read_count, ir_i2c_errors;
#endif
