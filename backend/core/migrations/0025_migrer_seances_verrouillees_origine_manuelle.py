"""
Migration de données :
Les séances déjà marquées ``verrouillee=True`` reçoivent ``origine='manuelle'``
afin de préserver toutes les saisies/verrouillages manuels existants.
"""
from django.db import migrations


def marquer_seances_verrouillees_manuelles(apps, schema_editor):
    Seance = apps.get_model('core', 'Seance')
    Seance.objects.filter(verrouillee=True).update(origine='manuelle')


def annuler_origine_manuelle(apps, schema_editor):
    Seance = apps.get_model('core', 'Seance')
    Seance.objects.filter(origine='manuelle').update(origine='auto')


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0024_seance_origine'),
    ]

    operations = [
        migrations.RunPython(
            marquer_seances_verrouillees_manuelles,
            reverse_code=annuler_origine_manuelle,
        ),
    ]
