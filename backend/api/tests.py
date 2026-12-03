"""
Tests unitaires et d'API REST pour les endpoints DRF.
"""
from unittest import mock
from django.urls import reverse
from rest_framework.test import APITestCase
from rest_framework import status
from core.models import Utilisateur, Semaine, Seance
from solver.services import GenerateurEmploiDuTemps


class ApiTimetableTestCase(APITestCase):

    def setUp(self):
        from django.core.management import call_command
        call_command('init_data')

        self.admin_user = Utilisateur.objects.get(username='admin')
        self.prof_user = Utilisateur.objects.get(username='prof_alami')
        self.stagiaire_user = Utilisateur.objects.get(username='stagiaire_dev101')
        self.semaine_1 = Semaine.objects.get(numero=1)

    def test_01_authentification_jwt(self):
        """Vérifie l'authentification et l'obtention du token JWT."""
        url = reverse('token_obtain_pair')
        response = self.client.post(url, {'username': 'admin', 'password': 'admin123'})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)

    def test_02_generation_endpoint(self):
        """Vérifie le déclenchement de la génération via l'API REST."""
        self.client.force_authenticate(user=self.admin_user)
        url = reverse('generation_list_create')
        data = {
            'semaine_id': self.semaine_1.id,
            'max_time_seconds': 30,
        }
        with mock.patch('api.views.threading.Thread') as faux_thread:
            response = self.client.post(url, data, format='json')
        faux_thread.return_value.start.assert_called_once()
        # La génération est asynchrone : l'API accepte la demande (202) et renvoie la tâche
        # à interroger ; le calcul lui-même est couvert par les tests du solveur.
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertIn('id', response.data)
        self.assertEqual(response.data['semaine'], self.semaine_1.id)

    def test_03_permissions_seances(self):
        """
        Vérifie que les formateurs et stagiaires ne voient que les séances validées.
        """
        # Générer des séances au statut brouillon
        generateur = GenerateurEmploiDuTemps(semaine_id=self.semaine_1.id)
        generateur.executer(max_time_seconds=30)

        # L'admin voit les brouillons
        self.client.force_authenticate(user=self.admin_user)
        url = reverse('seance-list')
        resp_admin = self.client.get(f"{url}?semaine={self.semaine_1.id}")
        self.assertEqual(resp_admin.status_code, status.HTTP_200_OK)
        count_admin = len(resp_admin.data.get('results', resp_admin.data))
        self.assertGreater(count_admin, 0)

        # Le formateur ne voit aucun brouillon
        self.client.force_authenticate(user=self.prof_user)
        resp_prof = self.client.get(f"{url}?semaine={self.semaine_1.id}")
        self.assertEqual(resp_prof.status_code, status.HTTP_200_OK)
        count_prof = len(resp_prof.data.get('results', resp_prof.data))
        self.assertEqual(count_prof, 0, "Le formateur ne doit pas voir les séances au statut brouillon.")

        # L'admin valide la semaine
        self.client.force_authenticate(user=self.admin_user)
        valider_url = reverse('valider_semaine', kwargs={'semaine_id': self.semaine_1.id})
        resp_val = self.client.post(valider_url, {'confirmer': True})
        self.assertEqual(resp_val.status_code, status.HTTP_200_OK)
        self.assertTrue(resp_val.data['succes'])

        # Après validation, le formateur Alami voit ses séances validées
        self.client.force_authenticate(user=self.prof_user)
        resp_prof_after = self.client.get(f"{url}?semaine={self.semaine_1.id}")
        count_prof_after = len(resp_prof_after.data.get('results', resp_prof_after.data))
        self.assertGreater(count_prof_after, 0, "Le formateur doit voir ses séances validées.")


class EmploiFormateurContratApiTestCase(APITestCase):
    """Tests RBAC, CRUD contrat/emploi fixe, audit log, compat HTTP 422 et migration."""

    def setUp(self):
        from django.core.management import call_command
        call_command('init_data', verbosity=0)
        self.admin_user = Utilisateur.objects.get(username='admin')
        self.prof_user = Utilisateur.objects.get(username='prof_alami')
        self.stagiaire_user = Utilisateur.objects.get(username='stagiaire_dev101')
        self.semaine_1 = Semaine.objects.get(numero=1)

    def test_admin_crud_contrat_et_emploi_grille_avec_audit(self):
        from core.models import ActivityLog, ContratFormateur, Creneau, EmploiFormateur, Professeur

        prof = Professeur.objects.get(matricule='M1001')
        self.client.force_authenticate(user=self.admin_user)

        # Création d'un contrat supplémentaire
        r_ctr = self.client.post(
            '/api/contrats-formateurs/',
            {
                'professeur': prof.id,
                'reference': 'CTR-TEST-2026',
                'date_debut': '2025-09-08',
                'date_fin': '2026-06-30',
                'volume_horaire_hebdo': 25.0,
                'statut': 'actif',
            },
            format='json',
        )
        self.assertEqual(r_ctr.status_code, status.HTTP_201_CREATED, r_ctr.content)
        ctr_id = r_ctr.json()['id']

        # Sauvegarde d'une grille pour la semaine 1
        creneaux = list(Creneau.objects.order_by('jour', 'numero_seance'))
        items = [
            {
                'creneau_id': c.id,
                'type': 'indisponible' if c.jour == 6 else ('cours' if (c.jour == 1 and c.numero_seance == 1) else 'disponible'),
                'libelle': 'Congé samedi' if c.jour == 6 else ('Cours BTS' if (c.jour == 1 and c.numero_seance == 1) else ''),
            }
            for c in creneaux
        ]
        r_grille = self.client.post(
            '/api/emplois-formateurs/grille/',
            {
                'professeur_id': prof.id,
                'contrat_id': ctr_id,
                'semaine_id': self.semaine_1.id,
                'creneaux': items,
            },
            format='json',
        )
        self.assertEqual(r_grille.status_code, status.HTTP_200_OK, r_grille.content)
        self.assertTrue(r_grille.json()['succes'])
        self.assertEqual(
            EmploiFormateur.objects.filter(
                professeur=prof,
                contrat_id=ctr_id,
                date_debut=self.semaine_1.date_debut,
                date_fin=self.semaine_1.date_fin,
                actif=True,
            ).count(),
            24,
        )

        # Audit logs enregistrés
        self.assertTrue(ActivityLog.objects.filter(entite='ContratFormateur', action='CREATION').exists())
        self.assertTrue(ActivityLog.objects.filter(entite='EmploiFormateur', action='MODIFICATION').exists())

        # Suppression du contrat créé
        r_del = self.client.delete(f'/api/contrats-formateurs/{ctr_id}/')
        self.assertEqual(r_del.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(ContratFormateur.objects.filter(pk=ctr_id).exists())

    def test_permissions_formateur_lecture_seule_et_interdiction_ecriture(self):
        from core.models import Creneau, Disponibilite, EmploiFormateur, Professeur

        prof_alami = Professeur.objects.get(matricule='M1001')
        prof_autre = Professeur.objects.get(matricule='M1002')
        creneau = Creneau.objects.first()

        # Formateur connecté : peut lire ses propres emplois et contrats
        self.client.force_authenticate(user=self.prof_user)
        r_get = self.client.get(f'/api/emplois-formateurs/?semaine={self.semaine_1.id}')
        self.assertEqual(r_get.status_code, status.HTTP_200_OK)
        self.assertTrue(all(e['professeur'] == prof_alami.id for e in r_get.json()))

        # Tentative de lecture des données d'un autre formateur via compat disponibilites -> 403
        r_other = self.client.get(f'/api/disponibilites?professeur={prof_autre.id}')
        self.assertEqual(r_other.status_code, status.HTTP_403_FORBIDDEN)

        # Tentative d'écriture par le formateur sur tous les endpoints -> 403
        self.assertEqual(
            self.client.post(
                '/api/emplois-formateurs/',
                {
                    'professeur': prof_alami.id,
                    'creneau': creneau.id,
                    'type': 'disponible',
                    'date_debut': '2025-09-08',
                    'date_fin': '2025-09-13',
                },
                format='json',
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                '/api/emplois-formateurs/grille/',
                {'professeur_id': prof_alami.id, 'semaine_id': self.semaine_1.id, 'creneaux': []},
                format='json',
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                '/api/contrats-formateurs/',
                {
                    'professeur': prof_alami.id,
                    'reference': 'HACK-01',
                    'date_debut': '2025-09-08',
                    'date_fin': '2026-06-30',
                },
                format='json',
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.put(
                '/api/disponibilites',
                {'professeur_id': prof_alami.id, 'disponibilites': [{'creneau_id': creneau.id, 'etat': 'bloque'}]},
                format='json',
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                '/api/indisponibilites',
                {'type_cible': 'professeur', 'professeur_id': prof_alami.id, 'type_periode': 'semaine', 'semaine_id': self.semaine_1.id},
                format='json',
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertFalse(Disponibilite.objects.filter(professeur=prof_alami, etat='bloque').exists())

        # Anonyme non authentifié : ne peut jamais modifier -> 401
        self.client.force_authenticate(user=None)
        self.assertEqual(
            self.client.put(
                '/api/disponibilites',
                {'professeur_id': prof_alami.id, 'disponibilites': []},
                format='json',
            ).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(EmploiFormateur.objects.filter(professeur=prof_alami).count(), 24)

    def test_generation_compat_retourne_422_sans_500_si_emploi_non_configure(self):
        from core.models import EmploiFormateur, Professeur

        prof = Professeur.objects.get(matricule='M1001')
        EmploiFormateur.objects.filter(professeur=prof).delete()

        self.client.force_authenticate(user=self.admin_user)
        resp = self.client.post(f'/api/generer/{self.semaine_1.id}', {}, format='json')
        self.assertEqual(resp.status_code, 422, resp.content)
        data = resp.json()
        self.assertFalse(data['succes'])
        self.assertIn('emploi non configuré', data['message'].lower())

    def test_migration_disponibilites_existantes_vers_emplois(self):
        import importlib
        from django.apps import apps as django_apps
        from core.models import ContratFormateur, Disponibilite, EmploiFormateur, Professeur

        migration_mod = importlib.import_module('core.migrations.0023_migrer_disponibilites_vers_emplois')
        prof_vac = Professeur.objects.get(matricule='M1004')

        # Simuler un état pré-migration : supprimer les emplois/contrats existants de M1004
        # tout en conservant ses Disponibilite (4 créneaux bloqués le samedi)
        EmploiFormateur.objects.filter(professeur=prof_vac).delete()
        ContratFormateur.objects.filter(professeur=prof_vac).delete()
        self.assertEqual(Disponibilite.objects.filter(professeur=prof_vac, etat='bloque').count(), 4)

        migration_mod.migrer_disponibilites_vers_emplois(django_apps, None)

        self.assertTrue(ContratFormateur.objects.filter(professeur=prof_vac, statut='actif').exists())
        emplois_migr = EmploiFormateur.objects.filter(professeur=prof_vac, actif=True)
        self.assertEqual(emplois_migr.count(), 24)
        self.assertEqual(emplois_migr.filter(type='indisponible').count(), 4)
        self.assertEqual(emplois_migr.filter(type='disponible').count(), 20)
        # Les données historiques Disponibilite sont conservées
        self.assertEqual(Disponibilite.objects.filter(professeur=prof_vac, etat='bloque').count(), 4)


class SeanceManuelleApiTestCase(APITestCase):
    """Tests API CRUD, verrouillage, déverrouillage, validations et migration des séances manuelles."""

    def setUp(self):
        from django.core.management import call_command
        call_command('init_data', verbosity=0)
        self.admin_user = Utilisateur.objects.get(username='admin')
        self.prof_user = Utilisateur.objects.get(username='prof_alami')
        self.stagiaire_user = Utilisateur.objects.get(username='stagiaire_dev101')
        self.semaine_1 = Semaine.objects.get(numero=1)

    def _get_base_objects(self):
        from core.models import Creneau, Groupe, Module, Professeur, Salle, UniteEnseignement
        groupe = Groupe.objects.get(code='DEV101')
        mod = Module.objects.get(code='M102')
        unite = UniteEnseignement.objects.filter(module=mod, unite_groupes__groupe=groupe).first()
        prof = Professeur.objects.get(matricule='M1001')
        salle = Salle.objects.get(nom='Lab Info 1')
        creneau = Creneau.objects.get(jour=1, numero_seance=1)
        return groupe, unite, prof, salle, creneau

    def test_creation_edition_deverrouillage_et_conservation_vider_et_generer(self):
        from core.models import ActivityLog, Creneau

        groupe, unite, prof, salle, creneau = self._get_base_objects()
        self.client.force_authenticate(user=self.admin_user)

        # 1. Création manuelle -> force origine='manuelle' & verrouillee=True même si auto envoyé
        r_create = self.client.post(
            '/api/seances',
            {
                'semaine_id': self.semaine_1.id,
                'unite_id': unite.id,
                'creneau_id': creneau.id,
                'salle_id': salle.id,
                'professeur_id': prof.id,
                'groupes_ids': [groupe.id],
                'mode': 'presentiel',
                'nature': 'simple',
                'statut': 'brouillon',
                'origine': 'auto',
                'verrouillee': False,
            },
            format='json',
        )
        self.assertEqual(r_create.status_code, status.HTTP_201_CREATED, r_create.content)
        data = r_create.json()
        sid = data['id']
        self.assertEqual(data['origine'], 'manuelle')
        self.assertTrue(data['verrouillee'])
        self.assertTrue(ActivityLog.objects.filter(entite='SeanceManuelle', action='CREATION').exists())

        # 2. Vider la semaine ne supprime pas la séance manuelle
        r_vider = self.client.post(f'/api/vider-semaine/{self.semaine_1.id}', {}, format='json')
        self.assertEqual(r_vider.status_code, status.HTTP_200_OK)
        self.assertTrue(Seance.objects.filter(pk=sid).exists())

        # 3. Générer la semaine conserve la séance manuelle intacte
        r_gen = self.client.post(f'/api/generer/{self.semaine_1.id}', {}, format='json')
        self.assertEqual(r_gen.status_code, status.HTTP_200_OK, r_gen.content)
        self.assertEqual(r_gen.json()['seances_manuelles_conservees'], 1)
        self.assertTrue(Seance.objects.filter(pk=sid, creneau=creneau, origine='manuelle').exists())

        # 4. Déplacement/modification d'une séance automatique la passe en manuelle + verrouillée
        auto_seance = Seance.objects.filter(semaine=self.semaine_1, origine='auto').first()
        self.assertIsNotNone(auto_seance)
        r_edit = self.client.patch(
            f'/api/seances/{auto_seance.id}',
            {'nature': 'simple'},
            format='json',
        )
        self.assertEqual(r_edit.status_code, status.HTTP_200_OK, r_edit.content)
        auto_seance.refresh_from_db()
        self.assertEqual(auto_seance.origine, 'manuelle')
        self.assertTrue(auto_seance.verrouillee)

        # 5. Déverrouillage explicite rend la séance à nouveau régénérable
        r_unlock = self.client.post(f'/api/seances/{auto_seance.id}/deverrouiller', {}, format='json')
        self.assertEqual(r_unlock.status_code, status.HTTP_200_OK, r_unlock.content)
        auto_seance.refresh_from_db()
        self.assertEqual(auto_seance.origine, 'auto')
        self.assertFalse(auto_seance.verrouillee)

        # Et vider-semaine supprime maintenant la séance déverrouillée tout en gardant `sid`
        self.client.post(f'/api/vider-semaine/{self.semaine_1.id}', {}, format='json')
        self.assertFalse(Seance.objects.filter(pk=auto_seance.id).exists())
        self.assertTrue(Seance.objects.filter(pk=sid).exists())

    def test_validations_creation_manuelle_emploi_indisponible_plafond_et_conflits(self):
        from core.models import ContratFormateur, Creneau, EmploiFormateur, Indisponibilite, Salle

        groupe, unite, prof, salle, creneau = self._get_base_objects()
        self.client.force_authenticate(user=self.admin_user)

        # A. Créneau marqué 'indisponible' dans EmploiFormateur -> 400 avec details
        EmploiFormateur.objects.filter(professeur=prof, creneau=creneau).update(
            type=EmploiFormateur.TYPE_INDISPONIBLE, libelle='Formation interne'
        )
        r_indispo = self.client.post(
            '/api/seances',
            {
                'semaine_id': self.semaine_1.id,
                'unite_id': unite.id,
                'creneau_id': creneau.id,
                'salle_id': salle.id,
                'professeur_id': prof.id,
                'groupes_ids': [groupe.id],
            },
            format='json',
        )
        self.assertEqual(r_indispo.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('indisponible', ' '.join(r_indispo.json().get('details', [])).lower())

        # Remet disponible
        EmploiFormateur.objects.filter(professeur=prof, creneau=creneau).update(
            type=EmploiFormateur.TYPE_DISPONIBLE, libelle=''
        )

        # B. Plafond contractuel dépassé (volume_horaire_hebdo = 0h) -> 400
        ContratFormateur.objects.filter(professeur=prof).update(volume_horaire_hebdo=0.0)
        r_plafond = self.client.post(
            '/api/seances',
            {
                'semaine_id': self.semaine_1.id,
                'unite_id': unite.id,
                'creneau_id': creneau.id,
                'salle_id': salle.id,
                'professeur_id': prof.id,
                'groupes_ids': [groupe.id],
            },
            format='json',
        )
        self.assertEqual(r_plafond.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('plafond', ' '.join(r_plafond.json().get('details', [])).lower())
        ContratFormateur.objects.filter(professeur=prof).update(volume_horaire_hebdo=30.0)

        # C. Indisponibilité groupe -> 400
        ind = Indisponibilite.objects.create(
            type_cible=Indisponibilite.TYPE_CIBLE_GROUPE,
            groupe=groupe,
            type_periode=Indisponibilite.TYPE_PERIODE_JOUR,
            semaine=self.semaine_1,
            jour=creneau.jour,
            motif='Sortie entreprise',
            actif=True,
        )
        r_grp_ind = self.client.post(
            '/api/seances',
            {
                'semaine_id': self.semaine_1.id,
                'unite_id': unite.id,
                'creneau_id': creneau.id,
                'salle_id': salle.id,
                'professeur_id': prof.id,
                'groupes_ids': [groupe.id],
            },
            format='json',
        )
        self.assertEqual(r_grp_ind.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('indisponible', ' '.join(r_grp_ind.json().get('details', [])).lower())
        ind.delete()

        # D. Création réussie puis tentative de double occupation de la même salle sur ce créneau -> 400
        r_ok = self.client.post(
            '/api/seances',
            {
                'semaine_id': self.semaine_1.id,
                'unite_id': unite.id,
                'creneau_id': creneau.id,
                'salle_id': salle.id,
                'professeur_id': prof.id,
                'groupes_ids': [groupe.id],
            },
            format='json',
        )
        self.assertEqual(r_ok.status_code, status.HTTP_201_CREATED, r_ok.content)

        # Double occupation de la même salle physique -> 400
        from core.models import Groupe, Professeur, UniteEnseignement
        salle_teams = Salle.objects.get(nom='Teams Distanciel')
        g_dev102 = Groupe.objects.get(code='DEV102')
        prof_mansouri = Professeur.objects.get(matricule='M1002')
        ue_dev102 = UniteEnseignement.objects.filter(unite_groupes__groupe=g_dev102).first()
        r_salle_conflit = self.client.post(
            '/api/seances',
            {
                'semaine_id': self.semaine_1.id,
                'unite_id': ue_dev102.id,
                'creneau_id': creneau.id,
                'salle_id': salle.id,
                'professeur_id': prof_mansouri.id,
                'groupes_ids': [g_dev102.id],
                'mode': 'presentiel',
            },
            format='json',
        )
        self.assertEqual(r_salle_conflit.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(r_salle_conflit.json().get('details'))

        # Salle virtuelle Teams ne bloque pas deux séances distancielles sur le même créneau
        r_team_ok = self.client.post(
            '/api/seances',
            {
                'semaine_id': self.semaine_1.id,
                'unite_id': ue_dev102.id,
                'creneau_id': creneau.id,
                'salle_id': salle_teams.id,
                'professeur_id': prof_mansouri.id,
                'groupes_ids': [g_dev102.id],
                'mode': 'distance',
            },
            format='json',
        )
        self.assertEqual(r_team_ok.status_code, status.HTTP_201_CREATED, r_team_ok.content)

    def test_permissions_seance_manuelle_et_migration_0025(self):
        import importlib
        from django.apps import apps as django_apps

        groupe, unite, prof, salle, creneau = self._get_base_objects()

        # Formateur & stagiaire -> 403 ; Anonyme -> 401
        for user, expected in (
            (self.prof_user, status.HTTP_403_FORBIDDEN),
            (self.stagiaire_user, status.HTTP_403_FORBIDDEN),
            (None, status.HTTP_401_UNAUTHORIZED),
        ):
            self.client.force_authenticate(user=user)
            r = self.client.post(
                '/api/seances',
                {
                    'semaine_id': self.semaine_1.id,
                    'unite_id': unite.id,
                    'creneau_id': creneau.id,
                    'salle_id': salle.id,
                    'professeur_id': prof.id,
                    'groupes_ids': [groupe.id],
                },
                format='json',
            )
            self.assertEqual(r.status_code, expected)

        # Déverrouiller interdit au formateur & stagiaire -> 403
        s = Seance.objects.create(
            semaine=self.semaine_1,
            unite=unite,
            creneau=creneau,
            salle=salle,
            professeur=prof,
            origine='auto',
            verrouillee=True,
        )
        self.client.force_authenticate(user=self.prof_user)
        self.assertEqual(
            self.client.post(f'/api/seances/{s.pk}/deverrouiller', {}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Migration 0025 : bascule toute séance verrouillee=True vers origine='manuelle'
        Seance.objects.filter(pk=s.pk).update(origine='auto', verrouillee=True)
        mod_0025 = importlib.import_module('core.migrations.0025_migrer_seances_verrouillees_origine_manuelle')
        mod_0025.marquer_seances_verrouillees_manuelles(django_apps, None)
        s.refresh_from_db()
        self.assertEqual(s.origine, Seance.ORIGINE_MANUELLE)

    def test_stats_compat_expose_previsions_par_groupe(self):
        from core.models import Groupe

        g_dev101 = Groupe.objects.get(code='DEV101')
        self.client.force_authenticate(user=self.admin_user)
        resp = self.client.get(f'/api/stats/{self.semaine_1.id}')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        payload = resp.json()
        for cle in ('total', 'brouillon', 'valide', 'groupes_actifs',
                    'objectif_min_h', 'objectif_max_h', 'heures_prevues_par_groupe', 'groupes_indisponibles'):
            self.assertIn(cle, payload)
        self.assertIn(str(g_dev101.id), payload['heures_prevues_par_groupe'])
        self.assertGreater(payload['heures_prevues_par_groupe'][str(g_dev101.id)], 0)



