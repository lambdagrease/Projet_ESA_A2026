#ifndef ROTATION_CAN_H
#define ROTATION_CAN_H

#include "bras_can.h"
#include "rotation.h"

/* CAN identifiers */
#define ROTATION_CAN_COMMAND_ID  0x110U
#define ROTATION_CAN_RESPONSE_ID 0x210U

typedef enum {
    ROTATION_CAN_STOP = 0,
    ROTATION_CAN_MOVE = 1,
    ROTATION_CAN_READ = 2,
    ROTATION_CAN_MANUAL_REFERENCE = 3,
    ROTATION_CAN_AUTO_REFERENCE = 4
} RotationCANAction;

typedef enum {
    ROTATION_CAN_REFUSED = 0,
    ROTATION_CAN_ACCEPTED = 1,
    ROTATION_CAN_COMPLETED = 2,
    ROTATION_CAN_INTERRUPTED = 3,
    ROTATION_CAN_FAULT = 4
} RotationCANResult;

void RotationCAN_Init(void);

void RotationCAN_Receive(const BrasCANTrame *frame,
                         bool authorized);

void RotationCAN_Update(void);

bool RotationCAN_Active(void);

void BrasCAN_PublierRotation(const uint8_t data[4]);

#endif
