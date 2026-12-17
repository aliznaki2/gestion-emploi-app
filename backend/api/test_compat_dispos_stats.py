"""Tests des endpoints de compatibilité : contrats, disponibilités, stats groupes."""
import json

from django.core.management import call_command
from django.test import TestCase

from core.models import (
    Creneau, Groupe, Professeur, Salle, Seance,
    SeanceGroupe, Semaine, UniteEnseignement, Utilisateur,
)


class CompatDisposStatsTestCase(TestCase):
    def setUp(self):
        call_command('init_data', verbosity=0)
        self.admin = Utilisateur.objects.get(username='admin')
        self.prof_user = Utilisateur.objects.get(username='prof_alami')
        self.prof = Professeur.objects.get(matricule='M1001')
        self.semaine = Semaine.objects.get(numero=1)
        self.groupe = Groupe.objects.get(code='DEV101')
        self.creneau = Creneau.objects.get(jour=1, numero_seance=1)

    def _json(self, method, url, data=None):
        if data is None:
            return getattr(self.client, method)(url)
        return getattr(self.client, method)(
            url, data=json.dumps(data), content_type='application/json'
        )

    # ─── Indisponibilités & contrat ──────────────────────────────────────────
    def test_indisponibilites_contrat_et_garde_admin(self):
        payload = {
            'type_cible': 'professeur',
            'professeur_id': self.prof.id,
            'type_periode': 'jour',
            'semaine_id': self.semaine.id,
            'jour': 2,
            'motif': 'Formation',
            'contrat_reference': 'CTR-2026-020',
        }
        resp = self._json('post', '/api/indisponibilites', payload)
        self.assertEqual(resp.status_code, 201, resp.content)
        ind = resp.json()
        self.assertEqual(ind['contrat_reference'], 'CTR-2026-020')

        resp = self.client.get(f'/api/indisponibilites?professeur={self.prof.id}')
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(any(i['id'] == ind['id'] for i in resp.json()))

        self.client.force_login(self.prof_user)
        resp = self._json('post', '/api/indisponibilites', payload)
        self.assertEqual(resp.status_code, 403)
        resp = self._json(
            'put', f"/api/indisponibilites/{ind['id']}", {'contrat_reference': 'X'}
        )
        self.assertEqual(resp.status_code, 403)
        resp = self.client.delete(f"/api/indisponibilites/{ind['id']}")
        self.assertEqual(resp.status_code, 403)

        self.client.force_login(self.admin)
        resp = self._json(
            'put', f"/api/indisponibilites/{ind['id']}",
            {'contrat_reference': 'CTR-2026-021', 'motif': 'Formation continue'},
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json()['contrat_reference'], 'CTR-2026-021')

    def test_indisponibilite_salle_et_validation(self):
        salle = Salle.objects.get(nom='Salle 101')
        autre_salle = Salle.objects.get(nom='Salle 102')
        payload = {
            'type_cible': 'salle',
            'salle_id': salle.id,
            'type_periode': 'jour',
            'semaine_id': self.semaine.id,
            'jour': 3,
            'motif': 'Travaux',
            'contrat_reference': 'CTR-2026-022',
        }
        resp = self._json('post', '/api/indisponibilites', payload)
        self.assertEqual(resp.status_code, 201, resp.content)
        ind = resp.json()
        self.assertEqual(ind['type_cible'], 'salle')
        self.assertEqual(ind['type_cible_libelle'], 'Salle')
        self.assertEqual(ind['salle_id'], salle.id)
        self.assertEqual(ind['salle_nom'], 'Salle 101')
        self.assertIsNone(ind['groupe_id'])
        self.assertIsNone(ind['professeur_id'])

        resp = self.client.get(f'/api/indisponibilites?salle={salle.id}')
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(any(i['id'] == ind['id'] for i in resp.json()))

        # Validation : salle requise et salle inexistante refusée.
        resp = self._json('post', '/api/indisponibilites', {
            'type_cible': 'salle', 'type_periode': 'jour',
            'semaine_id': self.semaine.id, 'jour': 3,
        })
        self.assertEqual(resp.status_code, 400)
        resp = self._json('post', '/api/indisponibilites', {
            'type_cible': 'salle', 'salle_id': 999999, 'type_periode': 'jour',
            'semaine_id': self.semaine.id, 'jour': 3,
        })
        self.assertEqual(resp.status_code, 404)

        # Mise à jour avec l'alias « salle ».
        resp = self._json(
            'put', f"/api/indisponibilites/{ind['id']}",
            {'type_cible': 'salle', 'salle': autre_salle.id},
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json()['salle_id'], autre_salle.id)
        self.assertEqual(resp.json()['salle_nom'], 'Salle 102')

    # ─── Disponibilités & contrat ────────────────────────────────────────────
    def test_disponibilites_contrat_et_garde_admin(self):
        autre_creneau = Creneau.objects.get(jour=1, numero_seance=3)
        payload = {
            'professeur_id': self.prof.id,
            'contrat_reference': 'CTR-2026-030',
            'disponibilites': [
                {'creneau_id': self.creneau.id, 'etat': 'bloque',
                 'contrat_reference': 'CTR-2026-030'},
                {'creneau_id': autre_creneau.id, 'etat': 'prefere'},
            ],
        }
        # Anonyme accepté (frontend compat).
        resp = self._json('put', '/api/disponibilites', payload)
        self.assertEqual(resp.status_code, 200, resp.content)
        liste = resp.json()
        self.assertEqual(len(liste), 2)
        self.assertTrue(all(d['contrat_reference'] == 'CTR-2026-030' for d in liste))

        resp = self.client.get(f'/api/disponibilites?professeur={self.prof.id}')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json()), 2)

        # Mise à jour ponctuelle (POST) avec contrat.
        resp = self._json('post', '/api/disponibilites', {
            'professeur_id': self.prof.id,
            'creneau_id': Creneau.objects.get(jour=1, numero_seance=4).id,
            'etat': 'bloque',
            'contrat_reference': 'CTR-2026-031',
        })
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(resp.json()['contrat_reference'], 'CTR-2026-031')

        self.client.force_login(self.prof_user)
        resp = self._json('put', '/api/disponibilites', payload)
        self.assertEqual(resp.status_code, 403)
        resp = self._json('post', '/api/disponibilites', {
            'professeur_id': self.prof.id,
            'creneau_id': self.creneau.id,
            'etat': 'disponible',
        })
        self.assertEqual(resp.status_code, 403)

        # Le formateur peut toujours lire ses disponibilités.
        resp = self.client.get(f'/api/disponibilites?professeur={self.prof.id}')
        self.assertEqual(resp.status_code, 200)

    # ─── Statistiques par groupe & origine des séances ──────────────────────
    def test_stats_groupes_et_origine_seance(self):
        ue = UniteEnseignement.objects.filter(
            module__code='M102', unite_groupes__groupe=self.groupe
        ).first()
        salle = Salle.objects.get(nom='Salle 101')
        c1 = Creneau.objects.get(jour=1, numero_seance=1)
        c3 = Creneau.objects.get(jour=1, numero_seance=3)
        for c in (c1, c3):
            seance = Seance.objects.create(
                unite=ue, semaine=self.semaine, creneau=c, salle=salle,
                statut=Seance.STATUT_BROUILLON, origine=Seance.ORIGINE_MANUEL,
            )
            SeanceGroupe.objects.create(
                seance=seance, groupe=self.groupe, semaine=self.semaine, creneau=c,
            )

        resp = self.client.get(f'/api/stats-groupes/{self.semaine.id}')
        self.assertEqual(resp.status_code, 200)
        stats = resp.json()
        entree = next(s for s in stats if s['groupe_id'] == self.groupe.id)
        self.assertEqual(entree['heures_semaine'], 5.0)
        self.assertEqual(entree['nb_seances'], 2)
        self.assertEqual(entree['nb_trous'], 1)
        self.assertEqual(entree['nb_jours'], 1)
        self.assertEqual(entree['nb_journees_10h'], 0)
        self.assertEqual(entree['nb_modules'], 1)
        self.assertEqual(entree['modules'][0]['module_code'], 'M102')
        self.assertEqual(entree['modules'][0]['heures'], 5.0)

        resp = self.client.get(f'/api/stats/{self.semaine.id}')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('par_groupe', resp.json())

        resp = self.client.get(f'/api/emploi-du-temps/{self.semaine.id}')
        self.assertEqual(resp.status_code, 200)
        seances = resp.json()
        self.assertEqual(len(seances), 2)
        self.assertTrue(all(s['origine'] == 'manuel' for s in seances))

    def test_stats_groupes_semaine_inconnue(self):
        resp = self.client.get('/api/stats-groupes/999999')
        self.assertEqual(resp.status_code, 404)
