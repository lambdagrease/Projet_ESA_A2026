#ifndef IR_RAMPE_H
#define IR_RAMPE_H

#include "stm32f4xx_hal.h"
#include "bras_can.h"

/* T06 : capteur de rampe, MikroBus 2, PWM7 et GPIO7. */
void IR_Rampe_Init(void);
void IR_Rampe_Update(uint32_t now);
void IR_Rampe_Recevoir(const BrasCANTrame *trame);
bool IR_Rampe_TxLire(BrasCANTrame *trame);
void IR_Rampe_TxRetirer(void);

/* Variables observables dans le debugger. */
extern volatile uint8_t ir_rampe_raw;
extern volatile uint8_t ir_rampe_presence;
extern volatile uint8_t ir_rampe_valide;
extern volatile uint32_t ir_rampe_lectures;
extern volatile uint32_t ir_rampe_erreurs;

#endif

