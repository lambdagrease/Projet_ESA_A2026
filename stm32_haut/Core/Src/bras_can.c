#include "bras_can.h"
#include <string.h>
#include "elevation_can.h"
#include "rotation_can.h"

#define FILE_TX 48U

static BrasCANTrame tx[FILE_TX];
static unsigned tete, nombre;
static bool verrouille, actif, heartbeatVu, cacheValide;
static uint8_t seqActive, actionActive, dernierSeq, derniereAction, compteur;
static uint8_t dernierEtat[4], etatRPi;
static uint32_t heartbeatDepuis, emissionDepuis;

/* Ces hooks ne remplacent pas un arret materiel. */
__attribute__((weak)) bool BrasCAN_ConditionsLocales(void) { return false; }
__attribute__((weak)) bool BrasCAN_RearmementAutorise(void) { return false; }
__attribute__((weak)) void BrasCAN_ApresRearmement(void) { }
__attribute__((weak)) void BrasCAN_ArreterAutresMoteurs(void) { }

static bool Empiler(uint16_t id, uint8_t dlc, const uint8_t *data)
{
    if (nombre == FILE_TX)
        return false;

    BrasCANTrame *t = &tx[(tete + nombre) % FILE_TX];

    memset(t, 0, sizeof(*t));
    t->id = id;
    t->dlc = dlc;

    memcpy(t->data, data, dlc);

    ++nombre;

    return true;
}

void BrasCAN_PublierElevation(const uint8_t data[5])
{
    if (!Empiler(0x200, 5, data))
        BrasCAN_DefautTransport();
}

void BrasCAN_PublierRotation(const uint8_t data[4])
{
    BrasCANTrame frame = {
        .id = ROTATION_CAN_RESPONSE_ID,
        .dlc = 4
    };

    memcpy(frame.data, data, 4);

    if (!Empiler(frame.id, frame.dlc, frame.data))
    {
        BrasCAN_DefautTransport();
        return;
    }

    /* Transmission interne de l'orientation vers l'elevation. */
    ElevationCAN_Orientation(&frame, HAL_GetTick());
}

static void Etat(uint8_t seq, uint8_t resultat, uint8_t erreur)
{
    uint8_t d[4] = {
        seq,
        resultat,
        (uint8_t)Bras_ObtenirPosition(),
        erreur
    };

    (void)Empiler(0x220, 4, d);
}

static uint8_t ResultatCourant(void)
{
    switch (Bras_ObtenirEtat())
    {
        case MVT_EN_COURS:
            return 1;

        case MVT_INTERROMPU:
            return 3;

        case MVT_DEFAUT:
            return 4;

        default:
            return 2;
    }
}

static void PublierFin(void)
{
    if (!actif || Bras_ObtenirEtat() == MVT_EN_COURS)
        return;

    dernierSeq = seqActive;
    derniereAction = actionActive;

    dernierEtat[0] = seqActive;
    dernierEtat[1] = ResultatCourant();
    dernierEtat[2] = (uint8_t)Bras_ObtenirPosition();
    dernierEtat[3] = Bras_ObtenirDefaut();

    (void)Empiler(0x220, 4, dernierEtat);

    cacheValide = true;
    actif = false;
}

static bool RPiDisponible(uint32_t now)
{
    return heartbeatVu &&
           (uint32_t)(now - heartbeatDepuis) < 1500U &&
           (etatRPi == 1 || etatRPi == 2);
}

bool Bras_MouvementAutorise(void)
{
    return !verrouille &&
           !RotationCAN_Active() &&
           BrasCAN_ConditionsLocales();
}

static void Verrouiller(uint8_t code, bool annoncer)
{
    if (verrouille)
        return;

    verrouille = true;

    BrasCAN_ArreterAutresMoteurs();
    Bras_Arreter();
    Bras_SignalerDefaut(code);

    PublierFin();

    cacheValide = false;

    if (annoncer)
    {
        uint8_t arret[3] = {4, 3, code};
        uint8_t def[4] = {3, code, 2, 0};

        (void)Empiler(0x001, 3, arret);
        (void)Empiler(0x010, 4, def);
    }

    Etat(0xFF, code == BC_ARRET ? 3 : 4, code);
}

void BrasCAN_Init(uint32_t now)
{
    tete = nombre = 0;

    verrouille = false;
    actif = false;
    heartbeatVu = false;
    cacheValide = false;

    compteur = 0;
    etatRPi = 0;

    heartbeatDepuis = now;
    emissionDepuis = now;

    Bras_Init();

    Etat(0xFF, 2, 0);
}

bool BrasCAN_EstVerrouille(void)
{
    return verrouille;
}

void BrasCAN_ArretLocal(void)
{
    if (verrouille)
        return;

    uint8_t d[3] = {1, 3, 0};

    Verrouiller(BC_ARRET, false);

    (void)Empiler(0x001, 3, d);
}

void BrasCAN_DefautTransport(void)
{
    Verrouiller(BC_TRANSPORT, true);
}

bool BrasCAN_TxLire(BrasCANTrame *t)
{
    if (!nombre || !t)
        return false;

    *t = tx[tete];

    return true;
}

void BrasCAN_TxRetirer(void)
{
    if (nombre)
    {
        tete = (tete + 1U) % FILE_TX;
        --nombre;
    }
}

void BrasCAN_Update(uint32_t now)
{
    /* Reserve de place pour les notifications prioritaires. */
    if (nombre >= FILE_TX - 8U)
        Verrouiller(BC_TRANSPORT, true);

    /* Surveillance du heartbeat pour les trois actionneurs. */
    if (!verrouille && heartbeatVu &&
        (
            (uint32_t)(now - heartbeatDepuis) >= 1500U ||
            (
                (
                    actif ||
                    ElevationCAN_Active() ||
                    RotationCAN_Active()
                ) &&
                !RPiDisponible(now)
            )
        ))
    {
        Verrouiller(BC_HEARTBEAT, true);
    }

    Bras_Update();

    if (!verrouille && Bras_ObtenirEtat() == MVT_DEFAUT)
        Verrouiller(Bras_ObtenirDefaut(), true);

    PublierFin();

    /* Heartbeat du STM32 Haut toutes les 500 ms. */
    if ((uint32_t)(now - emissionDepuis) >= 500U &&
        nombre < FILE_TX - 8U)
    {
        uint8_t d[2] = {
            compteur++,

            verrouille ?
                (Bras_ObtenirDefaut() == BC_ARRET ? 3 : 4) :
                (
                    (
                        actif ||
                        ElevationCAN_Active() ||
                        RotationCAN_Active()
                    ) ?
                    2 :
                    (!RPiDisponible(now) ? 0 : 1)
                )
        };

        (void)Empiler(0x041, 2, d);

        emissionDepuis = now;
    }
}

void BrasCAN_Recevoir(const BrasCANTrame *t, uint32_t now)
{
    if (!t || t->dlc > 8)
        return;

    /* Arrets prioritaires. */
    if (t->id >= 0x001 && t->id <= 0x004)
    {
        if (t->dlc == 3)
            Verrouiller(BC_ARRET, false);

        return;
    }

    /* Defauts prioritaires. */
    if (t->id >= 0x010 && t->id <= 0x013)
    {
        if (t->dlc == 4 && t->data[2] == 2)
            Verrouiller(BC_ARRET, false);

        return;
    }

    /* Heartbeat du Raspberry Pi. */
    if (t->id == 0x040)
    {
        if (t->dlc == 2 && t->data[1] <= 4)
        {
            if (heartbeatVu &&
                (uint32_t)(now - heartbeatDepuis) >= 1500U)
            {
                Verrouiller(BC_HEARTBEAT, true);
            }

            heartbeatVu = true;
            heartbeatDepuis = now;
            etatRPi = t->data[1];

            if (etatRPi == 3 || etatRPi == 4)
                Verrouiller(BC_ARRET, false);
        }

        return;
    }

    BrasCAN_Update(now);

    if (nombre >= FILE_TX - 8U)
        return;

    /* ==========================================
       T09 - ROTATION
       ========================================== */

    if (t->id == ROTATION_CAN_COMMAND_ID)
    {
        ElevationCAN_Orientation(t, now);

        RotationCAN_Receive(
            t,
            !verrouille &&
            RPiDisponible(now) &&
            !actif
        );

        return;
    }

    /* Les reponses locales sont deja transmises
       directement au module d'elevation. */
    if (t->id == ROTATION_CAN_RESPONSE_ID)
    {
        return;
    }

    /* ==========================================
       T08 - ELEVATION
       ========================================== */

    if (t->id == 0x100)
    {
        ElevationCAN_Recevoir(
            t,
            !verrouille &&
            RPiDisponible(now) &&
            !RotationCAN_Active()
        );

        return;
    }

    /* ==========================================
       REARMEMENT
       ========================================== */

    if (t->id == 0x050)
    {
        if (t->dlc != 2)
            return;

        bool ok =
            t->data[1] == 1 &&
            RPiDisponible(now) &&
            !actif &&
            !RotationCAN_Active() &&
            BrasCAN_RearmementAutorise();

        if (ok)
        {
            bool ancien = verrouille;

            verrouille = false;

            ok = Bras_Rearmer();

            if (!ok)
            {
                verrouille = ancien;
            }
            else
            {
                cacheValide = false;
                BrasCAN_ApresRearmement();
            }
        }

        uint8_t d[3] = {
            t->data[0],
            ok ? 1 : 0,
            ok ? 0 : BC_CONDITIONS
        };

        (void)Empiler(0x051, 3, d);

        return;
    }

    /* Synchronisation. */
    if (t->id == 0x080)
    {
        if (t->dlc == 1 &&
            (t->data[0] == 2 || t->data[0] == 3))
        {
            Etat(
                0xFF,
                ResultatCourant(),
                Bras_ObtenirDefaut()
            );
        }

        return;
    }

    /* ==========================================
       T10 - BRAS
       ========================================== */

    if (t->id != 0x120 || t->dlc < 1)
        return;

    uint8_t seq = t->data[0];

    if (t->dlc != 3 || t->data[1] > 3)
    {
        Etat(seq, 0, BC_INVALIDE);
        return;
    }

    uint8_t action = t->data[1];

    /* Lecture de l'etat du bras. */
    if (action == 3)
    {
        Etat(
            seq,
            ResultatCourant(),
            Bras_ObtenirDefaut()
        );

        return;
    }

    /* Arret du bras. */
    if (action == 0)
    {
        bool mouvement = actif;

        Bras_Arreter();
        PublierFin();

        cacheValide = false;

        Etat(
            seq,
            mouvement ? 3 : ResultatCourant(),
            Bras_ObtenirDefaut()
        );

        return;
    }

    /* Verification des autorisations. */
    if (verrouille || !RPiDisponible(now))
    {
        Etat(
            seq,
            0,
            Bras_ObtenirDefaut() ?
                Bras_ObtenirDefaut() :
                BC_CONDITIONS
        );

        return;
    }

    /* Interverrouillage avec la rotation. */
    if (RotationCAN_Active())
    {
        Etat(seq, 0, BC_OCCUPE);
        return;
    }

    if (actif)
    {
        if (seq == seqActive && action == actionActive)
            Etat(seq, 1, 0);
        else
            Etat(seq, 0, BC_OCCUPE);

        return;
    }

    /* Gestion des commandes repetees. */
    if (cacheValide && seq == dernierSeq)
    {
        if (action == derniereAction)
            (void)Empiler(0x220, 4, dernierEtat);
        else
            Etat(seq, 0, BC_INVALIDE);

        return;
    }

    MouvementDemarrage resultat =
        action == 1 ?
        Bras_Deployer() :
        Bras_Retracter();

    if (resultat == MVT_ACCEPTE)
    {
        actif = true;
        seqActive = seq;
        actionActive = action;

        Etat(seq, 1, 0);
    }
    else
    {
        Etat(seq, 0, BC_CONDITIONS);
    }
}
