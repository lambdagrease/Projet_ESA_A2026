#include "elevation_can.h"

static StepperDriver *axe;
static I2C_HandleTypeDef *bus_io;
static bool en_attente;
static uint8_t sequence_active, cible_active;

static bool court, lecture_rotation, aligne;
static uint8_t seq_rotation, orientation;
static uint32_t depuis_rotation;

// Le STM Haut observe la même lecture T09 que le Pi sur le bus partagé.
void ElevationCAN_Orientation(const BrasCANTrame *t, uint32_t now)
{
    if (t->id == 0x110) {
        aligne = false;
        lecture_rotation = t->dlc == 3 && t->data[1] == 2 && t->data[2] == 0xFF;
        if (lecture_rotation) {
            seq_rotation = t->data[0];
            depuis_rotation = now;
        }
        return;
    }
    aligne = false;
    if (t->dlc != 4 || !lecture_rotation || t->data[0] != seq_rotation)
        return;
    if (t->data[1] == 1 && !t->data[3]) return;
    lecture_rotation = false;
    if (t->data[1] == 2 && !t->data[3] && t->data[2] <= 7 &&
        now - depuis_rotation < 2000U) {
        aligne = true;
        orientation = t->data[2];
        depuis_rotation = now;
    }
}

void ElevationCAN_Init(StepperDriver *moteur, I2C_HandleTypeDef *bus)
{
    axe = moteur;
    bus_io = bus;
    /* L'origine est demandée explicitement, après rétraction. */
}

bool ElevationCAN_Active(void)
{
    return en_attente || Ascenseur_DeplacementEnCours();
}

static void publier(uint8_t seq, uint8_t resultat, uint8_t erreur)
{
    uint8_t etage = 0xFF;
    uint8_t fiable = Ascenseur_LirePosition(&etage);
    uint8_t donnees[5] = {seq, resultat, etage, erreur, fiable};
    BrasCAN_PublierElevation(donnees);
}

void ElevationCAN_Update(void)
{
    if (court && (!aligne || BrasCAN_EstVerrouille() || Bras_ObtenirDefaut() ||
                  Bras_ObtenirPosition() != BRAS_DEPLOYE_ESTIME ||
                  HAL_GetTick() - depuis_rotation >= 6000U))
        Ascenseur_Interrompre();
    Ascenseur_Update();
    if (!en_attente || Ascenseur_DeplacementEnCours()) return;
    en_attente = false;
    court = false;
    aligne = false;
    uint8_t etage;
    bool arrive = Ascenseur_LirePosition(&etage) && etage == cible_active;
    publier(sequence_active, arrive ? 2 : 4, arrive ? 0 : BC_CONDITIONS);
}

void ElevationCAN_Recevoir(const BrasCANTrame *t, bool autorise)
{
    if (t->dlc != 3 || t->data[0] == 0xFF) return;
    uint8_t seq = t->data[0], action = t->data[1], cible = t->data[2];
    if (action == 0 && cible == 0) {
        Ascenseur_Interrompre();
        if (en_attente) publier(sequence_active, 3, 0);
        en_attente = false;
        court = aligne = lecture_rotation = false;
        publier(seq, 2, 0);
        return;
    }
    if (action == 2 && cible == 0) {
        uint8_t etage;
        bool valide = Ascenseur_LirePosition(&etage) != 0;
        publier(seq, valide ? 2 : 0, valide ? 0 : BC_CONDITIONS);
        return;
    }
    if (action == 3 || action == 4) {
        uint8_t niveau;
        bool lever = action == 3;
        if (!autorise || cible != 0 || ElevationCAN_Active() || !aligne ||
            HAL_GetTick() - depuis_rotation >= 2000U ||
            !Ascenseur_LirePosition(&niveau) ||
<<<<<<< HEAD
            !((niveau == 0 && orientation == 0) ||
            (niveau >= 1 && niveau <= 2 &&
            orientation >= 1 && orientation <= 7)) ||
=======
			!((niveau == 0 && orientation == 0) ||
			  (niveau >= 1 && niveau <= 2 &&
			   orientation >= 1 && orientation <= 7)) ||
>>>>>>> 02f77a94bfa4ede0fad9edbf4f65aa311464901c
            !Ascenseur_MouvementCourt(lever)) {
            publier(seq, 0, BC_CONDITIONS);
            return;
        }
        sequence_active = seq;
        cible_active = niveau;
        court = en_attente = true;
        publier(seq, 1, 0);
        return;
    }
    if (action != 1 || cible > 2 || !autorise || ElevationCAN_Active() ||
        Bras_ObtenirPosition() != BRAS_RETRACTE_ESTIME || Bras_ObtenirDefaut()) {
        publier(seq, 0, BC_CONDITIONS);
        return;
    }
    uint8_t etage;
    bool accepte;
    if (!Ascenseur_LirePosition(&etage)) {
        if (cible != 0 || !Ascenseur_OrigineRequise()) {
            publier(seq, 0, BC_CONDITIONS);
            return;
        }
        Ascenseur_Init(axe, bus_io);
        accepte = Ascenseur_DeplacementEnCours() || Ascenseur_LirePosition(&etage);
    } else {
        accepte = Ascenseur_DemanderEtage(cible);
    }
    if (!accepte) {
        publier(seq, 0, BC_CONDITIONS);
        return;
    }
    sequence_active = seq;
    cible_active = cible;
    en_attente = true;
    publier(seq, 1, 0);
}
