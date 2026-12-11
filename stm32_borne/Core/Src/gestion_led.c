#include "gestion_led.h"
#include "led_config.h"
#include <string.h>
extern SPI_HandleTypeDef hspi1;
/* 15 LED : indices pairs = plafond, impairs = places 1..7. */
static uint8_t couleurs[7][3], plafond[3], clignote[7];
static uint8_t phase = 1, sale;
static uint32_t dernier;
typedef struct { uint16_t id; uint8_t dlc, d[8]; } Commande;
static Commande file[16];
static uint8_t lecture, ecriture;
static uint8_t reponse[3], attente;
static uint32_t debut_attente;
volatile uint32_t led_rx_debordements, led_spi_erreurs, led_ack_expirees;

static HAL_StatusTypeDef envoyer_leds(void)
{
    uint8_t trame[68] = {0};
    for (uint8_t i=0; i<15; ++i) {
        uint8_t *c = (i & 1U) ? couleurs[i/2] : plafond;
        unsigned p=4+4*i;
        trame[p]=0xE3; /* luminosite globale conservee : 3/31 */
        if ((i & 1U) && clignote[i/2] && !phase) continue;
        trame[p+1]=c[2]; trame[p+2]=c[1]; trame[p+3]=c[0];
    }
    memset(trame+64, 0xFF, 4);
    HAL_StatusTypeDef etat=HAL_SPI_Transmit(&hspi1,trame,sizeof trame,5);
    if (etat != HAL_OK) ++led_spi_erreurs;
    return etat;
}
void initialiser_leds(void)
{
    memset(couleurs,0,sizeof couleurs); memset(plafond,0,sizeof plafond);
    memset(clignote,0,sizeof clignote);
    lecture=ecriture=attente=0; phase=1; dernier=HAL_GetTick(); sale=1;
    /* Une panne LED ne bloque pas les commandes des moteurs. */
}
void regler_place(uint8_t p,uint8_t r,uint8_t v,uint8_t b)
{
    if (!LED_AVEC_PLACES || p<1 || p>7) return;
    couleurs[p-1][0]=r; couleurs[p-1][1]=v; couleurs[p-1][2]=b; sale=1;
}
void regler_eclairage(uint8_t r,uint8_t v,uint8_t b)
{
    if (!LED_AVEC_PLAFOND) return;
    /* Le plafond du haut reste blanc : rejet RGB non blanc dans le decodeur. */
    plafond[0]=r; plafond[1]=v; plafond[2]=b; sale=1;
}
void regler_clignotement(uint8_t p,uint8_t actif)
{
    if (!LED_AVEC_PLACES || p<1 || p>7) return;
    clignote[p-1]=(actif!=0); sale=1;
}
void actualiser_clignotement(void)
{
    uint32_t now=HAL_GetTick(), n=(now-dernier)/500U;
    if (!n) return;
    dernier+=n*500U;
    if (n&1U) {
        phase=!phase;
        for (unsigned i=0;i<7;i++) if (clignote[i]) sale=1;
    }
}
void LED_CAN_Recevoir(uint16_t id,const uint8_t *d,uint8_t dlc)
{
    if ((id!=0x130U && id!=0x131U) || dlc<2 || dlc>8 || !d || d[1]!=LED_CIBLE) return;
    uint8_t suivant=(ecriture+1U)%16U;
    if (suivant==lecture) { ++led_rx_debordements; return; }
    file[ecriture].id=id; file[ecriture].dlc=dlc;
    memcpy(file[ecriture].d,d,dlc); ecriture=suivant;
}
void LED_CAN_Task(CAN_HandleTypeDef *bus)
{
    actualiser_clignotement();
    if (!attente && lecture!=ecriture) {
        Commande c=file[lecture]; lecture=(lecture+1U)%16U;
        uint8_t *d=c.d;
        reponse[0]=d[0]; reponse[1]=LED_CIBLE; reponse[2]=0;
        if (c.id==0x130U && c.dlc==5 && LED_AVEC_PLAFOND &&
            (!LED_PLAFOND_BLANC || (d[2]==d[3] && d[3]==d[4]))) {
            regler_eclairage(d[2],d[3],d[4]); reponse[2]=1;
        } else if (c.id==0x131U && c.dlc==7 && LED_AVEC_PLACES &&
                   d[2]>=1 && d[2]<=7 && d[6]<=1) {
            regler_place(d[2],d[3],d[4],d[5]);
            regler_clignotement(d[2],d[6]); reponse[2]=1;
        }
        if (reponse[2]==1) {
            if (envoyer_leds()!=HAL_OK) reponse[2]=2;
            sale=0;
        }
        attente=1; debut_attente=HAL_GetTick();
    }
    if (sale) { (void)envoyer_leds(); sale=0; }
    /* Le haut garde la priorite aux reponses moteurs dans BrasCAN_HAL_Update.
       Attendre les trois mailboxes libres evite d'interferer avec leur suivi. */
    if (attente && HAL_CAN_GetTxMailboxesFreeLevel(bus)==3U) {
        CAN_TxHeaderTypeDef h={0}; uint32_t boite;
        h.StdId=0x350U+LED_CIBLE; h.IDE=CAN_ID_STD; h.RTR=CAN_RTR_DATA; h.DLC=3;
        if (HAL_CAN_AddTxMessage(bus,&h,reponse,&boite)==HAL_OK) attente=0;
    }
    if (attente && (uint32_t)(HAL_GetTick()-debut_attente)>=500U) {
        attente=0; ++led_ack_expirees;
    }
}
