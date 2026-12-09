#ifndef ROTATION_H
#define ROTATION_H

#include "stepper_driver.h"
#include <stdint.h>
#include <stdbool.h>

#define ROTATION_UNKNOWN_POSITION 0xFF

typedef enum {
    ROTATION_IDLE, ROTATION_MOVING, ROTATION_COMPLETED,
    ROTATION_INTERRUPTED, ROTATION_FAULT
} RotationState;

typedef enum {
    ROTATION_REFERENCE_UNKNOWN, ROTATION_REFERENCE_MANUAL,
    ROTATION_REFERENCE_SENSOR
} RotationReference;

typedef enum {
    ROTATION_NO_FAULT, ROTATION_DRIVER_FAULT, ROTATION_ARM_FAULT
} RotationFault;

void Rotation_Init(void);
void Rotation_Update(void);
bool Rotation_MoveTo(uint8_t position);
bool Rotation_ConfirmManualReference(void);
bool Rotation_Home(void);
void Rotation_Stop(void);
void Rotation_SetArmRetracted(bool retracted);
RotationState Rotation_GetState(void);
RotationReference Rotation_GetReference(void);
RotationFault Rotation_GetFault(void);
uint8_t Rotation_GetPosition(void);
int32_t Rotation_GetStepPosition(void);
void Rotation_PulseFinishedIRQ(TIM_HandleTypeDef *htim);
bool Rotation_ReturnToLoad(void);

#endif
