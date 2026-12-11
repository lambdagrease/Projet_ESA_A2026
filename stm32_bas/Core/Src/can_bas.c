#include "can_bas.h"
#include "gestion_led.h"
#include "ir.h"
#include "ir_port.h"
#include <string.h>

#define CAN_ID_SYNCHRO  0x080u
#define CAN_ID_IR_CMD   0x302u
#define CAN_RX_MAX     32u

typedef struct
{
    uint16_t id;
    uint8_t dlc;
    uint8_t data[8];
} CAN_Trame;

static CAN_HandleTypeDef *bus;

static CAN_Trame fileRx[CAN_RX_MAX];

static volatile uint8_t lecture = 0;
static volatile uint8_t ecriture = 0;

/* Variables de diagnostic */
volatile uint32_t can_rx_count = 0;
volatile uint32_t can_tx_count = 0;
volatile uint32_t can_rx_errors = 0;
volatile uint32_t can_tx_errors = 0;
volatile uint32_t can_rx_overflow = 0;


/* Initialisation CAN */

bool CAN_Bas_Init(CAN_HandleTypeDef *hcan)
{
    if (hcan == NULL)
        return false;

    bus = hcan;

    lecture = 0;
    ecriture = 0;

    CAN_FilterTypeDef filtre = {0};

    filtre.FilterBank = 0;
    filtre.FilterMode = CAN_FILTERMODE_IDMASK;
    filtre.FilterScale = CAN_FILTERSCALE_32BIT;

    filtre.FilterIdHigh = 0;
    filtre.FilterIdLow = 0;

    filtre.FilterMaskIdHigh = 0;
    filtre.FilterMaskIdLow = 0;

    filtre.FilterFIFOAssignment = CAN_RX_FIFO0;
    filtre.FilterActivation = ENABLE;
    filtre.SlaveStartFilterBank = 14;

    if (HAL_CAN_ConfigFilter(bus, &filtre) != HAL_OK)
        return false;

    if (HAL_CAN_Start(bus) != HAL_OK)
        return false;

    if (HAL_CAN_ActivateNotification(
            bus,
            CAN_IT_RX_FIFO0_MSG_PENDING |
            CAN_IT_RX_FIFO0_OVERRUN) != HAL_OK)
    {
        return false;
    }

    return true;
}


/* Transmission non bloquante */

bool CAN_Bas_Send(uint16_t id,
                  uint8_t dlc,
                  const uint8_t *data)
{
    if (bus == NULL || data == NULL ||
        id > 0x7FFu || dlc > 8u)
    {
        return false;
    }

    if (HAL_CAN_GetTxMailboxesFreeLevel(bus) == 0u)
        return false;

    CAN_TxHeaderTypeDef entete = {0};

    uint32_t mailbox;
    uint8_t donnees[8] = {0};

    memcpy(donnees, data, dlc);

    entete.StdId = id;
    entete.IDE = CAN_ID_STD;
    entete.RTR = CAN_RTR_DATA;
    entete.DLC = dlc;

    if (HAL_CAN_AddTxMessage(
            bus,
            &entete,
            donnees,
            &mailbox) != HAL_OK)
    {
        ++can_tx_errors;
        return false;
    }

    ++can_tx_count;

    return true;
}


/* Reception par interruption */

void HAL_CAN_RxFifo0MsgPendingCallback(
    CAN_HandleTypeDef *hcan)
{
    if (hcan != bus)
        return;

    CAN_RxHeaderTypeDef entete;
    uint8_t data[8];

    if (HAL_CAN_GetRxMessage(
            hcan,
            CAN_RX_FIFO0,
            &entete,
            data) != HAL_OK)
    {
        ++can_rx_errors;
        return;
    }

    if (entete.IDE != CAN_ID_STD ||
        entete.RTR != CAN_RTR_DATA ||
        entete.DLC > 8u)
    {
        return;
    }

    uint8_t suivant =
        (uint8_t)((ecriture + 1u) % CAN_RX_MAX);

    if (suivant == lecture)
    {
        ++can_rx_overflow;
        return;
    }

    fileRx[ecriture].id = (uint16_t)entete.StdId;
    fileRx[ecriture].dlc = (uint8_t)entete.DLC;

    memcpy(fileRx[ecriture].data,
           data,
           entete.DLC);

    __DMB();

    ecriture = suivant;

    ++can_rx_count;
}


/* Gestion des erreurs CAN */

void HAL_CAN_ErrorCallback(CAN_HandleTypeDef *hcan)
{
    if (hcan == bus)
        ++can_rx_errors;
}


/* Distribution des trames recues */

static void CAN_Bas_Dispatch(const CAN_Trame *trame)
{
    LED_CAN_Recevoir(trame->id, trame->data, trame->dlc);
    switch (trame->id)
    {
        case CAN_ID_IR_CMD:

            if (trame->dlc == 1u)
            {
                IR_TraiterDemandeCAN(
                    trame->data[0]);
            }

            break;

        case CAN_ID_SYNCHRO:

            if (trame->dlc == 1u &&
                (trame->data[0] == 0x01u ||
                 trame->data[0] == 0x03u))
            {
                IR_ForcerTransmission();
            }

            break;

        default:
            break;
    }
}


/* Traitement dans la boucle principale */

void CAN_Bas_Task(void)
{
    if (lecture == ecriture)
        return;

    CAN_Trame trame = fileRx[lecture];

    __DMB();

    lecture =
        (uint8_t)((lecture + 1u) % CAN_RX_MAX);

    CAN_Bas_Dispatch(&trame);
}


/* Raccordement du module T06 au CAN commun */

bool IR_CAN_CommunEnvoyer(uint16_t id,
                          uint8_t dlc,
                          const uint8_t *data)
{
    return CAN_Bas_Send(id, dlc, data);
}
