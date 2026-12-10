#include "bras_can_hal.h"
#include "gestion_led.h"
#include "bras_can.h"
#include "ir_rampe.h"
#define RX_N 32U
static CAN_HandleTypeDef *bus;
static BrasCANTrame rx[RX_N];
static volatile unsigned lecture, ecriture;
static volatile bool erreurRx, arretRecu;
static BrasCANTrame arret;
static uint32_t departMailbox[3];
static bool mailboxActive[3];

bool BrasCAN_HAL_Init(CAN_HandleTypeDef *hcan)
{
    CAN_FilterTypeDef filtre={0};
    bus=hcan; lecture=ecriture=0; erreurRx=arretRecu=false;
    for (unsigned i=0;i<3;i++) mailboxActive[i]=false;
    filtre.FilterBank=0; filtre.FilterMode=CAN_FILTERMODE_IDMASK;
    filtre.FilterScale=CAN_FILTERSCALE_32BIT;
    filtre.FilterFIFOAssignment=CAN_RX_FIFO0;
    filtre.FilterActivation=ENABLE; filtre.SlaveStartFilterBank=14;
    if (HAL_CAN_ConfigFilter(bus,&filtre)!=HAL_OK ||
        HAL_CAN_Start(bus)!=HAL_OK ||
        HAL_CAN_ActivateNotification(bus,CAN_IT_RX_FIFO0_MSG_PENDING |
                                          CAN_IT_RX_FIFO0_OVERRUN)!=HAL_OK)
        return false;
    IR_Rampe_Init();
    return true;
}
void HAL_CAN_RxFifo0MsgPendingCallback(CAN_HandleTypeDef *hcan)
{
    if (hcan!=bus) return;
    /* ISR : copie uniquement; pas de mouvement ni de transmission. */
    while (HAL_CAN_GetRxFifoFillLevel(bus,CAN_RX_FIFO0)) {
        CAN_RxHeaderTypeDef h; uint8_t d[8];
        if (HAL_CAN_GetRxMessage(bus,CAN_RX_FIFO0,&h,d)!=HAL_OK) {
            erreurRx=true; return;
        }
        if (h.IDE!=CAN_ID_STD || h.RTR!=CAN_RTR_DATA || h.DLC>8) continue;
        BrasCANTrame t={.id=(uint16_t)h.StdId,.dlc=(uint8_t)h.DLC};
        for(unsigned i=0;i<h.DLC;i++) t.data[i]=d[i];
        if (((t.id>=1 && t.id<=4) && t.dlc==3) ||
            ((t.id>=0x10 && t.id<=0x13) && t.dlc==4 && t.data[2]==2)) {
            arret=t; __DMB(); arretRecu=true; continue;
        }
        unsigned suivant=(ecriture+1U)%RX_N;
        if (suivant==lecture) { erreurRx=true; continue; }
        rx[ecriture]=t; __DMB(); ecriture=suivant;
    }
}
void HAL_CAN_ErrorCallback(CAN_HandleTypeDef *hcan)
{
    if (hcan==bus) erreurRx=true;
}
void BrasCAN_HAL_Update(void)
{
    uint32_t now=HAL_GetTick();
    /* Traiter les arrets avant toute commande en attente; jeter les anciennes. */
    uint32_t masque=__get_PRIMASK(); __disable_irq();
    bool urgent=arretRecu, erreur=erreurRx;
    BrasCANTrame t=arret;
    arretRecu=erreurRx=false;
    if (urgent || erreur) lecture=ecriture;
    __set_PRIMASK(masque);
    if (urgent) BrasCAN_Recevoir(&t,now);
    if (erreur || (bus->Instance->ESR & CAN_ESR_BOFF))
        BrasCAN_DefautTransport();
    BrasCAN_Update(now);
    for (unsigned n=0;n<RX_N && lecture!=ecriture;n++) {
        if (arretRecu || erreurRx) break;
        t=rx[lecture]; __DMB(); lecture=(lecture+1U)%RX_N;
        BrasCAN_Recevoir(&t,HAL_GetTick());
        IR_Rampe_Recevoir(&t);
        LED_CAN_Recevoir(t.id,t.data,t.dlc);
    }
    BrasCAN_Update(HAL_GetTick());
    for(unsigned i=0;i<3;i++) {
        uint32_t m=1UL<<i;
        if (!mailboxActive[i]) continue;
        if (!HAL_CAN_IsTxMessagePending(bus,m)) mailboxActive[i]=false;
        else if ((uint32_t)(now-departMailbox[i])>=500U) {
            (void)HAL_CAN_AbortTxRequest(bus,m);
            mailboxActive[i]=false; BrasCAN_DefautTransport();
        }
    }

    /* T06 : lecture dans le contexte principal, sans acces I2C en ISR.
       Ne pas retarder volontairement un arret ou une erreur en attente. */
    if (!arretRecu && !erreurRx)
        IR_Rampe_Update(HAL_GetTick());

    /* Une seule mailbox en vol. Priorite a la file commune existante.
       Les etats IR utilisent la meme transmission, pas un second CAN. */
    while (!arretRecu && !erreurRx &&
           HAL_CAN_GetTxMailboxesFreeLevel(bus)==3U) {
        bool trame_ir=false;
        if (!BrasCAN_TxLire(&t)) {
            if (!IR_Rampe_TxLire(&t)) break;
            trame_ir=true;
        }
        CAN_TxHeaderTypeDef h={0}; uint32_t mailbox;
        h.StdId=t.id; h.IDE=CAN_ID_STD; h.RTR=CAN_RTR_DATA; h.DLC=t.dlc;
        if (HAL_CAN_AddTxMessage(bus,&h,t.data,&mailbox)!=HAL_OK) {
            BrasCAN_DefautTransport(); break;
        }
        if (trame_ir) IR_Rampe_TxRetirer();
        else BrasCAN_TxRetirer();
        for(unsigned i=0;i<3;i++) if (mailbox==(1UL<<i)) {
            departMailbox[i]=HAL_GetTick(); mailboxActive[i]=true;
        }
    }
}

bool BrasCAN_HAL_EstSain(void)
{
    return bus && !erreurRx && !(bus->Instance->ESR & CAN_ESR_BOFF);
}
