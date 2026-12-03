"""
Migration de données :
- Crée un contrat actif par défaut (ContratFormateur) pour chaque formateur existant
  sur la période de l'année scolaire active.
- Convertit les enregistrements Disponibilite existants en créneaux fixes EmploiFormateur
  (`bloque` -> `indisponible`, `disponible` / `prefere` -> `disponible`) et complète
  la grille des 24 créneaux pour préserver le fonctionnement des semaines existantes.
- Note : Les lignes Disponibilite historiques ne sont pas supprimées ; elles restent
  conservées en base en lecture seule à des fins d'historique/audit.
"""
from datetime import date
from django.db import migrations


def migrer_disponibilites_vers_emplois(apps, schema_editor):
    Professeur = apps.get_model('core', 'Professeur')
    Creneau = apps.get_model('core', 'Creneau')
    Disponibilite = apps.get_model('core', 'Disponibilite')
    AnneeScolaire = apps.get_model('core', 'AnneeScolaire')
    ContratFormateur = apps.get_model('core', 'ContratFormateur')
    EmploiFormateur = apps.get_model('core', 'EmploiFormateur')

    creneaux = list(Creneau.objects.all())
    if not creneaux or not Professeur.objects.exists():
        return

    annee_defaut = (
        AnneeScolaire.objects.filter(active=True).first()
        or AnneeScolaire.objects.first()
    )
    debut_defaut = annee_defaut.date_debut if annee_defaut else date(2025, 9, 8)
    fin_defaut = annee_defaut.date_fin if annee_defaut else date(2026, 6, 30)

    dispos_par_prof = {}
    for d in Disponibilite.objects.all():
        dispos_par_prof.setdefault(d.professeur_id, {})[d.creneau_id] = d.etat

    emplois_a_creer = []
    refs_utilisees = set(ContratFormateur.objects.values_list('reference', flat=True))

    for prof in Professeur.objects.all():
        annee_prof = None
        if prof.etablissement_id:
            annee_prof = (
                AnneeScolaire.objects.filter(
                    etablissement_id=prof.etablissement_id, active=True
                ).first()
                or AnneeScolaire.objects.filter(
                    etablissement_id=prof.etablissement_id
                ).first()
            )
        d_deb = annee_prof.date_debut if annee_prof else debut_defaut
        d_fin = annee_prof.date_fin if annee_prof else fin_defaut

        contrat = ContratFormateur.objects.filter(professeur_id=prof.id, statut='actif').first()
        if contrat is None:
            base_ref = f"CTR-{(prof.matricule or f'P{prof.id}').strip()}-{d_deb.year}"
            ref = base_ref[:60]
            idx = 2
            while ref in refs_utilisees:
                suffix = f"-{idx}"
                ref = f"{base_ref[:60 - len(suffix)]}{suffix}"
                idx += 1
            refs_utilisees.add(ref)
            contrat = ContratFormateur.objects.create(
                professeur_id=prof.id,
                etablissement_id=prof.etablissement_id,
                reference=ref,
                date_debut=d_deb,
                date_fin=d_fin,
                volume_horaire_hebdo=prof.heures_max_semaine or 30.0,
                statut='actif',
                notes="Contrat initial généré automatiquement lors de la migration des disponibilités.",
            )

        deja_creneaux = set(
            EmploiFormateur.objects.filter(professeur_id=prof.id, actif=True)
            .values_list('creneau_id', flat=True)
        )
        dispos_prof = dispos_par_prof.get(prof.id, {})

        for c in creneaux:
            if c.id in deja_creneaux:
                continue
            etat = dispos_prof.get(c.id)
            if etat == 'bloque':
                type_c = 'indisponible'
                lib = 'Migré depuis disponibilité (bloqué)'
            elif etat == 'prefere':
                type_c = 'disponible'
                lib = 'Migré depuis disponibilité (créneau préféré)'
            elif etat == 'disponible':
                type_c = 'disponible'
                lib = 'Migré depuis disponibilité'
            else:
                type_c = 'disponible'
                lib = 'Créneau libre initial (migration)'

            emplois_a_creer.append(
                EmploiFormateur(
                    professeur_id=prof.id,
                    contrat_id=contrat.id,
                    creneau_id=c.id,
                    type=type_c,
                    libelle=lib,
                    date_debut=d_deb,
                    date_fin=d_fin,
                    actif=True,
                )
            )

    if emplois_a_creer:
        EmploiFormateur.objects.bulk_create(emplois_a_creer, ignore_conflicts=True)


def annuler_migration_emplois(apps, schema_editor):
    EmploiFormateur = apps.get_model('core', 'EmploiFormateur')
    ContratFormateur = apps.get_model('core', 'ContratFormateur')
    EmploiFormateur.objects.filter(
        libelle__in=[
            'Migré depuis disponibilité (bloqué)',
            'Migré depuis disponibilité (créneau préféré)',
            'Migré depuis disponibilité',
            'Créneau libre initial (migration)',
        ]
    ).delete()
    ContratFormateur.objects.filter(
        notes="Contrat initial généré automatiquement lors de la migration des disponibilités."
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0022_alter_disponibilite_options_contratformateur_and_more'),
    ]

    operations = [
        migrations.RunPython(
            migrer_disponibilites_vers_emplois,
            reverse_code=annuler_migration_emplois,
        ),
    ]
