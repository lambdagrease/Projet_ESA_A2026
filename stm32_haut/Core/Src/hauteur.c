#include "hauteur.h"
#include <math.h>
#include <stdint.h>

static StepperDriver *axe;
static double pas_par_mm;
static float limite_mm;
static float vitesse_max;
static int sens;
static bool reference_valide;
static bool en_cours;
static int32_t position_pas;
static int32_t cible_pas;

bool Hauteur_Init(StepperDriver *moteur, float impulsions_par_mm,
                  float course_mm, float vitesse_max_mm_s, int sens_montee)
{
    if (en_cours || !moteur || !moteur->timer || !moteur->dirPort ||
        moteur->moving || moteur->queueCount || moteur->fault ||
        !isfinite(impulsions_par_mm) || impulsions_par_mm <= 0 ||
        !isfinite(course_mm) || course_mm <= 0 ||
        (double)course_mm * impulsions_par_mm > INT32_MAX ||
        !isfinite(vitesse_max_mm_s) || vitesse_max_mm_s <= 0 ||
        (sens_montee != 1 && sens_montee != -1))
        return false;

    axe = moteur;
    pas_par_mm = impulsions_par_mm;
    limite_mm = course_mm;
    vitesse_max = vitesse_max_mm_s;
    sens = sens_montee;
    reference_valide = false;
    return true;
}

static bool position_valide(float mm)
{
    return isfinite(mm) && mm >= 0 && mm <= limite_mm;
}

static int32_t convertir_en_pas(float mm)
{
    return (int32_t)((double)mm * pas_par_mm + 0.5);
}

bool Hauteur_Referencer(float position_mm)
{
    if (!axe || axe->fault || en_cours || !position_valide(position_mm))
        return false;
    position_pas = convertir_en_pas(position_mm);
    reference_valide = true;
    return true;
}

bool Hauteur_AllerA(float cible_mm, float vitesse_mm_s)
{
    if (!reference_valide || en_cours || axe->fault || !position_valide(cible_mm) ||
        !isfinite(vitesse_mm_s) || vitesse_mm_s <= 0 || vitesse_mm_s > vitesse_max)
        return false;

    return Hauteur_DeplacerPas(convertir_en_pas(cible_mm) - position_pas, vitesse_mm_s);
}

bool Hauteur_DeplacerPas(int32_t delta, float vitesse_mm_s)
{
    if (!axe || !reference_valide || en_cours || axe->fault ||
        !isfinite(vitesse_mm_s) || vitesse_mm_s <= 0 || vitesse_mm_s > vitesse_max)
        return false;
    int64_t destination = (int64_t)position_pas + delta;
    if (destination < 0 || destination > convertir_en_pas(limite_mm))
        return false;
    if (delta == 0)
        return true;

    double hz = vitesse_mm_s * pas_par_mm;
    if (hz < 1 || hz > 100000)
        return false;
    if (!Stepper_SetFrequency(axe, (uint32_t)(hz + 0.5)) ||
        !Stepper_Move(axe, sens * delta))
        return false;

    cible_pas = destination;
    en_cours = true;
    Stepper_Update(axe);
    if (axe->fault) {
        Hauteur_Arreter();
        return false;
    }
    return true;
}

void Hauteur_Update(void)
{
    if (!axe || !en_cours)
        return;
    if (axe->fault) {
        Hauteur_Arreter();
    } else if (Stepper_IsFinished(axe)) {
        position_pas = cible_pas;
        en_cours = false;
    }
}

bool Hauteur_EnMouvement(void)
{
    return en_cours;
}

void Hauteur_Arreter(void)
{
    if (axe)
        Stepper_Stop(axe);
    en_cours = false;
    reference_valide = false;
}
