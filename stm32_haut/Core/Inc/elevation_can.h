#ifndef ELEVATION_CAN_H
#define ELEVATION_CAN_H
#include "bras_can.h"
#include "ascenseur.h"
void ElevationCAN_Init(StepperDriver *moteur, I2C_HandleTypeDef *bus);
bool ElevationCAN_Active(void);
void ElevationCAN_Recevoir(const BrasCANTrame *t, bool autorise);
void ElevationCAN_Update(void);
void BrasCAN_PublierElevation(const uint8_t data[5]);
void ElevationCAN_Orientation(const BrasCANTrame *t, uint32_t now);
#endif
