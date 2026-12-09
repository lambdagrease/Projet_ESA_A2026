#ifndef CAN_BAS_H
#define CAN_BAS_H

#include "main.h"
#include <stdbool.h>
#include <stdint.h>

bool CAN_Bas_Init(CAN_HandleTypeDef *hcan);

void CAN_Bas_Task(void);

bool CAN_Bas_Send(uint16_t id,
                  uint8_t dlc,
                  const uint8_t *data);

#endif
