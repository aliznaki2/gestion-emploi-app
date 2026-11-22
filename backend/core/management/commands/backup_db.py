"""
Commande Django pour effectuer des sauvegardes sécurisées et automatisées de la base de données.
Usage: python manage.py backup_db
"""
import os
import shutil
from datetime import datetime
from django.core.management.base import BaseCommand
from django.conf import settings


class Command(BaseCommand):
    help = "Sauvegarde automatique et sécurisée de la base de données GestEmploi"

    def handle(self, *args, **options):
        backup_dir = os.path.join(settings.BASE_DIR, 'backups')
        os.makedirs(backup_dir, exist_ok=True)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')

        db_settings = settings.DATABASES['default']
        engine = db_settings['ENGINE']

        if 'sqlite3' in engine:
            db_path = db_settings['NAME']
            dest_file = os.path.join(backup_dir, f"backup_sqlite_{timestamp}.sqlite3")
            shutil.copy2(db_path, dest_file)
            self.stdout.write(self.style.SUCCESS(f"Sauvegarde SQLite réussie : {dest_file}"))
        elif 'mysql' in engine:
            dest_file = os.path.join(backup_dir, f"backup_mysql_{timestamp}.sql")
            db_name = db_settings['NAME']
            db_user = db_settings['USER']
            db_pass = db_settings['PASSWORD']
            db_host = db_settings.get('HOST', 'localhost')
            cmd = f"mysqldump -h {db_host} -u {db_user} -p{db_pass} {db_name} > {dest_file}"
            os.system(cmd)
            self.stdout.write(self.style.SUCCESS(f"Sauvegarde MySQL réussie : {dest_file}"))
        else:
            self.stdout.write(self.style.WARNING("Moteur de base de données non géré pour la sauvegarde automatique."))
