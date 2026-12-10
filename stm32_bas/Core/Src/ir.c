
#include "ir.h"
#include "ir_config.h"
#include "ir_port.h"
#include <string.h>

#define IR_FILE_MAX       32u
#define IR_INDICE_GLOBAL  0xFFu
#define IR_NB_PLACES      14u

#define IR_ID_PLACES_CHANGEMENT  0x300u
#define IR_ID_PLACES_COMPLET     0x301u
#define IR_ID_RAMPE_CHANGEMENT   0x310u
#define IR_ID_RAMPE_COMPLET      0x311u

typedef struct {
    bool valide;
    bool presence;
    bool candidat;
    bool defaut;
    bool instable;

    uint8_t repetitions;

    uint32_t derniereLecture;
    uint32_t debutInstable;

} Capteur;

typedef struct {
    uint8_t indice;
    uint8_t presence;
    uint8_t compteur;

} Evenement;

typedef struct {
    Evenement file[IR_FILE_MAX];

    uint8_t tete;
    uint8_t nombre;
    uint8_t compteur;

    bool valide;
    bool completDemande;
    bool defautFile;

    uint32_t dernierComplet;

} GroupeIR;

static Capteur capteurs[IR_NB_CAPTEURS];

static GroupeIR places;
static GroupeIR rampe;

static uint8_t indice;

static bool materielPret;
static bool lectureEnCours;
static bool premierDepart;

static uint32_t debutLecture;
static uint32_t dernierDepart;
static uint32_t dernierInit;


/* ==========================================
   SELECTION DU GROUPE
   ========================================== */

static GroupeIR *ObtenirGroupe(uint8_t i)
{
    if (i == IR_INDICE_RAMPE)
        return &rampe;

    return &places;
}


/* ==========================================
   VALIDITE DES CAPTEURS
   ========================================== */

static bool ToutesPlacesValides(void)
{
    for (uint8_t i = 0; i < IR_NB_PLACES; ++i)
    {
        if (!capteurs[i].valide)
            return false;
    }

    return true;
}

static void DefautLecture(uint8_t i)
{
    Capteur *c = &capteurs[i];
    GroupeIR *g = ObtenirGroupe(i);

    c->valide = false;
    c->repetitions = 0;
    c->instable = false;

    g->valide = false;
    g->completDemande = true;

    /* Ne pas transmettre d'anciens changements invalides. */
    g->tete = 0;
    g->nombre = 0;

    if (!c->defaut)
    {
        c->defaut = true;

        IR_Port_SignalerDefaut(
            IR_DEFAUT_LECTURE,
            i,
            true
        );
    }
}


/* ==========================================
   EVENEMENTS DE PRESENCE
   ========================================== */

static void AjouterEvenement(uint8_t i, bool presence)
{
    if (IR_MODE_TEST)
        return;

    GroupeIR *g = ObtenirGroupe(i);

    ++g->compteur;

    if (!g->valide)
    {
        g->completDemande = true;
        return;
    }

    if (g->nombre == IR_FILE_MAX)
    {
        g->tete = 0;
        g->nombre = 0;
        g->completDemande = true;

        if (!g->defautFile)
        {
            g->defautFile = true;

            IR_Port_SignalerDefaut(
                IR_DEFAUT_FILE_CAN,
                i,
                true
            );
        }

        return;
    }

    uint8_t position =
        (uint8_t)((g->tete + g->nombre) % IR_FILE_MAX);

    /* La rampe conserve l'indice CAN 0. */
    uint8_t indiceCAN =
        (i == IR_INDICE_RAMPE) ? 0u : i;

    g->file[position] = (Evenement){
        indiceCAN,
        (uint8_t)presence,
        g->compteur
    };

    ++g->nombre;
}


/* ==========================================
   FILTRAGE DES LECTURES
   ========================================== */

static void Filtrer(
    uint8_t i,
    bool niveauHaut,
    uint32_t now
)
{
    Capteur *c = &capteurs[i];
    GroupeIR *g = ObtenirGroupe(i);

    bool presence =
        (niveauHaut == (IR_PRESENCE_NIVEAU_HAUT != 0));

    c->derniereLecture = now;

    if (c->repetitions == 0 ||
        c->candidat != presence)
    {
        c->candidat = presence;
        c->repetitions = 1;
    }
    else if (c->repetitions < IR_NB_CONFIRMATIONS)
    {
        ++c->repetitions;
    }

    if (c->repetitions < IR_NB_CONFIRMATIONS)
    {
        if (!c->instable &&
            (!c->valide || presence != c->presence))
        {
            c->instable = true;
            c->debutInstable = now;
        }

        if (c->instable &&
            (uint32_t)(now - c->debutInstable)
                >= IR_INSTABILITE_MAX_MS)
        {
            DefautLecture(i);
        }

        return;
    }

    c->instable = false;

    if (!c->valide)
    {
        c->valide = true;
        c->presence = presence;

        g->completDemande = true;

        if (c->defaut)
        {
            c->defaut = false;

            IR_Port_SignalerDefaut(
                IR_DEFAUT_LECTURE,
                i,
                false
            );
        }
    }
    else if (c->presence != presence)
    {
        c->presence = presence;

        AjouterEvenement(i, presence);
    }
}


/* ==========================================
   ACQUISITION NON BLOQUANTE
   ========================================== */

static void FinLecture(void)
{
    lectureEnCours = false;

    indice = (uint8_t)(
        (indice + 1u) % IR_NB_BALAYAGE
    );
}

static void Acquisition(uint32_t now)
{
    if (!materielPret)
    {
        if ((uint32_t)(now - dernierInit)
            < IR_REESSAI_INIT_MS)
        {
            return;
        }

        dernierInit = now;

        materielPret = IR_Port_Init();

        if (!materielPret)
            return;

        IR_Port_SignalerDefaut(
            IR_DEFAUT_MATERIEL,
            IR_INDICE_GLOBAL,
            false
        );

        premierDepart = true;
    }

    if (lectureEnCours)
    {
        bool niveauHaut = false;

        if ((uint32_t)(now - debutLecture)
            >= IR_TIMEOUT_LECTURE_MS)
        {
            IR_Port_AnnulerLecture();

            DefautLecture(indice);

            FinLecture();
        }
        else
        {
            IR_Lecture resultat =
                IR_Port_ConsulterLecture(&niveauHaut);

            if (resultat == IR_LECTURE_ATTENTE)
                return;

            if (resultat == IR_LECTURE_OK)
            {
                Filtrer(indice, niveauHaut, now);
            }
            else
            {
                IR_Port_AnnulerLecture();

                DefautLecture(indice);
            }

            FinLecture();
        }
    }

    if (!premierDepart &&
        (uint32_t)(now - dernierDepart)
            < IR_INTERVALLE_MS)
    {
        return;
    }

    premierDepart = false;

    dernierDepart = debutLecture = now;

    if (IR_Port_LancerLecture(indice))
    {
        lectureEnCours = true;
    }
    else
    {
        DefautLecture(indice);

        FinLecture();
    }
}


/* ==========================================
   CAN : ETAT COMPLET DES 14 PLACES
   ========================================== */

static bool EnvoyerPlaces(void)
{
    uint8_t data[4] = {
        0u,
        0u,
        places.compteur,
        (uint8_t)places.valide
    };

    if (places.valide)
    {
        for (uint8_t i = 0; i < IR_NB_PLACES; ++i)
        {
            if (capteurs[i].presence)
            {
                data[i / 8u] |=
                    (uint8_t)(1u << (i % 8u));
            }
        }
    }

    return IR_Port_EnvoyerCAN(
        IR_ID_PLACES_COMPLET,
        4u,
        data
    );
}


/* ==========================================
   CAN : ETAT COMPLET DE LA RAMPE
   ========================================== */

static bool EnvoyerRampe(void)
{
    uint8_t data[3] = {
        (uint8_t)(
            rampe.valide &&
            capteurs[IR_INDICE_RAMPE].presence
        ),
        rampe.compteur,
        (uint8_t)rampe.valide
    };

    return IR_Port_EnvoyerCAN(
        IR_ID_RAMPE_COMPLET,
        3u,
        data
    );
}


/* ==========================================
   TRANSMISSION CAN NON BLOQUANTE
   ========================================== */

static void Transmission(
    GroupeIR *g,
    bool estRampe,
    uint32_t now
)
{
    if ((uint32_t)(now - g->dernierComplet)
        >= IR_PERIODE_CAN_MS)
    {
        g->completDemande = true;
    }

    if (g->nombre != 0 && g->valide)
    {
        Evenement e = g->file[g->tete];

        uint8_t data[3] = {
            e.indice,
            e.presence,
            e.compteur
        };

        uint16_t id = estRampe
            ? IR_ID_RAMPE_CHANGEMENT
            : IR_ID_PLACES_CHANGEMENT;

        if (IR_Port_EnvoyerCAN(id, 3u, data))
        {
            g->tete = (uint8_t)(
                (g->tete + 1u) % IR_FILE_MAX
            );

            --g->nombre;
        }

        return;
    }

    if (g->completDemande)
    {
        bool succes = estRampe
            ? EnvoyerRampe()
            : EnvoyerPlaces();

        if (succes)
        {
            g->completDemande = false;
            g->dernierComplet = now;

            if (g->defautFile)
            {
                g->defautFile = false;

                IR_Port_SignalerDefaut(
                    IR_DEFAUT_FILE_CAN,
                    estRampe
                        ? IR_INDICE_RAMPE
                        : IR_INDICE_GLOBAL,
                    false
                );
            }
        }
    }
}


/* ==========================================
   INITIALISATION
   ========================================== */

void IR_Init(void)
{
    memset(capteurs, 0, sizeof capteurs);
    memset(&places, 0, sizeof places);
    memset(&rampe, 0, sizeof rampe);

    indice = 0;

    lectureEnCours = false;
    premierDepart = true;

    uint32_t now = IR_Port_Millis();

    dernierInit = now;
    dernierDepart = now;
    debutLecture = now;

    places.dernierComplet = now;
    rampe.dernierComplet = now;

    places.completDemande = true;
    rampe.completDemande = true;

    materielPret = IR_Port_Init();

    if (!materielPret)
    {
        IR_Port_SignalerDefaut(
            IR_DEFAUT_MATERIEL,
            IR_INDICE_GLOBAL,
            true
        );
    }
}


/* ==========================================
   TACHE PRINCIPALE
   ========================================== */

void IR_Task(void)
{
    uint32_t now = IR_Port_Millis();

    for (uint8_t i = 0; i < IR_NB_CAPTEURS; ++i)
    {
        if (capteurs[i].valide &&
            (uint32_t)(
                now - capteurs[i].derniereLecture
            ) >= IR_AGE_MAX_MS)
        {
            DefautLecture(i);
        }
    }

    Acquisition(now);

    if (IR_MODE_TEST)
        return;

    bool placesValides = ToutesPlacesValides();

    if (placesValides != places.valide)
    {
        places.valide = placesValides;
        places.completDemande = true;
    }

    bool rampeValide =
        capteurs[IR_INDICE_RAMPE].valide;

    if (rampeValide != rampe.valide)
    {
        rampe.valide = rampeValide;
        rampe.completDemande = true;
    }

    Transmission(&places, false, now);

    Transmission(&rampe, true, now);
}


/* ==========================================
   DEMANDES CAN
   ========================================== */

void IR_ForcerTransmission(void)
{
    places.completDemande = true;
    rampe.completDemande = true;
}

void IR_TraiterDemandeCAN(uint8_t cible)
{
    if (cible == 0x01u || cible == 0xFFu)
    {
        places.completDemande = true;
    }

    if (cible == 0x02u || cible == 0xFFu)
    {
        rampe.completDemande = true;
    }
}


/* ==========================================
   CONSULTATION LOCALE
   ========================================== */

bool IR_ObtenirPresence(uint8_t i, bool *presence)
{
    if (i >= IR_NB_CAPTEURS ||
        presence == 0 ||
        !capteurs[i].valide)
    {
        return false;
    }

    *presence = capteurs[i].presence;

    return true;
}
