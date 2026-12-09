#include "ascenseur.h"
#include "hauteur.h"
#include "bras_can.h"

static StepperDriver *axe;
static TCA6416A_HandleTypeDef io;
typedef enum { ORIGINE, ATTENTE, DEPLACEMENT, AJUSTEMENT, TERMINE } Phase;
static Phase phase = TERMINE;
static const char *message = "Initialisation\r\n";
static uint32_t delai_max_ms, debut_origine, delai_origine_ms;
static const float impulsions_par_mm = 500.0f;
static const float limite_trajet_mm  = 350.0f;
static const float limite_origine_mm = 350.0f;
static const float vitesse_mm_s      = 1.0f;
static const float hauteurs_mm[3] = {0.0f, 150.0f, 300.0f};
static const uint8_t lecture_etage[3] = {0x06U, 0x05U, 0x03U};
// Colonnes : arrivee en descente, arrivee en montee. Valeurs signees.
// INT32_MIN = non calibre. Zero doit etre choisi explicitement.
static const int32_t correction_pas[3][2] = {
    {+300, INT32_MIN}, {+390, +540}, {INT32_MIN, +540}
};
// Amplitudes positives, zero = non calibre.
static const int32_t pas_soulever = 900;
static const int32_t pas_abaisser = 900;
static bool position_estimee;
static int32_t ecart_depuis_niveau;
static bool arrivee_en_montee;
static uint8_t etage_actuel;
static uint8_t etage_demande;
static uint32_t debut_trajet;

bool Ascenseur_OrigineRequise(void)
{
    return phase == TERMINE;
}

static bool bras_autorise_changement_etage(void)
{
    return !BrasCAN_EstVerrouille() && Bras_ObtenirDefaut() == 0 &&
           Bras_ObtenirPosition() == BRAS_RETRACTE_ESTIME;
}
static void ajuster_apres_capteur(uint8_t etage, bool montee)
{
    int32_t delta = correction_pas[etage][montee ? 1 : 0];
    etage_actuel = etage;
    phase = TERMINE;
    if (delta == INT32_MIN || !Hauteur_Referencer(hauteurs_mm[etage]) ||
        !Hauteur_DeplacerPas(delta, vitesse_mm_s)) {
        message = "Correction refusee | verifier calibration et course\r\n";
        return;
    }
    ecart_depuis_niveau = 0;
    position_estimee = delta != 0;
    phase = delta ? AJUSTEMENT : ATTENTE;
    debut_trajet = HAL_GetTick();
    message = delta ? "Correction en cours\r\n" : "Etage atteint\r\n";
}

void Ascenseur_Init(StepperDriver *moteur, I2C_HandleTypeDef *bus)
{
    axe = moteur;
    etage_actuel = 0;
    phase = TERMINE;
    HAL_StatusTypeDef etat_init =
         TCA6416A_Init(&io, bus, TCA6416A_ADDR_PWM);

     HAL_StatusTypeDef etat_gpio = etat_init;

     for (uint8_t pin = 0; pin < 3 && etat_gpio == HAL_OK; ++pin)
     {
         etat_gpio = TCA6416A_PinMode(&io, pin, TCA6416A_INPUT);
     }
    bool axe_pret = Hauteur_Init(axe, impulsions_par_mm, limite_trajet_mm, vitesse_mm_s, +1);
    uint8_t port_initial = 0;

    if (!axe_pret || etat_gpio != HAL_OK || limite_origine_mm <= 0.0f)
    {
        message = "Test bloque | verifier calibration et initialisation\r\n";
    }
    else if (TCA6416A_ReadPort(&io, 0, &port_initial) != HAL_OK)
    {
        message = "Test bloque | capteurs inaccessibles\r\n";
    }
    else
    {
        uint8_t capteurs = port_initial & 0x07U;

        delai_max_ms = (uint32_t)(1000.0f * limite_trajet_mm / vitesse_mm_s)
                            + 2000U;
        delai_origine_ms = (uint32_t)(1000.0f * limite_origine_mm / vitesse_mm_s)
                                + 2000U;

        if (capteurs == 0x06U)  // 110 : deja a l'etage 0
        {
            // Au demarrage, le capteur actif seul ne localise pas son front.
            if (correction_pas[0][0] == 0)
                ajuster_apres_capteur(0, false);
            else
                message = "Origine | depart hors du capteur 0 requis pour trouver le front\r\n";
        }
        else if (capteurs == 0x05U || capteurs == 0x03U || capteurs == 0x07U)
        {
        	if (!bras_autorise_changement_etage())
        	{
        	    message = "Origine refusee | bras non retracte ou etat inconnu\r\n";
        	    return;
        	}
            if (correction_pas[0][0] == INT32_MIN) {
                message = "Origine | correction descente 0 non calibree\r\n";
                return;
            }
            // Position absolue encore inconnue : descente relative en impulsions.
            int32_t pas_max = (int32_t)(limite_origine_mm * impulsions_par_mm + 0.5f);
            uint32_t frequence = (uint32_t)(vitesse_mm_s * impulsions_par_mm + 0.5f);

            if (pas_max > 0 && frequence > 0 &&
                    Stepper_SetFrequency(axe, frequence) &&
                    Stepper_Move(axe, -pas_max))
            {
                debut_origine = HAL_GetTick();
                Stepper_Update(axe);
                phase = ORIGINE;
                message = "Initialisation | descente vers etage 0\r\n";
            }
            else
            {
                message = "Test bloque | commande de descente refusee\r\n";
            }
        }
        else
        {
            message = "Test bloque | plusieurs capteurs actifs\r\n";
        }
    }
}
bool Ascenseur_DemanderEtage(uint8_t cible)
{
    if (!bras_autorise_changement_etage() || phase != ATTENTE || cible > 2U)
        return false;

    uint8_t port;
    if (TCA6416A_ReadPort(&io, 0, &port) != HAL_OK ||
        ((port & 0x07U) != lecture_etage[etage_actuel] &&
         !(position_estimee && (port & 0x07U) == 0x07U)))
    {
        message = "Depart refuse | verifier capteur de depart\r\n";
        return false;
    }
    if (cible == etage_actuel) {
        if (ecart_depuis_niveau == 0)
            return true;
        if (!bras_autorise_changement_etage() ||
            !Hauteur_DeplacerPas(-ecart_depuis_niveau, vitesse_mm_s))
            return false;
        ecart_depuis_niveau = 0;
        phase = AJUSTEMENT;
        debut_trajet = HAL_GetTick();
        return true;
    }

    if (!bras_autorise_changement_etage())
    {
        message = "Depart refuse | bras non retracte ou etat inconnu\r\n";
        return false;
    }

    bool monte = cible > etage_actuel;
    float borne = monte ? limite_trajet_mm : 0.0f;
    if (correction_pas[cible][monte ? 1 : 0] == INT32_MIN)
        return false;
    arrivee_en_montee = monte;
    if (!Hauteur_AllerA(borne, vitesse_mm_s))
    {
        Hauteur_Arreter();
        phase = TERMINE;
        message = "Arret | commande moteur refusee\r\n";
        return false;
    }
    etage_demande = cible;
    debut_trajet = HAL_GetTick();
    phase = DEPLACEMENT;
    message = monte ? "Montee en cours\r\n" : "Descente en cours\r\n";
    return true;
}

const char *Ascenseur_Message(void)
{
    return message;
}

void Ascenseur_Update(void)
{
    if (phase == AJUSTEMENT) {
        uint8_t port;
        bool lecture_ok = TCA6416A_ReadPort(&io, 0, &port) == HAL_OK;
        if (!lecture_ok || axe->fault || HAL_GetTick() - debut_trajet >= delai_max_ms ||
            ((port & 7U) != 7U && (port & 7U) != lecture_etage[etage_actuel])) {
            Hauteur_Arreter();
            phase = TERMINE;
            message = "Ajustement interrompu | reference perdue\r\n";
            return;
        }
        Hauteur_Update();
        if (!Hauteur_EnMouvement()) {
            phase = axe->fault ? TERMINE : ATTENTE;
            message = axe->fault ? "Defaut axe\r\n" : "Position estimee atteinte\r\n";
        }
        return;
    }
    if (phase == ORIGINE)
    {
        uint8_t port = 0;
        const char *erreur = NULL;

        if (TCA6416A_ReadPort(&io, 0, &port) != HAL_OK)
        {
            erreur = "Arret origine | communication I2C perdue\r\n";
        }
        else if (axe->fault)
        {
            erreur = "Arret origine | defaut moteur\r\n";
        }
        else
        {
            uint8_t capteurs = port & 0x07U;

            if (capteurs == 0x06U)  // 110 : seul le capteur 0 detecte le chariot
            {
                Stepper_Stop(axe);

                ajuster_apres_capteur(0, false);
            }
            else if (capteurs != 0x07U && capteurs != 0x05U && capteurs != 0x03U)
            {
                erreur = "Arret origine | plusieurs capteurs actifs\r\n";
            }
            else if (Stepper_IsFinished(axe))
            {
                erreur = "Arret origine | distance atteinte sans voir etage 0\r\n";
            }
            else if (HAL_GetTick() - debut_origine >= delai_origine_ms)
            {
                erreur = "Arret origine | temps de descente depasse\r\n";
            }
        }

        if (erreur != NULL)
        {
            Stepper_Stop(axe);
            phase = TERMINE;
            message = erreur;
        }
    }
    if (phase == DEPLACEMENT)
    {
        uint8_t port = 0;
        const char *erreur = NULL;
        bool arrive = false;

        if (TCA6416A_ReadPort(&io, 0, &port) != HAL_OK)
        {
            erreur = "Arret | lecture I2C impossible\r\n";
        }
        else if (axe->fault)
        {
            erreur = "Arret | defaut moteur\r\n";
        }
        else
        {
            uint8_t lecture = port & 0x07U;

            if (lecture == lecture_etage[etage_demande])
                arrive = true;
            else if (lecture != lecture_etage[etage_actuel] && lecture != 0x07U &&
                    !(lecture == lecture_etage[1] &&
                      ((etage_actuel == 0 && etage_demande == 2) ||
                       (etage_actuel == 2 && etage_demande == 0))))
                erreur = "Arret | capteur inattendu sur le trajet\r\n";
        }

        if (!arrive && erreur == NULL)
        {
            Hauteur_Update();

            if (!Hauteur_EnMouvement())
                erreur = "Arret | trajet termine sans voir le capteur cible\r\n";
            else if (HAL_GetTick() - debut_trajet >= delai_max_ms)
                erreur = "Arret | delai de trajet depasse\r\n";
        }

        if (arrive || erreur != NULL)
        {
            Hauteur_Arreter();

            if (arrive)
            {
                ajuster_apres_capteur(etage_demande, arrivee_en_montee);
            }
            else
            {
                phase = TERMINE;
                message = erreur;
            }
        }
    }
}

uint8_t Ascenseur_LirePosition(uint8_t *etage)
{
    uint8_t port;

    if (etage == NULL || phase != ATTENTE || axe->fault)
        return false;

    if (TCA6416A_ReadPort(&io, 0, &port) != HAL_OK)
        return false;

    if ((port & 7U) != lecture_etage[etage_actuel] &&
        !(position_estimee && (port & 7U) == 7U))
        return 0;
    *etage = etage_actuel;
    return position_estimee ? 1U : 2U;
}

bool Ascenseur_LireEtageConfirme(uint8_t *etage)
{
    return Ascenseur_LirePosition(etage) == 2U;
}

bool Ascenseur_MouvementCourt(bool monter)
{
    uint8_t etage;
    int32_t amplitude = monter ? pas_soulever : pas_abaisser;
    // Une seule course relative par alignement dans le cycle de dépôt.
    if (ecart_depuis_niveau != 0 || Bras_ObtenirDefaut() != 0)
        return false;
    if (Bras_ObtenirPosition() != BRAS_DEPLOYE_ESTIME || BrasCAN_EstVerrouille() || amplitude <= 0 || !Ascenseur_LirePosition(&etage))
        return false;
    if (!Hauteur_DeplacerPas(monter ? amplitude : -amplitude, vitesse_mm_s))
        return false;
    ecart_depuis_niveau += monter ? amplitude : -amplitude;
    position_estimee = true;
    phase = AJUSTEMENT;
    debut_trajet = HAL_GetTick();
    return true;
}

bool Ascenseur_DeplacementEnCours(void)
{
    return phase == ORIGINE || phase == DEPLACEMENT || phase == AJUSTEMENT;
}

bool Ascenseur_Interrompre(void)
{
    if (phase != ORIGINE && !Ascenseur_DeplacementEnCours())
        return false;

    if (phase == ORIGINE)
        Stepper_Stop(axe);
    else
        Hauteur_Arreter();

    phase = TERMINE;
    message = "Trajet interrompu | refaire l'origine avant le prochain trajet\r\n";
    return true;
}
