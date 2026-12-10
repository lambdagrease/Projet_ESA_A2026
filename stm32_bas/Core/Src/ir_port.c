#include "ir_port.h"
#include "ir_config.h"
#include "tca6416a.h"
#include "main.h"

/* Handles declares dans le main.c genere par CubeMX. */
extern I2C_HandleTypeDef hi2c3, hi2c1;
extern TIM_HandleTypeDef htim3, htim2;

typedef struct {
    I2C_HandleTypeDef *bus;
    TIM_HandleTypeDef *timer;
    uint32_t channel;
    uint8_t init_step;
    uint8_t tx, rx;
} Carte;
static Carte cartes[2] = {
    {&hi2c1, &htim2, TIM_CHANNEL_2, 0, 0, 0},
    {&hi2c3, &htim3, TIM_CHANNEL_4, 0, 0, 0}
};
typedef enum { REPOS, INIT_WRITE, SELECT_WRITE, STABILISATION, READ_WAIT } Phase;
static Phase phase;
static Carte *active;
static uint8_t indexActif, canal;
static uint32_t debutPorteuse;
static bool pwmDemarre[2];
volatile uint8_t ir_raw[15], ir_raw_valid[15];
volatile uint32_t ir_read_count, ir_i2c_errors;

uint32_t IR_Port_Millis(void) { return HAL_GetTick(); }
static void Porteuse(Carte *c, bool on)
{
    __HAL_TIM_SET_COMPARE(c->timer, c->channel, on ? 1105u : 0u);
}
static bool BusLibre(Carte *c)
{
    return HAL_I2C_GetState(c->bus) == HAL_I2C_STATE_READY;
}
static bool Ecrire(Carte *c, uint8_t reg, uint8_t val)
{
    if (!BusLibre(c)) return false;
    c->tx = val; /* stockage persistant jusqu'a la fin du transfert IT */
    return HAL_I2C_Mem_Write_IT(c->bus, TCA6416A_ADDR_PWM, reg,
        I2C_MEMADD_SIZE_8BIT, &c->tx, 1u) == HAL_OK;
}
static bool InitialiserEtape(Carte *c)
{
    /* Selon le driver ClickBoard : P1.0-2 adresse, P1.3 EN_B.
       P0 = GPIO0-7 en entree. P1.4-7 restent en entree.
       Desactiver le mux avant de configurer les sorties. */
    switch (c->init_step) {
    case 0: return Ecrire(c, TCA6416A_OUTPUT_PORT1, 0x08u);
    case 1: return Ecrire(c, TCA6416A_CONFIG_PORT0, 0xFFu);
    case 2: return Ecrire(c, TCA6416A_CONFIG_PORT1, 0xF0u);
    case 3: return Ecrire(c, TCA6416A_POLARITY_PORT0, 0u);
    default: return false;
    }
}
static bool Selectionner(Carte *c)
{
    /* EN_B=0, selection du canal. PWM maintenu a zero pendant le changement. */
    if (!Ecrire(c, TCA6416A_OUTPUT_PORT1, canal)) return false;
    phase = SELECT_WRITE;
    return true;
}
bool IR_Port_Init(void)
{
    phase = REPOS;
    active = 0;
    ir_read_count = ir_i2c_errors = 0;
    for (uint8_t i=0; i<IR_NB_CAPTEURS; ++i) ir_raw_valid[i]=0;
    for (uint8_t i=0; i<2u; ++i) {
        Carte *c = &cartes[i];
        c->init_step = 0;
        Porteuse(c, false);
        if (!pwmDemarre[i]) {
            if (HAL_TIM_PWM_Start(c->timer, c->channel) != HAL_OK) return false;
            pwmDemarre[i] = true;
        }
    }
    /* Configuration TCA asynchrone effectuee lors des premieres lectures. */
    return true;
}
bool IR_Port_LancerLecture(uint8_t indice)
{
    if (phase != REPOS || indice >= IR_NB_BALAYAGE) return false;
    indexActif = indice;
    if (indice == IR_INDICE_RAMPE)
    {
        canal = 7u;
        active = &cartes[0];
    }
    else
    {
        canal = indice % 7u;
        active = &cartes[indice / 7u];
    }
    Porteuse(active, false);
    if (!BusLibre(active)) return false;
    if (active->init_step < 4u) {
        if (!InitialiserEtape(active)) return false;
        phase = INIT_WRITE;
        return true;
    }
    return Selectionner(active);
}
static IR_Lecture Erreur(void)
{
    IR_Port_AnnulerLecture();
    return IR_LECTURE_ERREUR;
}
IR_Lecture IR_Port_ConsulterLecture(bool *niveauHaut)
{
    if (!active || !niveauHaut || phase == REPOS) return IR_LECTURE_ERREUR;
    Carte *c = active;
    if (phase == STABILISATION) {
        if ((uint32_t)(HAL_GetTick() - debutPorteuse) < IR_STABILISATION_MS)
            return IR_LECTURE_ATTENTE;
        if (!BusLibre(c)) return IR_LECTURE_ATTENTE;
        if (HAL_I2C_Mem_Read_IT(c->bus, TCA6416A_ADDR_PWM,
            TCA6416A_INPUT_PORT0, I2C_MEMADD_SIZE_8BIT, &c->rx, 1u) != HAL_OK)
            return Erreur();
        phase = READ_WAIT;
        return IR_LECTURE_ATTENTE;
    }
    if (!BusLibre(c)) return IR_LECTURE_ATTENTE;
    if (HAL_I2C_GetError(c->bus) != HAL_I2C_ERROR_NONE) return Erreur();
    switch (phase) {
    case INIT_WRITE:
        ++c->init_step;
        if (c->init_step < 4u) {
            if (!InitialiserEtape(c)) return Erreur();
        } else if (!Selectionner(c)) return Erreur();
        return IR_LECTURE_ATTENTE;
    case SELECT_WRITE:
        Porteuse(c, true);
        debutPorteuse = HAL_GetTick();
        phase = STABILISATION;
        return IR_LECTURE_ATTENTE;
    case READ_WAIT:
        Porteuse(c, false);
        *niveauHaut = ((c->rx >> canal) & 1u) != 0u;
        ir_raw[indexActif] = (uint8_t)*niveauHaut;
        ir_raw_valid[indexActif] = 1u;
        ++ir_read_count;
        phase = REPOS;
        return IR_LECTURE_OK;
    default: return Erreur();
    }
}
void IR_Port_AnnulerLecture(void)
{
    if (phase == REPOS) return;
    if (active) {
        Porteuse(active, false);
        /* Si transfert toujours actif, ne pas reutiliser son tampon.
           Le prochain lancement attend READY; la recuperation d'un bus
           physiquement bloque appartient a l'integration commune. */
        active->init_step = 0;
    }
    ir_raw_valid[indexActif] = 0u;
    ++ir_i2c_errors;
    phase = REPOS;
}
/* A surcharger dans le projet commun. Aucun CAN parallele ni faux succes. */
__weak bool IR_CAN_CommunEnvoyer(uint16_t id, uint8_t dlc, const uint8_t *data)
{
    (void)id; (void)dlc; (void)data;
    return false;
}
__weak void IR_DefautCommun(IR_Defaut defaut, uint8_t indice, bool actif)
{
    (void)defaut; (void)indice; (void)actif;
}
bool IR_Port_EnvoyerCAN(uint16_t id, uint8_t dlc, const uint8_t *data)
{
    return IR_CAN_CommunEnvoyer(id, dlc, data);
}
void IR_Port_SignalerDefaut(IR_Defaut defaut, uint8_t indice, bool actif)
{
	if (defaut == IR_DEFAUT_LECTURE && actif && indice < IR_NB_CAPTEURS)
        ir_raw_valid[indice] = 0u;
    IR_DefautCommun(defaut, indice, actif);
}
