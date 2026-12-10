#include "gestion_led.h"
#include "led_config.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
SPI_HandleTypeDef hspi1;
static CAN_HandleTypeDef bus;
static uint32_t now, free_slots=3, ack_id;
static int spi_fail, ack_count;
static uint8_t frame[68], ack[3];
uint32_t HAL_GetTick(void) { return now; }
HAL_StatusTypeDef HAL_SPI_Transmit(SPI_HandleTypeDef *s,uint8_t *d,uint16_t n,uint32_t t)
{ (void)s; assert(n==68 && t==5); memcpy(frame,d,n); return spi_fail?HAL_ERROR:HAL_OK; }
uint32_t HAL_CAN_GetTxMailboxesFreeLevel(CAN_HandleTypeDef *b) { (void)b; return free_slots; }
HAL_StatusTypeDef HAL_CAN_AddTxMessage(CAN_HandleTypeDef *b,CAN_TxHeaderTypeDef *h,uint8_t *d,uint32_t *m)
{ (void)b; assert(h->DLC==3); ack_id=h->StdId; memcpy(ack,d,3); ++ack_count; *m=1; return HAL_OK; }
static void command(uint16_t id,uint8_t *d,uint8_t n)
{ LED_CAN_Recevoir(id,d,n); LED_CAN_Task(&bus); }
int main(void)
{
    initialiser_leds(); LED_CAN_Task(&bus);
    assert(!frame[5] && !frame[9] && frame[4]==0xE3 && frame[67]==255);
    uint8_t p[]={42,LED_CIBLE,1,10,20,30,1};
    command(0x131,p,7);
    assert(ack[0]==42 && ack[1]==LED_CIBLE && ack[2]==LED_AVEC_PLACES);
    assert(ack_id==0x350+LED_CIBLE);
    if (LED_AVEC_PLACES) {
        assert(frame[9]==30 && frame[10]==20 && frame[11]==10);
        now=500; LED_CAN_Task(&bus); assert(frame[9]==0 && frame[11]==0);
        now=1000; LED_CAN_Task(&bus); assert(frame[9]==30);
    }
    uint8_t e[]={43,LED_CIBLE,60,60,60}; command(0x130,e,5);
    assert(ack[2]==LED_AVEC_PLAFOND);
    assert(frame[5]==(LED_AVEC_PLAFOND?60:0));
    if (LED_AVEC_PLACES) assert(frame[9]==30); /* plafond ne modifie pas places */
    int count=ack_count; e[1]=(LED_CIBLE+1)%3; command(0x130,e,5); assert(ack_count==count);
    e[1]=LED_CIBLE; command(0x130,e,4); assert(ack[2]==0);
    p[2]=8; command(0x131,p,7); assert(ack[2]==0);
    p[2]=1; p[6]=2; command(0x131,p,7); assert(ack[2]==0); p[6]=0;
    if (LED_PLAFOND_BLANC) { e[2]=12; command(0x130,e,5); assert(ack[2]==0); e[2]=60; }
    free_slots=0; count=ack_count; command(0x130,e,5); assert(ack_count==count);
    free_slots=3; LED_CAN_Task(&bus); assert(ack_count==count+1);
    spi_fail=1;
    if (LED_AVEC_PLACES) command(0x131,p,7); else command(0x130,e,5);
    assert(ack[2]==2);
    puts("LED mapping, isolation, blink, validation, ACK retry and SPI error: OK");
}
