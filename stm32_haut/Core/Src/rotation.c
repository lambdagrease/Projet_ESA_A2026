#include "rotation.h"
#include "main.h"

extern TIM_HandleTypeDef htim4;

#define ROTATION_FREQUENCY 30
#define STEPS_PER_REVOLUTION 400
#define POSITION_COUNT 8

static const int32_t stepPositions[POSITION_COUNT] = {
       0,  // LOAD
     -50,  // Position 1
    -100,  // Position 2
    -150,  // Position 3
    -200,  // Position 4
    -250,  // Position 5
    -300,  // Position 6
    -350   // Position 7
};

static StepperDriver rotationMotor;
static uint8_t currentPosition = ROTATION_UNKNOWN_POSITION;
static uint8_t targetPosition = ROTATION_UNKNOWN_POSITION;
static int32_t currentStepPosition = 0;
static int32_t startStepPosition = 0;
static int8_t movementDirection = 0;
static bool armRetracted = false;
static bool movementStarted = false;
static RotationState rotationState = ROTATION_IDLE;
static RotationReference rotationReference = ROTATION_REFERENCE_UNKNOWN;
static RotationFault rotationFault = ROTATION_NO_FAULT;
static bool returnRequested = false;

void Rotation_Init(void)
{
	Stepper_Init(&rotationMotor, &htim4,
	             TIM_CHANNEL_1,
	             ROT_DIR_GPIO_Port,
	             ROT_DIR_Pin);
    currentPosition = ROTATION_UNKNOWN_POSITION;
    targetPosition = ROTATION_UNKNOWN_POSITION;
    currentStepPosition = 0;
    startStepPosition = 0;
    movementDirection = 0;
    movementStarted = false;
    armRetracted = false;
    rotationReference = ROTATION_REFERENCE_UNKNOWN;
    rotationState = ROTATION_IDLE;
    rotationFault = ROTATION_NO_FAULT;
    returnRequested = false;

    if (!Stepper_SetFrequency(&rotationMotor, ROTATION_FREQUENCY)) {
        rotationState = ROTATION_FAULT;
        rotationFault = ROTATION_DRIVER_FAULT;
    }
}

bool Rotation_ConfirmManualReference(void)
{
    if (rotationState == ROTATION_MOVING ||
        rotationState == ROTATION_FAULT || Stepper_IsMoving(&rotationMotor)) {
        return false;
    }
    currentPosition = 0;
    targetPosition = 0;
    currentStepPosition = 0;
    startStepPosition = 0;
    rotationReference = ROTATION_REFERENCE_MANUAL;
    rotationState = ROTATION_IDLE;
    return true;
}

bool Rotation_MoveTo(uint8_t position)
{
    if (position >= POSITION_COUNT ||
        rotationReference == ROTATION_REFERENCE_UNKNOWN ||
        rotationState == ROTATION_MOVING || rotationState == ROTATION_FAULT ||
        !armRetracted || currentPosition == ROTATION_UNKNOWN_POSITION) {
        return false;
    }
    if (position == currentPosition) {
        rotationState = ROTATION_COMPLETED;
        return true;
    }
    // Every parking operation starts at LOAD and returns to LOAD.
    if (currentPosition != 0 && position != 0) {
        return false;
    }
    int32_t stepsToMove = stepPositions[position] - currentStepPosition;
    if (!Stepper_Move(&rotationMotor, stepsToMove)) {
        return false;
    }
    startStepPosition = currentStepPosition;
    movementDirection = (stepsToMove > 0) ? 1 : -1;
    movementStarted = false;
    targetPosition = position;
    currentPosition = ROTATION_UNKNOWN_POSITION;
    rotationState = ROTATION_MOVING;
    return true;
}

bool Rotation_ReturnToLoad(void)
{
    if (rotationState == ROTATION_MOVING)
    {
        returnRequested = true;
        return true;
    }

    return Rotation_MoveTo(0);
}

void Rotation_Update(void)
{
    if (rotationState != ROTATION_MOVING) {
        return;
    }
    if (!armRetracted) {
        Rotation_Stop();
        rotationFault = ROTATION_ARM_FAULT;
        rotationState = ROTATION_FAULT;
        return;
    }
    Stepper_Update(&rotationMotor);
    if (rotationMotor.fault) {
        Rotation_Stop();
        rotationFault = ROTATION_DRIVER_FAULT;
        rotationState = ROTATION_FAULT;
        return;
    }
    movementStarted = true;
    currentStepPosition = startStepPosition + movementDirection *
                          (int32_t)Stepper_GetCompletedSteps(&rotationMotor);
    if (Stepper_IsFinished(&rotationMotor))
    {
        currentPosition = targetPosition;
        currentStepPosition = stepPositions[targetPosition];

        rotationState = ROTATION_COMPLETED;

        if (returnRequested)
        {
            returnRequested = false;
            Rotation_MoveTo(0);
        }
    }
}

void Rotation_Stop(void)
{
    bool wasMoving = (rotationState == ROTATION_MOVING);
    Stepper_Stop(&rotationMotor);
    returnRequested = false;
    if (wasMoving) {
        if (movementStarted) {
            currentStepPosition = startStepPosition + movementDirection *
                                  (int32_t)Stepper_GetCompletedSteps(&rotationMotor);
        }
        currentPosition = ROTATION_UNKNOWN_POSITION;
        targetPosition = ROTATION_UNKNOWN_POSITION;
        rotationReference = ROTATION_REFERENCE_UNKNOWN;
        rotationState = ROTATION_INTERRUPTED;
        movementStarted = false;
    }
}

bool Rotation_Home(void)
{
    // No reference sensor installed yet.
    return false;
}

void Rotation_SetArmRetracted(bool retracted)
{
    armRetracted = retracted;
    if (!armRetracted && rotationState == ROTATION_MOVING) {
        Rotation_Stop();
        rotationFault = ROTATION_ARM_FAULT;
        rotationState = ROTATION_FAULT;
    }
}

RotationState Rotation_GetState(void) { return rotationState; }
RotationReference Rotation_GetReference(void) { return rotationReference; }
RotationFault Rotation_GetFault(void) { return rotationFault; }
uint8_t Rotation_GetPosition(void) { return currentPosition; }
int32_t Rotation_GetStepPosition(void) { return currentStepPosition; }

void Rotation_PulseFinishedIRQ(TIM_HandleTypeDef *htim)
{
    Stepper_PulseFinishedIRQ(&rotationMotor, htim);
}
