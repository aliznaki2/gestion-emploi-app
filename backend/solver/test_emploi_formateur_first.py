"""Tests de la génération « formateur d'abord » (emploi formateurs → stagiaires → salles)."""
from types import SimpleNamespace as NS

from django.test import SimpleTestCase, TestCase

from solver.decoupage import SeanceAPlacer
from solver.emploi_formateurs import EmploiFormateurs
from solver.emploi_stagiaires import compter_trous, verifier_emplois


# ─── Jeux de données légers (sans base de données) ────────────────────────────
def _creneaux(jours=(1, 2)):
    cid = 0
    resultat = []
    for jour in jours:
        for numero in (1, 2, 3, 4):
            cid += 1
            resultat.append(NS(id=cid, jour=jour, numero_seance=numero))
    return resultat


def _prof(pid, heures_max=30):
    return NS(id=pid, nom_complet=f"Formateur {pid}", heures_max_semaine=heures_max)


def _salle(rid, type_id=1):
    return NS(id=rid, actif=True, type_salle_id=type_id, type_salle=NS(code='SC'))


def _seance(sid, groupes, profs, **kw):
    return SeanceAPlacer(
        id=sid, unite_id=sid, module_id=sid, module_code=f"M{sid}", module_type='technique',
        groupe_ids=list(groupes), professeur_ids=list(profs), **kw,
    )


def _resoudre(seances, creneaux, profs, salles=None, dispo=None, occ_profs=None, charges=None):
    salles = salles or [_salle(1), _salle(2), _salle(3)]
    candidats = {s.id: [r for r in salles] for s in seances}
    return EmploiFormateurs(
        seances=seances, creneaux=creneaux,
        professeurs_map={p.id: p for p in profs}, salles=salles, candidats_salles=candidats,
        disponibilites=dispo or {}, occupations_groupes=set(),
        occupations_profs=occ_profs or set(), occupations_salles=set(),
        charges_conservees=charges,
    ).resoudre(temps_max_s=10)


class ComptageDesTrousTest(SimpleTestCase):
    def test_comptage(self):
        self.assertEqual(compter_trous([]), 0)
        self.assertEqual(compter_trous([2]), 0)
        self.assertEqual(compter_trous([1, 2]), 0)
        self.assertEqual(compter_trous([1, 3]), 1)
        self.assertEqual(compter_trous([2, 4]), 1)
        # Deux créneaux vides au milieu : l'ancien modèle ne le pénalisait pas.
        self.assertEqual(compter_trous([1, 4]), 2)
        self.assertEqual(compter_trous([1, 2, 4]), 1)


class EmploiFormateursModeleTest(SimpleTestCase):
    def test_trou_s1_s4_est_evite(self):
        """Deux séances simples d'un formateur sont placées sans créneau vide entre elles."""
        creneaux = _creneaux(jours=(1,))
        seances = [_seance(1, [10], [1], nature='simple'), _seance(2, [11], [1], nature='simple')]
        res = _resoudre(seances, creneaux, [_prof(1)])
        self.assertTrue(res.succes, res.message)
        numeros = [next(c.numero_seance for c in creneaux if c.id == res.creneau_par_seance[s.id])
                   for s in seances]
        self.assertEqual(compter_trous(numeros), 0, numeros)

    def test_un_groupe_jamais_dans_deux_seances_simultanees(self):
        """Deux formateurs différents pour le même groupe ne se chevauchent pas."""
        creneaux = _creneaux(jours=(1,))[:2]
        seances = [_seance(1, [10], [1], nature='simple'), _seance(2, [10], [2], nature='simple')]
        res = _resoudre(seances, creneaux, [_prof(1), _prof(2)])
        self.assertTrue(res.succes, res.message)
        self.assertNotEqual(res.creneau_par_seance[1], res.creneau_par_seance[2])

    def test_bloc_occupe_deux_creneaux_consecutifs(self):
        creneaux = _creneaux(jours=(1, 2))
        seances = [
            _seance(1, [10], [1], bloc_id=7, bloc_part=1),
            _seance(2, [10], [1], bloc_id=7, bloc_part=2),
        ]
        res = _resoudre(seances, creneaux, [_prof(1)])
        c1 = next(c for c in creneaux if c.id == res.creneau_par_seance[1])
        c2 = next(c for c in creneaux if c.id == res.creneau_par_seance[2])
        self.assertEqual(c1.jour, c2.jour)
        self.assertEqual(c2.numero_seance, c1.numero_seance + 1)
        self.assertIn(c1.numero_seance, (1, 3))

    def test_efm_le_plus_proche_de_sa_date(self):
        """Jour d'EFM indisponible : on prend le jour voisin, pas un jour au hasard."""
        creneaux = _creneaux(jours=(1, 5, 6))
        bloque = {c.id for c in creneaux if c.jour == 6}
        occ = {(cid, 1) for cid in bloque}
        seances = [
            _seance(1, [10], [1], bloc_id=1, bloc_part=1),
            _seance(2, [10], [1], bloc_id=1, bloc_part=2, nature='examen', jour_efm=6),
        ]
        res = _resoudre(seances, creneaux, [_prof(1)], occ_profs=occ)
        self.assertTrue(res.succes, res.message)
        jour = next(c.jour for c in creneaux if c.id == res.creneau_par_seance[2])
        self.assertEqual(jour, 5)
        self.assertTrue(res.avertissements, "l'EFM décalé doit être signalé")

    def test_plafond_hebdomadaire_deduit_les_seances_conservees(self):
        creneaux = _creneaux()
        seances = [_seance(i, [10 + i], [1], nature='simple') for i in (1, 2)]
        # Plafond 7,5 h = 3 séances ; 2 déjà conservées (5 h) → une seule possible.
        res = _resoudre(seances, creneaux, [_prof(1, heures_max=7.5)], charges={1: 5.0})
        self.assertFalse(res.succes)
        self.assertIn('plafond', res.message)

    def test_capacite_des_salles_par_type(self):
        """Une seule salle d'un type : deux séances qui n'acceptent que ce type ne coexistent pas."""
        creneaux = _creneaux(jours=(1,))[:2]
        salles = [_salle(1, type_id=1), _salle(2, type_id=2)]
        seances = [_seance(1, [10], [1], nature='simple'), _seance(2, [11], [2], nature='simple')]
        candidats = {1: [salles[0]], 2: [salles[0]]}
        res = EmploiFormateurs(
            seances=seances, creneaux=creneaux,
            professeurs_map={1: _prof(1), 2: _prof(2)}, salles=salles, candidats_salles=candidats,
            disponibilites={}, occupations_groupes=set(), occupations_profs=set(),
            occupations_salles=set(),
        ).resoudre(temps_max_s=10)
        self.assertTrue(res.succes, res.message)
        self.assertNotEqual(res.creneau_par_seance[1], res.creneau_par_seance[2])

    def test_seance_sans_creneau_possible_est_diagnostiquee(self):
        creneaux = _creneaux(jours=(1,))
        dispo = {(1, c.id): 'bloque' for c in creneaux}
        res = _resoudre([_seance(1, [10], [1], nature='simple')], creneaux, [_prof(1)], dispo=dispo)
        self.assertFalse(res.succes)
        self.assertIn('aucun créneau', res.message)


# ─── Intégration (base initialisée par init_data) ─────────────────────────────
class PipelineIntegrationTest(TestCase):
    def setUp(self):
        from django.core.management import call_command
        from core.models import Semaine
        call_command('init_data', verbosity=0)
        self.semaine = Semaine.objects.get(numero=1)

    def _generer(self, **kw):
        from solver.services import GenerateurEmploiDuTemps
        return GenerateurEmploiDuTemps(self.semaine.id).executer(max_time_seconds=30, **kw)

    def test_les_trois_emplois_sont_coherents(self):
        from core.models import Seance, Creneau
        from solver.placement import SeancePlacee

        resultat = self._generer()
        self.assertTrue(resultat['succes'], resultat['message'])
        phase3 = resultat['resume']['phase3']
        self.assertEqual(phase3['emploi_stagiaires']['conflits'], 0)
        self.assertEqual(phase3['emploi_salles']['seances_sans_salle'], 0)
        for etape in ('formateurs', 'salles', 'stagiaires'):
            self.assertIn(etape, phase3['etapes'])

        creneaux = {c.id: c for c in Creneau.objects.all()}
        placees = [
            SeancePlacee(
                seance_a_placer_id=s.id, unite_id=s.unite_id, creneau_id=s.creneau_id,
                salle_id=s.salle_id, professeur_id=s.professeur_id,
                groupe_ids=[sg.groupe_id for sg in s.seance_groupes.all()],
                nature=s.nature, bloc_no=s.bloc_no, mode=s.mode,
                professeur_ids=[sp.professeur_id for sp in s.seance_professeurs.all()],
            )
            for s in Seance.objects.filter(semaine=self.semaine)
            .prefetch_related('seance_groupes', 'seance_professeurs')
        ]
        self.assertEqual(verifier_emplois(placees, creneaux), [])

    def test_generation_ciblee_conserve_les_brouillons_des_autres_groupes(self):
        from core.models import Seance, SeanceGroupe, UniteGroupe

        self.assertTrue(self._generer()['succes'])
        groupes = list(
            SeanceGroupe.objects.filter(semaine=self.semaine)
            .values_list('groupe_id', flat=True).distinct()
        )
        self.assertGreaterEqual(len(groupes), 2)
        cible = groupes[0]
        # Les autres groupes qui ne partagent aucune unité avec la cible.
        partage = set(
            UniteGroupe.objects.filter(
                unite_id__in=UniteGroupe.objects.filter(groupe_id=cible).values('unite_id')
            ).values_list('groupe_id', flat=True)
        )
        autres = [g for g in groupes if g not in partage]
        if not autres:
            self.skipTest("Tous les groupes partagent une unité avec la cible.")

        avant = set(
            SeanceGroupe.objects.filter(semaine=self.semaine, groupe_id__in=autres)
            .values_list('seance_id', flat=True)
        )
        resultat = self._generer(groupes_ids=[cible])
        self.assertTrue(resultat['succes'], resultat['message'])
        apres = set(
            SeanceGroupe.objects.filter(semaine=self.semaine, groupe_id__in=autres)
            .values_list('seance_id', flat=True)
        )
        self.assertEqual(avant, apres, "les brouillons des autres groupes ont été supprimés")
        self.assertTrue(Seance.objects.filter(semaine=self.semaine, seance_groupes__groupe_id=cible).exists())


class EmploiFixeContrainteDureTest(TestCase):
    """Vérifie le respect strict de EmploiFormateur et ContratFormateur dans le solveur."""

    def setUp(self):
        from django.core.management import call_command
        from core.models import Semaine
        call_command('init_data', verbosity=0)
        self.semaine = Semaine.objects.get(numero=1)

    def test_creneau_indisponible_et_cours_fixe_jamais_utilises(self):
        from core.models import Creneau, EmploiFormateur, Professeur, SeanceProfesseur
        from solver.services import GenerateurEmploiDuTemps

        prof_alami = Professeur.objects.get(matricule='M1001')
        # On marque Lundi S1/S2 en 'indisponible' et Mardi S1/S2 en 'cours' fixe pour M1001
        bloques_indispo = set(Creneau.objects.filter(jour=1, numero_seance__in=[1, 2]).values_list('id', flat=True))
        bloques_cours = set(Creneau.objects.filter(jour=2, numero_seance__in=[1, 2]).values_list('id', flat=True))
        EmploiFormateur.objects.filter(
            professeur=prof_alami, creneau_id__in=bloques_indispo
        ).update(type=EmploiFormateur.TYPE_INDISPONIBLE, libelle='Réunion direction')
        EmploiFormateur.objects.filter(
            professeur=prof_alami, creneau_id__in=bloques_cours
        ).update(type=EmploiFormateur.TYPE_COURS, libelle='Cours fixe externe')

        res = GenerateurEmploiDuTemps(self.semaine.id).executer(max_time_seconds=30)
        self.assertTrue(res['succes'], res.get('message'))

        creneaux_places = set(
            SeanceProfesseur.objects.filter(semaine=self.semaine, professeur=prof_alami)
            .values_list('creneau_id', flat=True)
        )
        self.assertEqual(creneaux_places & bloques_indispo, set(), "Séance placée sur créneau indisponible")
        self.assertEqual(creneaux_places & bloques_cours, set(), "Séance placée sur cours fixe déjà occupé")

    def test_formateur_sans_emploi_configure_echoue_explicitement(self):
        from core.models import EmploiFormateur, Professeur
        from solver.services import GenerateurEmploiDuTemps

        prof_alami = Professeur.objects.get(matricule='M1001')
        EmploiFormateur.objects.filter(professeur=prof_alami).delete()

        res = GenerateurEmploiDuTemps(self.semaine.id).executer(max_time_seconds=15)
        self.assertFalse(res['succes'])
        msg = (res.get('message') or '').lower()
        self.assertIn('emploi non configuré', msg)
        self.assertIn(prof_alami.nom_complet.lower(), msg)
        self.assertIn(f"semaine {self.semaine.numero}", msg)

    def test_semaine_infaisable_identifie_formateur_et_creneau_en_conflit(self):
        from core.models import EmploiFormateur, Professeur
        from solver.services import GenerateurEmploiDuTemps

        prof_alami = Professeur.objects.get(matricule='M1001')
        # M1001 a 2 modules de 5h (4 séances) : on bloque tout sauf Lundi S1 -> infaisable
        lundi_s1 = EmploiFormateur.objects.filter(
            professeur=prof_alami, creneau__jour=1, creneau__numero_seance=1
        ).first()
        EmploiFormateur.objects.filter(professeur=prof_alami).exclude(pk=lundi_s1.pk).update(
            type=EmploiFormateur.TYPE_INDISPONIBLE, libelle='Mission externe'
        )

        res = GenerateurEmploiDuTemps(self.semaine.id).executer(max_time_seconds=15)
        self.assertFalse(res['succes'])
        msg = res.get('message') or ''
        self.assertIn(prof_alami.nom_complet, msg)
        self.assertTrue(
            'indisponible' in msg.lower() or 'séance' in msg.lower(),
            f"Diagnostic insuffisant : {msg}",
        )

    def test_plafond_contrat_inferieur_au_plafond_professeur_applique(self):
        from core.models import ContratFormateur, Professeur
        from solver.services import GenerateurEmploiDuTemps

        prof_alami = Professeur.objects.get(matricule='M1001')
        # Professeur.heures_max_semaine = 30h, mais le contrat limite à 5h (M1001 a 10h à placer)
        ContratFormateur.objects.filter(professeur=prof_alami).update(volume_horaire_hebdo=5.0)

        res = GenerateurEmploiDuTemps(self.semaine.id).executer(max_time_seconds=15)
        self.assertFalse(res['succes'])
        self.assertIn('plafond', (res.get('message') or '').lower())
        self.assertIn(prof_alami.nom_complet, res.get('message') or '')


class SeanceManuelleContrainteDureTest(TestCase):
    """Vérifie la conservation, la déduction d'heures et les conflits des séances manuelles."""

    def setUp(self):
        from django.core.management import call_command
        from core.models import Semaine
        call_command('init_data', verbosity=0)
        self.semaine = Semaine.objects.get(numero=1)

    def _creer_manuelle(
        self,
        unite,
        creneau,
        profs,
        groupes,
        salle=None,
        mode='presentiel',
        nature='simple',
    ):
        from core.models import Seance, SeanceGroupe, SeanceProfesseur
        seance = Seance.objects.create(
            semaine=self.semaine,
            unite=unite,
            creneau=creneau,
            salle=salle,
            professeur=profs[0] if profs else None,
            mode=mode,
            nature=nature,
            statut=Seance.STATUT_BROUILLON,
            origine=Seance.ORIGINE_MANUELLE,
            verrouillee=True,
        )
        for gid in groupes:
            SeanceGroupe.objects.create(
                seance=seance,
                groupe_id=gid,
                semaine=self.semaine,
                creneau=creneau,
            )
        for p in profs:
            SeanceProfesseur.objects.create(
                seance=seance,
                professeur=p,
                semaine=self.semaine,
                creneau=creneau,
            )
        return seance

    def test_conservation_deduction_heures_et_non_duplication(self):
        from core.models import Creneau, Groupe, Module, Passage, Professeur, Salle, Seance, UniteEnseignement
        from solver.services import GenerateurEmploiDuTemps

        g_dev101 = Groupe.objects.get(code='DEV101')
        mod_python = Module.objects.get(code='M102')
        ue_py = UniteEnseignement.objects.filter(module=mod_python, unite_groupes__groupe=g_dev101).first()
        Passage.objects.get_or_create(
            unite=ue_py, semaine_debut=1, semaine_fin=8,
            defaults={'intensite_h': 5.0, 'actif': True},
        )
        prof_alami = Professeur.objects.get(matricule='M1001')
        salle_lab1 = Salle.objects.get(nom='Lab Info 1')
        jeudi_s1 = Creneau.objects.get(jour=4, numero_seance=1)

        # M102 a 5h/semaine (2 séances de 2.5h). On place 1 séance manuelle (2.5h) Jeudi S1.
        manuelle = self._creer_manuelle(
            unite=ue_py,
            creneau=jeudi_s1,
            profs=[prof_alami],
            groupes=[g_dev101.id],
            salle=salle_lab1,
        )

        res = GenerateurEmploiDuTemps(self.semaine.id).executer(max_time_seconds=30)
        self.assertTrue(res['succes'], res.get('message'))
        self.assertEqual(res['seances_manuelles_conservees'], 1)

        # La séance manuelle est conservée exactement à l'identique
        conservee = Seance.objects.get(pk=manuelle.pk)
        self.assertEqual(conservee.creneau_id, jeudi_s1.id)
        self.assertEqual(conservee.salle_id, salle_lab1.id)
        self.assertEqual(conservee.professeur_id, prof_alami.id)
        self.assertEqual(conservee.origine, Seance.ORIGINE_MANUELLE)
        self.assertTrue(conservee.verrouillee)

        # Total M102 pour DEV101 = 2 séances (5h) dont 1 manuelle + 1 auto (pas de duplication !)
        seances_py = Seance.objects.filter(
            semaine=self.semaine,
            unite=ue_py,
            seance_groupes__groupe=g_dev101,
        ).distinct()
        self.assertEqual(seances_py.count(), 2)
        self.assertEqual(seances_py.filter(origine=Seance.ORIGINE_AUTO).count(), 1)
        self.assertFalse(
            seances_py.filter(origine=Seance.ORIGINE_AUTO, creneau=jeudi_s1).exists(),
            "Aucune séance auto ne doit chevaucher la séance manuelle.",
        )

    def test_co_enseignement_unite_fusionnee_et_distance_non_bloquant(self):
        from core.models import Creneau, Groupe, Module, Professeur, Salle, Seance, UniteEnseignement
        from solver.services import GenerateurEmploiDuTemps

        g_dev101 = Groupe.objects.get(code='DEV101')
        g_dev102 = Groupe.objects.get(code='DEV102')
        prof_alami = Professeur.objects.get(matricule='M1001')
        prof_mansouri = Professeur.objects.get(matricule='M1002')
        salle_teams = Salle.objects.get(nom='Teams Distanciel')
        mardi_s2 = Creneau.objects.get(jour=2, numero_seance=2)

        ue_fusion = UniteEnseignement.objects.get(code_fusion='FUSION_DEV101_102_ANG')
        manuelle = self._creer_manuelle(
            unite=ue_fusion,
            creneau=mardi_s2,
            profs=[prof_alami, prof_mansouri],
            groupes=[g_dev101.id, g_dev102.id],
            salle=salle_teams,
            mode='distance',
        )

        # Ajoute une autre unité auto le même créneau possible pour ID101 en distanciel aussi
        # afin de vérifier que la salle Teams (TEAM / distance) ne bloque pas le solveur.
        res = GenerateurEmploiDuTemps(self.semaine.id).executer(max_time_seconds=30)
        self.assertTrue(res['succes'], res.get('message'))

        # Ni DEV101 ni DEV102 ni M1001 ni M1002 ne doivent avoir une autre séance sur Mardi S2
        self.assertEqual(
            Seance.objects.filter(
                semaine=self.semaine, creneau=mardi_s2, seance_groupes__groupe__in=[g_dev101, g_dev102]
            ).distinct().count(),
            1,
        )
        self.assertEqual(
            Seance.objects.filter(
                semaine=self.semaine, creneau=mardi_s2, seance_professeurs__professeur__in=[prof_alami, prof_mansouri]
            ).distinct().count(),
            1,
        )
        self.assertTrue(Seance.objects.filter(pk=manuelle.pk).exists())

    def test_volume_manuel_depasse_et_module_hors_prevision_signalent_avertissement(self):
        from core.models import Creneau, Groupe, Module, Passage, Professeur, Salle, Seance, UniteEnseignement
        from solver.services import GenerateurEmploiDuTemps

        g_dev101 = Groupe.objects.get(code='DEV101')
        g_id101 = Groupe.objects.get(code='ID101')
        mod_python = Module.objects.get(code='M102')
        mod_web = Module.objects.get(code='M104')
        ue_py = UniteEnseignement.objects.filter(module=mod_python, unite_groupes__groupe=g_dev101).first()
        Passage.objects.get_or_create(
            unite=ue_py, semaine_debut=1, semaine_fin=8,
            defaults={'intensite_h': 5.0, 'actif': True},
        )
        ue_hors = UniteEnseignement.objects.create(
            module=mod_web,
            annee_scolaire=self.semaine.annee_scolaire,
            semestre=None,
        )
        prof_alami = Professeur.objects.get(matricule='M1001')
        prof_tahiri = Professeur.objects.get(matricule='M1005')
        salle_lab1 = Salle.objects.get(nom='Lab Info 1')
        salle_lab2 = Salle.objects.get(nom='Lab Info 2')

        # Place 3 séances manuelles (7.5h > 5h prévues pour M102) -> dépassement signalé, pas d'auto ajouté
        c1 = Creneau.objects.get(jour=1, numero_seance=1)
        c2 = Creneau.objects.get(jour=1, numero_seance=2)
        c3 = Creneau.objects.get(jour=2, numero_seance=1)
        c4 = Creneau.objects.get(jour=3, numero_seance=1)
        m1 = self._creer_manuelle(ue_py, c1, [prof_alami], [g_dev101.id], salle_lab1)
        m2 = self._creer_manuelle(ue_py, c2, [prof_alami], [g_dev101.id], salle_lab1)
        m3 = self._creer_manuelle(ue_py, c3, [prof_alami], [g_dev101.id], salle_lab1)
        # Plus 1 séance manuelle hors prévisions pour ID101
        m_hors = self._creer_manuelle(ue_hors, c4, [prof_tahiri], [g_id101.id], salle_lab2)

        res = GenerateurEmploiDuTemps(self.semaine.id).executer(max_time_seconds=30)
        self.assertTrue(res['succes'], res.get('message'))
        self.assertEqual(res['seances_manuelles_conservees'], 4)
        avertissements = res['resume'].get('avertissements_manuels', [])
        self.assertTrue(any('M102' in a and '7.5' in a for a in avertissements), avertissements)
        self.assertTrue(any('M104' in a and 'hors prévisions' in a.lower() for a in avertissements), avertissements)
        self.assertEqual(
            Seance.objects.filter(semaine=self.semaine, unite=ue_py, origine=Seance.ORIGINE_AUTO).count(),
            0,
        )
        for mid in (m1.id, m2.id, m3.id, m_hors.id):
            self.assertTrue(Seance.objects.filter(pk=mid).exists())

    def test_generation_ciblee_groupe_conserve_manuelles_et_recalcul_autres(self):
        from core.models import Creneau, Groupe, Module, Professeur, Salle, Seance, UniteEnseignement
        from solver.services import GenerateurEmploiDuTemps

        g_dev101 = Groupe.objects.get(code='DEV101')
        mod_python = Module.objects.get(code='M102')
        ue_py = UniteEnseignement.objects.filter(module=mod_python, unite_groupes__groupe=g_dev101).first()
        prof_alami = Professeur.objects.get(matricule='M1001')
        salle_lab1 = Salle.objects.get(nom='Lab Info 1')
        mercredi_s1 = Creneau.objects.get(jour=3, numero_seance=1)

        manuelle = self._creer_manuelle(ue_py, mercredi_s1, [prof_alami], [g_dev101.id], salle_lab1)

        res = GenerateurEmploiDuTemps(self.semaine.id).executer(
            max_time_seconds=30, groupes_ids=[g_dev101.id]
        )
        self.assertTrue(res['succes'], res.get('message'))
        self.assertTrue(Seance.objects.filter(pk=manuelle.pk, creneau=mercredi_s1).exists())
        self.assertEqual(res['seances_manuelles_conservees'], 1)

    def test_conflits_retroactifs_sur_seances_manuelles_diagnostiques_sans_suppression(self):
        from core.models import Creneau, EmploiFormateur, Groupe, Module, Professeur, Salle, Seance, UniteEnseignement
        from solver.services import GenerateurEmploiDuTemps

        g_dev101 = Groupe.objects.get(code='DEV101')
        mod_python = Module.objects.get(code='M102')
        ue_py = UniteEnseignement.objects.filter(module=mod_python, unite_groupes__groupe=g_dev101).first()
        prof_alami = Professeur.objects.get(matricule='M1001')
        salle_lab1 = Salle.objects.get(nom='Lab Info 1')
        lundi_s1 = Creneau.objects.get(jour=1, numero_seance=1)

        manuelle = self._creer_manuelle(ue_py, lundi_s1, [prof_alami], [g_dev101.id], salle_lab1)

        # Rétroactivement, l'administration passe ce créneau en 'indisponible' dans EmploiFormateur
        EmploiFormateur.objects.filter(professeur=prof_alami, creneau=lundi_s1).update(
            type=EmploiFormateur.TYPE_INDISPONIBLE, libelle='Stage externe'
        )

        res = GenerateurEmploiDuTemps(self.semaine.id).executer(max_time_seconds=15)
        self.assertFalse(res['succes'])
        self.assertTrue(res.get('diagnostics'), res)
        diag_text = ' '.join(res['diagnostics']).lower()
        self.assertIn(prof_alami.nom_complet.lower(), diag_text)
        # La séance manuelle conflictuelle n'est JAMAIS supprimée par le solveur
        self.assertTrue(Seance.objects.filter(pk=manuelle.pk).exists())


