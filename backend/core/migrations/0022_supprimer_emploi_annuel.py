from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0021_emploi_annuel_contrats_origine'),
    ]

    operations = [
        migrations.DeleteModel(
            name='EmploiFormateurAnnuel',
        ),
    ]
