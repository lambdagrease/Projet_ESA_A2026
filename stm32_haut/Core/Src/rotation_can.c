#include "rotation_can.h"
#include "elevation_can.h"
#include "bras_can_hal.h"

static bool pending;
static uint8_t activeSequence;
static uint8_t activeTarget;

/* Publish a T09 response. */
static void Publish(uint8_t sequence, uint8_t result)
{
    uint8_t data[4] = {
        sequence,
        result,
        Rotation_GetPosition(),
        (uint8_t)Rotation_GetFault()
    };

    BrasCAN_PublierRotation(data);
}

/* Check the mechanical interlocks. */
static bool MovementAllowed(void)
{
    return BrasCAN_HAL_EstSain() &&
           !BrasCAN_EstVerrouille() &&
           !ElevationCAN_Active() &&
           Bras_ObtenirPosition() == BRAS_RETRACTE_ESTIME &&
           Bras_ObtenirDefaut() == 0;
}

void RotationCAN_Init(void)
{
    pending = false;
    activeSequence = 0;
    activeTarget = ROTATION_UNKNOWN_POSITION;
}

bool RotationCAN_Active(void)
{
    return pending ||
           Rotation_GetState() == ROTATION_MOVING;
}

void RotationCAN_Update(void)
{
    bool armRetracted =
        Bras_ObtenirPosition() == BRAS_RETRACTE_ESTIME &&
        Bras_ObtenirDefaut() == 0;

    Rotation_SetArmRetracted(armRetracted);

    if (Rotation_GetState() == ROTATION_MOVING &&
        !MovementAllowed())
    {
        Rotation_Stop();
    }

    if (!pending)
        return;

    switch (Rotation_GetState())
    {
        case ROTATION_MOVING:
            break;

        case ROTATION_COMPLETED:
            pending = false;
            Publish(activeSequence, ROTATION_CAN_COMPLETED);
            break;

        case ROTATION_INTERRUPTED:
            pending = false;
            Publish(activeSequence, ROTATION_CAN_INTERRUPTED);
            break;

        case ROTATION_FAULT:
            pending = false;
            Publish(activeSequence, ROTATION_CAN_FAULT);
            break;

        default:
            pending = false;
            Publish(activeSequence, ROTATION_CAN_REFUSED);
            break;
    }
}

void RotationCAN_Receive(const BrasCANTrame *frame,
                         bool authorized)
{
    if (frame == NULL ||
        frame->id != ROTATION_CAN_COMMAND_ID ||
        frame->dlc != 3)
    {
        return;
    }

    uint8_t sequence = frame->data[0];
    uint8_t action = frame->data[1];
    uint8_t position = frame->data[2];

    if (sequence == 0xFF)
        return;

    /* Publish any previous operation's final state. */
    RotationCAN_Update();

    /* Stop commands remain available when locked. */
    if (action == ROTATION_CAN_STOP)
    {
        Rotation_Stop();
        RotationCAN_Update();

        Publish(sequence, ROTATION_CAN_COMPLETED);
        return;
    }

    /* Read commands do not cause movement. */
    if (action == ROTATION_CAN_READ)
    {
        if (Rotation_GetState() == ROTATION_FAULT)
        {
            Publish(sequence, ROTATION_CAN_FAULT);
        }
        else if (RotationCAN_Active())
        {
            Publish(sequence, ROTATION_CAN_ACCEPTED);
        }
        else
        {
            Publish(sequence, ROTATION_CAN_COMPLETED);
        }

        return;
    }

    /* Automatic reference is not implemented. */
    if (action == ROTATION_CAN_AUTO_REFERENCE)
    {
        Publish(sequence, ROTATION_CAN_REFUSED);
        return;
    }

    /* Refuse unauthorized operations. */
    if (!authorized || !MovementAllowed())
    {
        Publish(sequence, ROTATION_CAN_REFUSED);
        return;
    }

    /* Only one active rotation command. */
    if (RotationCAN_Active())
    {
        if (action == ROTATION_CAN_MOVE &&
            sequence == activeSequence &&
            position == activeTarget)
        {
            Publish(sequence, ROTATION_CAN_ACCEPTED);
        }
        else
        {
            Publish(sequence, ROTATION_CAN_REFUSED);
        }

        return;
    }

    /* Manual reference at LOAD. */
    if (action == ROTATION_CAN_MANUAL_REFERENCE)
    {
        if (position == 0 &&
            Rotation_ConfirmManualReference())
        {
            Publish(sequence, ROTATION_CAN_COMPLETED);
        }
        else
        {
            Publish(sequence, ROTATION_CAN_REFUSED);
        }

        return;
    }

    /* Move to one of the eight positions. */
    if (action == ROTATION_CAN_MOVE)
    {
        if (position > 7 || !Rotation_MoveTo(position))
        {
            Publish(sequence, ROTATION_CAN_REFUSED);
            return;
        }

        activeSequence = sequence;
        activeTarget = position;
        pending = true;

        Publish(sequence, ROTATION_CAN_ACCEPTED);

        RotationCAN_Update();
        return;
    }

    Publish(sequence, ROTATION_CAN_REFUSED);
}
