from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0022_supprimer_emploi_annuel'),
    ]

    operations = [
        migrations.AlterField(
            model_name='indisponibilite',
            name='type_cible',
            field=models.CharField(
                choices=[
                    ('groupe', 'Groupe'),
                    ('professeur', 'Formateur'),
                    ('salle', 'Salle'),
                    ('tous', 'Tous les groupes'),
                ],
                default='groupe',
                max_length=20,
                verbose_name='Cible',
            ),
        ),
        migrations.AddField(
            model_name='indisponibilite',
            name='salle',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='indisponibilites',
                to='core.salle',
                verbose_name='Salle',
            ),
        ),
    ]
