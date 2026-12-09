#include "ir_rampe.h"
#include "tca6416a.h"

extern I2C_HandleTypeDef hi2c1;

#define IR_FREQUENCE_HZ       38000U
#define IR_INTERVALLE_MS      10U
#define IR_STABILISATION_MS    2U
#define IR_CONFIRMATIONS       3U
#define IR_AGE_MAX_MS        120U
#define IR_INSTABILITE_MS    200U
#define IR_REESSAI_MS        100U
#define IR_PERIODE_CAN_MS  60000U
#define IR_I2C_TIMEOUT_MS      2U
#define IR_GPIO_MASK          0x80U
#define IR_MUX_MASK           0x0FU
#define IR_MUX_DISABLE        0x08U
#define IR_MUX_CANAL          0x07U

/* Meme convention provisoire que le STM Bas : niveau haut = presence.
 * A confirmer sur la rampe physique avant d'autoriser T12. */
#define IR_PRESENCE_NIVEAU_HAUT 1U

#define IR_ID_CHANGEMENT      0x310U
#define IR_ID_COMPLET         0x311U

volatile uint8_t ir_rampe_raw;
volatile uint8_t ir_rampe_presence;
volatile uint8_t ir_rampe_valide;
volatile uint32_t ir_rampe_lectures;
volatile uint32_t ir_rampe_erreurs;

static TIM_HandleTypeDef timer_ir;
static uint32_t demi_periode;
static bool pwm_pret;
static uint8_t compteur;
static bool changement_pending, complet_pending;
static uint8_t confirmations, candidat;
static uint32_t dernier_echantillon, depuis_candidat, debut_rafale;
static uint32_t prochaine_lecture, dernier_complet;
static bool echantillon_vu;

/* Un seul transfert I2C court par appel, dans le contexte principal.
 * Ne pas lancer de transfert IT sur hi2c1 : l'ascenseur utilise aussi
 * ce bus via ses appels HAL synchrones. Aucun HAL_Delay ici. */
typedef enum {
    INIT_LIRE_SORTIE, INIT_DESACTIVER,
    INIT_LIRE_CONFIG1, INIT_CONFIG1,
    INIT_LIRE_CONFIG0, INIT_CONFIG0,
    INIT_LIRE_POLARITE, INIT_POLARITE,
    INIT_SELECTION, ATTENTE, RAFALE, REESSAI
} PhaseIR;
static PhaseIR phase;
static uint8_t sortie1, registre;

static bool LireRegistre(uint8_t reg, uint8_t *val)
{
    return HAL_I2C_Mem_Read(&hi2c1, TCA6416A_ADDR_PWM, reg,
                           I2C_MEMADD_SIZE_8BIT, val, 1U,
                           IR_I2C_TIMEOUT_MS) == HAL_OK;
}

static bool EcrireRegistre(uint8_t reg, uint8_t val)
{
    return HAL_I2C_Mem_Write(&hi2c1, TCA6416A_ADDR_PWM, reg,
                            I2C_MEMADD_SIZE_8BIT, &val, 1U,
                            IR_I2C_TIMEOUT_MS) == HAL_OK;
}

static void Porteuse(bool active)
{
    if (pwm_pret)
        __HAL_TIM_SET_COMPARE(&timer_ir, TIM_CHANNEL_2,
                              active ? demi_periode : 0U);
}

static bool InitialiserPWM(void)
{
    GPIO_InitTypeDef gpio = {0};
    TIM_OC_InitTypeDef oc = {0};
    uint32_t horloge = HAL_RCC_GetPCLK1Freq();
    if ((RCC->CFGR & RCC_CFGR_PPRE1) != 0U)
        horloge *= 2U;
    uint32_t periode = (horloge + IR_FREQUENCE_HZ / 2U) / IR_FREQUENCE_HZ;
    if (periode < 2U) return false;
    demi_periode = periode / 2U;

    __HAL_RCC_TIM2_CLK_ENABLE();
    __HAL_RCC_GPIOA_CLK_ENABLE();
    timer_ir.Instance = TIM2;
    timer_ir.Init.Prescaler = 0U;
    timer_ir.Init.CounterMode = TIM_COUNTERMODE_UP;
    timer_ir.Init.Period = periode - 1U;
    timer_ir.Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
    timer_ir.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;
    if (HAL_TIM_PWM_Init(&timer_ir) != HAL_OK) return false;

    oc.OCMode = TIM_OCMODE_PWM1;
    oc.Pulse = 0U;
    oc.OCPolarity = TIM_OCPOLARITY_HIGH;
    oc.OCFastMode = TIM_OCFAST_DISABLE;
    if (HAL_TIM_PWM_ConfigChannel(&timer_ir, &oc, TIM_CHANNEL_2) != HAL_OK)
        return false;

    gpio.Pin = GPIO_PIN_1;
    gpio.Mode = GPIO_MODE_AF_PP;
    gpio.Pull = GPIO_NOPULL;
    gpio.Speed = GPIO_SPEED_FREQ_LOW;
    gpio.Alternate = GPIO_AF1_TIM2;
    HAL_GPIO_Init(GPIOA, &gpio);
    return HAL_TIM_PWM_Start(&timer_ir, TIM_CHANNEL_2) == HAL_OK;
}

static void Invalider(void)
{
    if (ir_rampe_valide) {
        ir_rampe_valide = 0U;
        complet_pending = true;
    }
    changement_pending = false;
}

static void Erreur(uint32_t now)
{
    Porteuse(false);
    ++ir_rampe_erreurs;
    Invalider();
    complet_pending = true;
    confirmations = 0U;
    echantillon_vu = false;
    prochaine_lecture = now + IR_REESSAI_MS;
    phase = REESSAI;
}

static void Filtrer(uint8_t brut, uint32_t now)
{
    uint8_t presence = (brut == IR_PRESENCE_NIVEAU_HAUT) ? 1U : 0U;
    ir_rampe_raw = brut;
    ++ir_rampe_lectures;
    dernier_echantillon = now;
    echantillon_vu = true;

    if (confirmations == 0U || candidat != presence) {
        if (confirmations == 0U) depuis_candidat = now;
        candidat = presence;
        confirmations = 1U;
    } else if (confirmations < IR_CONFIRMATIONS) {
        ++confirmations;
    }

    if (confirmations >= IR_CONFIRMATIONS) {
        depuis_candidat = now;
        if (!ir_rampe_valide) {
            ir_rampe_presence = candidat;
            ir_rampe_valide = 1U;
            complet_pending = true;
        } else if (ir_rampe_presence != candidat) {
            ir_rampe_presence = candidat;
            ++compteur;
            /* En cas de congestion, preferer l'etat complet au vieux front. */
            if (changement_pending) {
                changement_pending = false;
                complet_pending = true;
            } else {
                changement_pending = true;
            }
        }
    } else if ((uint32_t)(now - depuis_candidat) >= IR_INSTABILITE_MS) {
        Invalider();
    }
}

void IR_Rampe_Init(void)
{
    ir_rampe_raw = ir_rampe_presence = ir_rampe_valide = 0U;
    ir_rampe_lectures = ir_rampe_erreurs = 0U;
    confirmations = compteur = 0U;
    echantillon_vu = changement_pending = false;
    complet_pending = true;
    dernier_complet = HAL_GetTick();
    phase = INIT_LIRE_SORTIE;
    pwm_pret = InitialiserPWM();
    if (!pwm_pret) ++ir_rampe_erreurs;
}

void IR_Rampe_Update(uint32_t now)
{
    uint8_t port;
    if ((uint32_t)(now - dernier_complet) >= IR_PERIODE_CAN_MS)
        complet_pending = true;
    if (echantillon_vu && (uint32_t)(now - dernier_echantillon) >= IR_AGE_MAX_MS) {
        Invalider();
        confirmations = 0U;
        echantillon_vu = false;
    }
    if (!pwm_pret) return;

    switch (phase) {
    case INIT_LIRE_SORTIE:
        if (!LireRegistre(TCA6416A_OUTPUT_PORT1, &sortie1)) break;
        phase = INIT_DESACTIVER; return;
    case INIT_DESACTIVER:
        sortie1 = (sortie1 & (uint8_t)~IR_MUX_MASK) | IR_MUX_DISABLE;
        if (!EcrireRegistre(TCA6416A_OUTPUT_PORT1, sortie1)) break;
        phase = INIT_LIRE_CONFIG1; return;
    case INIT_LIRE_CONFIG1:
        if (!LireRegistre(TCA6416A_CONFIG_PORT1, &registre)) break;
        phase = INIT_CONFIG1; return;
    case INIT_CONFIG1:
        if (!EcrireRegistre(TCA6416A_CONFIG_PORT1,
                            registre & (uint8_t)~IR_MUX_MASK)) break;
        phase = INIT_LIRE_CONFIG0; return;
    case INIT_LIRE_CONFIG0:
        if (!LireRegistre(TCA6416A_CONFIG_PORT0, &registre)) break;
        phase = INIT_CONFIG0; return;
    case INIT_CONFIG0:
        /* Preserve GPIO0-6, notamment les capteurs d'etage 0-2. */
        if (!EcrireRegistre(TCA6416A_CONFIG_PORT0, registre | IR_GPIO_MASK)) break;
        phase = INIT_LIRE_POLARITE; return;
    case INIT_LIRE_POLARITE:
        if (!LireRegistre(TCA6416A_POLARITY_PORT0, &registre)) break;
        phase = INIT_POLARITE; return;
    case INIT_POLARITE:
        if (!EcrireRegistre(TCA6416A_POLARITY_PORT0,
                            registre & (uint8_t)~IR_GPIO_MASK)) break;
        phase = INIT_SELECTION; return;
    case INIT_SELECTION:
        sortie1 = (sortie1 & (uint8_t)~IR_MUX_MASK) | IR_MUX_CANAL;
        if (!EcrireRegistre(TCA6416A_OUTPUT_PORT1, sortie1)) break;
        prochaine_lecture = now;
        phase = ATTENTE; return;
    case ATTENTE:
        if ((int32_t)(now - prochaine_lecture) >= 0) {
            Porteuse(true);
            debut_rafale = now;
            phase = RAFALE;
        }
        return;
    case RAFALE:
        if ((uint32_t)(now - debut_rafale) < IR_STABILISATION_MS) return;
        if ((uint32_t)(now - debut_rafale) >= IR_AGE_MAX_MS) break;
        if (!LireRegistre(TCA6416A_INPUT_PORT0, &port)) break;
        Porteuse(false);
        Filtrer((port & IR_GPIO_MASK) ? 1U : 0U, HAL_GetTick());
        prochaine_lecture = HAL_GetTick() + IR_INTERVALLE_MS;
        phase = ATTENTE; return;
    case REESSAI:
        if ((int32_t)(now - prochaine_lecture) >= 0)
            phase = INIT_LIRE_SORTIE;
        return;
    }
    Erreur(HAL_GetTick());
}

void IR_Rampe_Recevoir(const BrasCANTrame *t)
{
    if (!t || t->dlc != 1U) return;
    if ((t->id == 0x080U && (t->data[0] == 1U || t->data[0] == 3U)) ||
        (t->id == 0x302U && (t->data[0] == 2U || t->data[0] == 0xFFU)))
        complet_pending = true;
}

bool IR_Rampe_TxLire(BrasCANTrame *t)
{
    if (!t) return false;
    if (changement_pending && ir_rampe_valide) {
        *t = (BrasCANTrame){.id = IR_ID_CHANGEMENT, .dlc = 3U,
             .data = {0U, ir_rampe_presence, compteur}};
        return true;
    }
    if (complet_pending) {
        *t = (BrasCANTrame){.id = IR_ID_COMPLET, .dlc = 3U,
             .data = {ir_rampe_valide ? ir_rampe_presence : 0U,
                      compteur, ir_rampe_valide}};
        return true;
    }
    return false;
}

void IR_Rampe_TxRetirer(void)
{
    if (changement_pending && ir_rampe_valide) {
        changement_pending = false;
    } else {
        complet_pending = false;
        dernier_complet = HAL_GetTick();
    }
}
