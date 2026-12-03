"""
Service Orchestrateur : GenerateurEmploiDuTemps.
Coordonne le calcul des passages, des heures, le découpage, la résolution
CP-SAT et la persistance.
"""
import logging
import time
import traceback
from collections import defaultdict
from typing import Optional, Dict, Any, List

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from core.models import (
    Semaine, TacheGeneration, Journal, Seance,
    SeanceGroupe, SeanceProfesseur, Creneau, Salle,
    Professeur, Disponibilite, Module, Groupe, Utilisateur, UniteGroupe
)
from .heures import CalculateurHeures
from .decoupage import DecoupeurSeances
from .emploi_formateurs import charger_emplois_formateurs_semaine
from .placement import ModelePlacement, ResultatPlacement
from .indisponibilites import resoudre_indisponibilites, creneaux_par_jour
from .donnees import Donnees
from .passages import PlanificateurPassages
from .criteres import criteres_par_defaut
from .parametres import DUREE_SEANCE_H

logger = logging.getLogger(__name__)


def unites_fusionnees(semaine, groupes_ids) -> list:
    """Identifiants des unités fusionnées (``code_fusion``) touchant ces groupes."""
    from core.models import UniteEnseignement
    return list(
        UniteEnseignement.objects.filter(
            annee_scolaire_id=semaine.annee_scolaire_id,
            unite_groupes__groupe_id__in=list(groupes_ids),
        )
        .exclude(code_fusion__isnull=True)
        .exclude(code_fusion='')
        .values_list('id', flat=True)
        .distinct()
    )


class GenerateurEmploiDuTemps:
    """
    Orchestre la génération automatique d'emplois du temps pour une semaine donnée.

    La façade peut être utilisée de façon synchrone (``executer``) ou via une
    tâche de fond créée par l'API (``tache_id`` déjà existant).
    """

    def __init__(
        self,
        semaine_id: int,
        utilisateur: Optional[Utilisateur] = None,
        tache_id: Optional[int] = None,
    ):
        self.semaine_id = semaine_id
        self.utilisateur = utilisateur
        self.semaine = Semaine.objects.select_related('annee_scolaire', 'semestre').get(id=semaine_id)
        self.tache: Optional[TacheGeneration] = (
            TacheGeneration.objects.filter(pk=tache_id).first() if tache_id else None
        )

    @staticmethod
    def _est_conservee(seance: Seance, cibles_ids) -> bool:
        """Une séance est conservée si elle est manuelle, verrouillée, validée, ou si
        c'est le brouillon d'un groupe qui n'est pas régénéré (génération ciblée)."""
        if (
            seance.verrouillee
            or seance.origine == Seance.ORIGINE_MANUELLE
            or seance.statut == Seance.STATUT_VALIDE
        ):
            return True
        if cibles_ids is None:
            return False
        gids = {sg.groupe_id for sg in seance.seance_groupes.all()}
        return bool(gids) and gids.isdisjoint(cibles_ids)

    @staticmethod
    def _profs_de_seance(seance: Seance) -> List[int]:
        ids = [sp.professeur_id for sp in seance.seance_professeurs.all()]
        if seance.professeur_id and seance.professeur_id not in ids:
            ids.insert(0, seance.professeur_id)
        return list(dict.fromkeys(ids))

    def _valider_seances_fixes(
        self,
        conservees: List[Seance],
        professeurs_map: Dict[int, Professeur],
        emplois_fixes: Dict,
        profs_sans_emploi: set,
        contrats_profs: Dict[int, dict],
        charges_conservees: Dict[int, float],
        groupes_off_semaine: set,
        groupes_jours_off: Dict[int, set],
        profs_jours_off: Dict[int, set],
        creneaux_fermes: set,
    ) -> List[str]:
        """Valide la cohérence des séances manuelles/verrouillées avant la génération CP-SAT."""
        erreurs: List[str] = []
        vues_profs: Dict[tuple, Seance] = {}
        vues_groupes: Dict[tuple, Seance] = {}
        vues_salles: Dict[tuple, Seance] = {}

        for s in conservees:
            est_manuelle = s.origine == Seance.ORIGINE_MANUELLE or s.verrouillee
            mod_code = s.unite.module.code if s.unite_id else f"UE#{s.unite_id}"
            pids = self._profs_de_seance(s)
            gids = [sg.groupe_id for sg in s.seance_groupes.all()]

            # 1. Conflits entre séances fixes conservées
            for pid in pids:
                cle = (pid, s.creneau_id)
                autre = vues_profs.get(cle)
                if autre and (est_manuelle or autre.origine == Seance.ORIGINE_MANUELLE or autre.verrouillee):
                    nom = getattr(professeurs_map.get(pid), 'nom_complet', f"#{pid}")
                    erreurs.append(
                        f"Conflit formateur sur séance manuelle #{s.id} ({mod_code}, {s.creneau}) : "
                        f"{nom} déjà occupé par la séance #{autre.id}."
                    )
                else:
                    vues_profs[cle] = s

            for sg in s.seance_groupes.all():
                cle = (sg.groupe_id, s.creneau_id)
                autre = vues_groupes.get(cle)
                if autre and (est_manuelle or autre.origine == Seance.ORIGINE_MANUELLE or autre.verrouillee):
                    erreurs.append(
                        f"Conflit groupe sur séance manuelle #{s.id} ({mod_code}, {s.creneau}) : "
                        f"groupe {sg.groupe.code} déjà occupé par la séance #{autre.id}."
                    )
                else:
                    vues_groupes[cle] = s

            if s.salle_id and s.mode != Seance.MODE_DISTANCE and not (
                s.salle and s.salle.type_salle.code == 'TEAM'
            ):
                cle = (s.salle_id, s.creneau_id)
                autre = vues_salles.get(cle)
                if autre and (est_manuelle or autre.origine == Seance.ORIGINE_MANUELLE or autre.verrouillee):
                    erreurs.append(
                        f"Conflit de salle sur séance manuelle #{s.id} ({mod_code}, {s.creneau}) : "
                        f"salle {s.salle.nom} déjà occupée par la séance #{autre.id}."
                    )
                else:
                    vues_salles[cle] = s

            if not est_manuelle:
                continue

            # 2. Contraintes d'établissement / indisponibilités
            if s.creneau_id in creneaux_fermes:
                erreurs.append(
                    f"Séance manuelle #{s.id} ({mod_code}, {s.creneau}) placée sur un créneau fermé globalement."
                )
            for sg in s.seance_groupes.all():
                if sg.groupe_id in groupes_off_semaine or s.creneau.jour in groupes_jours_off.get(sg.groupe_id, set()):
                    erreurs.append(
                        f"Séance manuelle #{s.id} ({mod_code}, {s.creneau}) : le groupe {sg.groupe.code} est indisponible."
                    )

            # 3. Cohérence avec l'emploi fixe & contrat du formateur
            for pid in pids:
                prof_obj = professeurs_map.get(pid)
                nom = prof_obj.nom_complet if prof_obj else f"#{pid}"
                if s.creneau.jour in profs_jours_off.get(pid, set()):
                    erreurs.append(
                        f"Séance manuelle #{s.id} ({mod_code}, {s.creneau}) : {nom} est en congé/indisponibilité."
                    )
                if pid in profs_sans_emploi:
                    erreurs.append(
                        f"Séance manuelle #{s.id} ({mod_code}, {s.creneau}) : emploi fixe non configuré "
                        f"pour {nom} sur la semaine {self.semaine.numero}."
                    )
                    continue
                c_info = contrats_profs.get(pid) or {}
                if c_info.get('statut') != 'aucun' and not c_info.get('valide', True):
                    erreurs.append(
                        f"Séance manuelle #{s.id} ({mod_code}, {s.creneau}) : "
                        f"{c_info.get('motif_invalide', 'Contrat invalide')} pour {nom}."
                    )
                    continue
                entry = emplois_fixes.get((pid, s.creneau_id))
                if entry is None:
                    erreurs.append(
                        f"Séance manuelle #{s.id} ({mod_code}, {s.creneau}) : créneau non configuré dans "
                        f"l'emploi fixe de {nom}."
                    )
                elif entry.get('type') == 'indisponible':
                    motif = f" ({entry['libelle']})" if entry.get('libelle') else ""
                    erreurs.append(
                        f"Séance manuelle #{s.id} ({mod_code}, {s.creneau}) en conflit avec l'emploi fixe "
                        f"de {nom} : créneau marqué indisponible{motif}."
                    )
                elif entry.get('type') == 'cours' and not entry.get('lie_a_seance'):
                    lib = f" ({entry['libelle']})" if entry.get('libelle') else ""
                    erreurs.append(
                        f"Séance manuelle #{s.id} ({mod_code}, {s.creneau}) en conflit avec un cours fixe "
                        f"de {nom}{lib}."
                    )

        # 4. Vérification du plafond contractuel / hebdomadaire sur les séances manuelles
        profs_manuels = {
            pid for s in conservees if (s.origine == Seance.ORIGINE_MANUELLE or s.verrouillee)
            for pid in self._profs_de_seance(s)
        }
        for pid in sorted(profs_manuels):
            prof_obj = professeurs_map.get(pid)
            if not prof_obj:
                continue
            c_info = contrats_profs.get(pid) or {}
            plaf_prof = float(prof_obj.heures_max_semaine) if prof_obj.heures_max_semaine else None
            plaf_ctr = float(c_info['volume_horaire_hebdo']) if c_info.get('volume_horaire_hebdo') else None
            if plaf_prof is not None and plaf_ctr is not None:
                plafond_eff = min(plaf_prof, plaf_ctr)
            else:
                plafond_eff = plaf_ctr if plaf_ctr is not None else plaf_prof
            charge = charges_conservees.get(pid, 0.0)
            if plafond_eff is not None and charge > plafond_eff + 1e-6:
                erreurs.append(
                    f"Séances manuelles de {prof_obj.nom_complet} ({charge:g} h) dépassent le plafond "
                    f"hebdomadaire ({plafond_eff:g} h)."
                )

        return erreurs

    def _etendre_aux_groupes_fusionnes(self, groupes_ids) -> set:
        """Ajoute les groupes qui partagent une unité fusionnée avec un groupe ciblé.

        Une unité fusionnée se planifie pour tous ses groupes à la fois ; en
        régénérer une partie seulement laisserait l'autre partie sans séance.
        """
        ids = set(groupes_ids)
        unites = unites_fusionnees(self.semaine, ids)
        for ug in UniteGroupe.objects.filter(unite_id__in=unites):
            ids.add(ug.groupe_id)
        return ids

    def _log(self, niveau: str, message: str) -> None:
        """Enregistre un événement dans la table Journal."""
        if self.tache:
            Journal.objects.create(
                tache=self.tache,
                niveau=niveau,
                message=message,
            )
        logger.log(getattr(logging, niveau, logging.INFO), message)

    def executer(self, max_time_seconds: int = 60, groupes_ids: Optional[List[int]] = None) -> Dict[str, Any]:
        """
        Déroule les phases de génération :
        0. Calendrier des passages des modules généraux
        1. Calcul des prévisions horaires
        2. Découpage en séances atomiques & blocs
        3. Placement CP-SAT en trois étapes dérivées : emploi des formateurs,
           puis emploi des stagiaires (dérivé) et emploi des salles
        4. Persistance transactionnelle des séances
        """
        debut_execution = time.time()
        resume: Dict[str, Any] = {}

        # 1. Création ou reprise de la tâche de génération
        if self.tache is None:
            self.tache = TacheGeneration.objects.create(
                semaine=self.semaine,
                semestre=self.semaine.semestre,
                statut=TacheGeneration.STATUT_EN_COURS,
                cree_par=self.utilisateur,
                message=f"Démarrage de la génération pour la semaine {self.semaine.numero}.",
            )
        else:
            self.tache.statut = TacheGeneration.STATUT_EN_COURS
            self.tache.message = f"Démarrage de la génération pour la semaine {self.semaine.numero}."
            self.tache.save(update_fields=['statut', 'message'])

        try:
            self._log(Journal.NIVEAU_INFO, f"Initialisation de la génération pour la Semaine {self.semaine.numero}.")

            # Filtrage des groupes cibles si spécifiés
            groupes_cibles = None
            if groupes_ids:
                etendus = self._etendre_aux_groupes_fusionnes(groupes_ids)
                if len(etendus) > len(set(groupes_ids)):
                    self._log(
                        Journal.NIVEAU_INFO,
                        f"{len(etendus) - len(set(groupes_ids))} groupe(s) ajouté(s) : "
                        "ils partagent une unité fusionnée avec un groupe ciblé.",
                    )
                groupes_ids = sorted(etendus)
                groupes_cibles = list(Groupe.objects.filter(id__in=groupes_ids, actif=True))
                self._log(Journal.NIVEAU_INFO, f"{len(groupes_cibles)} groupe(s) ciblé(s) pour la génération.")

            # Indisponibilités (congés / jours libres) de la semaine
            groupes_off_semaine, groupes_jours_off, profs_jours_off = resoudre_indisponibilites(self.semaine)
            if groupes_off_semaine:
                self._log(
                    Journal.NIVEAU_INFO,
                    f"{len(groupes_off_semaine)} groupe(s) entièrement indisponible(s) cette semaine.",
                )

            if groupes_cibles is not None:
                groupes_cibles = [g for g in groupes_cibles if g.id not in groupes_off_semaine]

            # ─── Phase 0 : calendrier des passages ────────────────────────────
            self._log(Journal.NIVEAU_INFO, "Phase 0 : calendrier de passage de tous les modules.")
            donnees = None
            try:
                donnees = Donnees.charger(self.semaine_id, groupes_ids=groupes_ids)
                planificateur = PlanificateurPassages(donnees)
                resultat_passages = planificateur.calculer()
                passages_crees = planificateur.persister(donnees)
                resume['phase0'] = planificateur.resume(resultat_passages)
                resume['phase0']['passages_crees'] = passages_crees
                self._log(Journal.NIVEAU_INFO, f"Phase 0 terminée : {resultat_passages.message}")
                for alerte in resultat_passages.alertes()[:10]:
                    self._log(
                        Journal.NIVEAU_WARNING,
                        f"Passage en retard : {alerte['module_code']} (unité {alerte['unite_id']}) "
                        f"de {alerte['retard']} semaine(s).",
                    )
            except Exception as exc:  # la phase 0 ne doit pas bloquer la génération
                self._log(Journal.NIVEAU_WARNING, f"Phase 0 ignorée : {exc}")
                resume['phase0'] = {'statut': 'ERREUR', 'message': str(exc)}

            # ─── Phase 1 : calcul des heures ─────────────────────────────────
            self._log(Journal.NIVEAU_INFO, "Phase 1 : Calcul des volumes horaires hebdomadaires.")
            calculateur = CalculateurHeures(semaine=self.semaine)
            previsions = calculateur.calculer(
                groupes_cibles=groupes_cibles,
                groupes_off_semaine=groupes_off_semaine,
                profs_jours_off=profs_jours_off,
            )
            for alerte_vol in calculateur.avertissements_volumes:
                self._log(Journal.NIVEAU_WARNING, alerte_vol)

            resume['phase1'] = self._resume_phase1(previsions, donnees)
            resume['avertissements_manuels'] = list(calculateur.avertissements_volumes)

            # ─── Chargement et validation des séances conservées (manuelles / validées) ───
            creneaux = list(Creneau.objects.all().order_by('jour', 'numero_seance'))
            salles = list(Salle.objects.filter(actif=True).select_related('type_salle'))
            professeurs = list(Professeur.objects.filter(actif=True).select_related(
                'salle_preferee', 'salle_preferee_matin', 'salle_preferee_apm'
            ))
            professeurs_map = {p.id: p for p in professeurs}

            cibles_ids = {g.id for g in groupes_cibles} if groupes_cibles is not None else None
            occupations_groupes = set()
            occupations_profs = set()
            occupations_salles = set()
            charges_conservees: Dict[int, float] = defaultdict(float)
            conservees: List[Seance] = []

            toutes_seances_semaine = Seance.objects.filter(semaine=self.semaine).select_related(
                'creneau', 'salle__type_salle', 'unite__module'
            ).prefetch_related('seance_groupes__groupe', 'seance_professeurs__professeur')
            for s in toutes_seances_semaine:
                if not self._est_conservee(s, cibles_ids):
                    continue
                conservees.append(s)
                # Séance en distanciel / salle TEAM : ne pas bloquer de salle physique.
                if s.salle_id and s.mode != Seance.MODE_DISTANCE and not (
                    s.salle and s.salle.type_salle.code == 'TEAM'
                ):
                    occupations_salles.add((s.creneau_id, s.salle_id))
                prof_ids = self._profs_de_seance(s)
                duree = float(s.creneau.duree_h or DUREE_SEANCE_H)
                for pid in prof_ids:
                    occupations_profs.add((s.creneau_id, pid))
                    charges_conservees[pid] += duree
                for sg in s.seance_groupes.all():
                    occupations_groupes.add((s.creneau_id, sg.groupe_id))

            nb_manuelles = sum(
                1 for s in conservees if (s.origine == Seance.ORIGINE_MANUELLE or s.verrouillee)
            )
            resume['seances_manuelles_conservees'] = nb_manuelles

            emplois_fixes, profs_sans_emploi, contrats_profs = charger_emplois_formateurs_semaine(
                self.semaine, professeurs, creneaux
            )
            creneaux_fermes = (
                donnees.creneaux_fermes if donnees is not None
                else Donnees._creneaux_fermes(self.semaine, creneaux)
            )

            erreurs_manuelles = self._valider_seances_fixes(
                conservees=conservees,
                professeurs_map=professeurs_map,
                emplois_fixes=emplois_fixes,
                profs_sans_emploi=profs_sans_emploi,
                contrats_profs=contrats_profs,
                charges_conservees=dict(charges_conservees),
                groupes_off_semaine=groupes_off_semaine,
                groupes_jours_off=groupes_jours_off,
                profs_jours_off=profs_jours_off,
                creneaux_fermes=creneaux_fermes,
            )
            if erreurs_manuelles:
                msg_err = "Conflit détecté sur séance(s) manuelle(s) : " + " ; ".join(erreurs_manuelles[:4])
                self._log(Journal.NIVEAU_ERROR, msg_err)
                for err_line in erreurs_manuelles:
                    self._log(Journal.NIVEAU_WARNING, err_line)
                resume.update({
                    'succes': False,
                    'duree_totale_s': round(time.time() - debut_execution, 2),
                    'message': msg_err,
                })
                self.tache.statut = TacheGeneration.STATUT_ECHEC
                self.tache.message = msg_err
                self.tache.resume = resume
                self.tache.date_fin = timezone.now()
                self.tache.save()
                return {
                    'succes': False,
                    'tache_id': self.tache.id,
                    'message': msg_err,
                    'diagnostics': erreurs_manuelles,
                    'resume': resume,
                }

            if not previsions:
                self._persister_seances(
                    ResultatPlacement(succes=True, statut='OPTIMAL'),
                    groupes_cibles_ids=cibles_ids,
                )
                if nb_manuelles > 0:
                    msg = (
                        f"Toutes les séances prévues sont déjà couvertes ; "
                        f"{nb_manuelles} séance(s) manuelle(s)/verrouillée(s) conservée(s)."
                    )
                else:
                    msg = (
                        "Aucun module à planifier pour cette semaine. Vérifiez que les "
                        "filières ont des modules cochés et que ces modules ont des "
                        "heures par semaine renseignées."
                    )
                self._log(Journal.NIVEAU_INFO if nb_manuelles > 0 else Journal.NIVEAU_WARNING, msg)
                resume.update({
                    'succes': True,
                    'duree_totale_s': round(time.time() - debut_execution, 2),
                    'message': msg,
                })
                self.tache.statut = TacheGeneration.STATUT_TERMINEE
                self.tache.message = msg
                self.tache.resume = resume
                self.tache.date_fin = timezone.now()
                self.tache.save()
                return {
                    'succes': True,
                    'tache_id': self.tache.id,
                    'message': msg,
                    'nb_seances': 0,
                    'seances_manuelles_conservees': nb_manuelles,
                    'resume': resume,
                }

            self._log(Journal.NIVEAU_INFO, f"Phase 1 terminée : {len(previsions)} unité(s) prévue(s).")

            # ─── Phase 2 : découpage en blocs et séances ─────────────────────
            self._log(Journal.NIVEAU_INFO, "Phase 2 : Découpage en blocs de 5h et séances simples de 2.5h.")
            decoupeur = DecoupeurSeances()
            seances_a_placer = decoupeur.decouper(
                previsions,
                semaine_numero=self.semaine.numero,
            )
            resume['phase2'] = self._resume_phase2(seances_a_placer)
            self._log(
                Journal.NIVEAU_INFO,
                f"Phase 2 terminée : {len(seances_a_placer)} séance(s) élémentaire(s) générée(s)."
            )

            # ─── Phase 3 : modèle CP-SAT & placement ─────────────────────────
            self._log(Journal.NIVEAU_INFO, "Phase 3 : emploi des formateurs, puis stagiaires et salles (CP-SAT).")

            # Indisponibilités : bloquer les créneaux concernés pour les groupes et formateurs
            creneaux_par_j = creneaux_par_jour(creneaux)
            for gid, jours in groupes_jours_off.items():
                if gid in groupes_off_semaine:
                    for c in creneaux:
                        occupations_groupes.add((c.id, gid))
                    continue
                for j in jours:
                    for cid in creneaux_par_j.get(j, []):
                        occupations_groupes.add((cid, gid))
            for pid, jours in profs_jours_off.items():
                for j in jours:
                    for cid in creneaux_par_j.get(j, []):
                        occupations_profs.add((cid, pid))
            dispos_qs = Disponibilite.objects.select_related('professeur', 'creneau')
            disponibilites_map = {
                (d.professeur_id, d.creneau_id): d.etat
                for d in dispos_qs
            }

            # Salles compatibles par module
            modules_qs = Module.objects.prefetch_related('types_salles_compatibles')
            salles_compatibles_map: Dict[int, List[int]] = {}
            for m in modules_qs:
                types_compatibles_ids = set(m.types_salles_compatibles.values_list('id', flat=True))
                if types_compatibles_ids:
                    salles_compatibles_map[m.id] = [
                        s.id for s in salles if s.type_salle_id in types_compatibles_ids
                    ]

            modele = ModelePlacement(
                seances=seances_a_placer,
                creneaux=creneaux,
                salles=salles,
                professeurs=professeurs,
                disponibilites=disponibilites_map,
                salles_compatibles_map=salles_compatibles_map,
                occupations_groupes=occupations_groupes,
                occupations_profs=occupations_profs,
                occupations_salles=occupations_salles,
                charges_conservees=dict(charges_conservees),
                emplois_fixes=emplois_fixes,
                profs_sans_emploi=profs_sans_emploi,
                contrats_profs=contrats_profs,
                semaine_numero=self.semaine.numero,
            )
            for critere in criteres_par_defaut():
                modele.ajouter_critere(critere)

            resultat: ResultatPlacement = modele.resoudre(max_time_seconds=max_time_seconds)

            # 5. Traitement du résultat du Solver
            if not resultat.succes:
                self._log(Journal.NIVEAU_ERROR, resultat.message)
                for alerte in resultat.avertissements[:10]:
                    self._log(Journal.NIVEAU_WARNING, alerte)
                resume['phase3'] = {
                    'statut': resultat.statut,
                    'objectif': resultat.score_penalite,
                    'borne': resultat.borne,
                    'seances_placees': 0,
                    'non_placees': len(seances_a_placer),
                    'heures_non_placees': len(seances_a_placer) * DUREE_SEANCE_H,
                    'temps_resolution_ms': resultat.temps_resolution_ms,
                    'message': resultat.message,
                    'etapes': resultat.etapes,
                    'diagnostics': resultat.avertissements[:10],
                }
                resume.update({
                    'succes': False,
                    'duree_totale_s': round(time.time() - debut_execution, 2),
                    'message': resultat.message,
                })
                self.tache.statut = TacheGeneration.STATUT_ECHEC
                self.tache.message = resultat.message
                self.tache.temps_resolution_ms = resultat.temps_resolution_ms
                self.tache.score_penalite = resultat.score_penalite
                self.tache.resume = resume
                self.tache.date_fin = timezone.now()
                self.tache.save()
                return {
                    'succes': False,
                    'tache_id': self.tache.id,
                    'message': resultat.message,
                    'diagnostics': resultat.avertissements,
                    'temps_resolution_ms': resultat.temps_resolution_ms,
                    'resume': resume,
                }

            resume['phase3'] = self._resume_phase3(resultat, seances_a_placer, creneaux)
            for alerte in resultat.avertissements:
                self._log(Journal.NIVEAU_WARNING, alerte)

            # 6. Persistance des séances en base de données
            self._log(Journal.NIVEAU_INFO, "Phase 4 : Enregistrement des séances et liaisons en base de données.")
            nb_seances_creees = self._persister_seances(resultat, groupes_cibles_ids=cibles_ids)

            resume.update({
                'succes': True,
                'duree_totale_s': round(time.time() - debut_execution, 2),
                'message': resultat.message,
                'nb_seances': nb_seances_creees,
            })

            # Clôture de la tâche avec succès
            self.tache.statut = TacheGeneration.STATUT_TERMINEE
            self.tache.message = resultat.message
            self.tache.temps_resolution_ms = resultat.temps_resolution_ms
            self.tache.score_penalite = resultat.score_penalite
            self.tache.resume = resume
            self.tache.date_fin = timezone.now()
            self.tache.save()

            self._log(
                Journal.NIVEAU_INFO,
                f"Génération terminée avec succès. {nb_seances_creees} séance(s) créées au statut 'brouillon'."
            )

            return {
                'succes': True,
                'tache_id': self.tache.id,
                'message': resultat.message,
                'nb_seances': nb_seances_creees,
                'seances_manuelles_conservees': nb_manuelles,
                'temps_resolution_ms': resultat.temps_resolution_ms,
                'score_penalite': resultat.score_penalite,
                'resume': resume,
            }

        except Exception as e:
            tb_str = traceback.format_exc()
            error_msg = f"Exception non gérée lors de la génération : {str(e)}"
            self._log(Journal.NIVEAU_ERROR, f"{error_msg}\n{tb_str}")
            resume.update({
                'succes': False,
                'erreur': error_msg,
                'duree_totale_s': round(time.time() - debut_execution, 2),
            })
            if self.tache:
                self.tache.statut = TacheGeneration.STATUT_ECHEC
                self.tache.message = error_msg
                self.tache.resume = resume
                self.tache.date_fin = timezone.now()
                self.tache.save()
            return {
                'succes': False,
                'tache_id': self.tache.id if self.tache else None,
                'message': error_msg,
                'resume': resume,
            }

    # ─── Résumés JSON ────────────────────────────────────────────────────────
    def _resume_phase1(self, previsions, donnees: Optional[Donnees]) -> Dict[str, Any]:
        """Synthèse de la phase 1 (charges, groupes sous/entre/au-dessus)."""
        charges_groupes: Dict[int, float] = defaultdict(float)
        charges_profs: Dict[int, float] = defaultdict(float)
        heures_demandees = 0.0

        for prev in previsions:
            heures_demandees += float(prev.heures_prevues or 0.0)
            for gid in prev.groupe_ids:
                charges_groupes[gid] += float(prev.heures_prevues or 0.0)
            for pid in prev.professeur_ids:
                charges_profs[pid] += float(prev.heures_prevues or 0.0)

        plafond_defaut = (
            donnees.params.plafond_professeur_defaut_h if donnees else 30.0
        )
        professeurs_map = donnees.professeurs_map if donnees else {}
        surcharges = []
        for pid, charge in charges_profs.items():
            prof = professeurs_map.get(pid)
            plafond = (
                donnees.plafond_professeur(prof) if (donnees and prof) else plafond_defaut
            )
            if charge > plafond + 1e-6:
                surcharges.append({
                    'professeur_id': pid,
                    'professeur': getattr(prof, 'nom_complet', str(pid)),
                    'charge': round(charge, 2),
                    'plafond': round(plafond, 2),
                })

        # Cibles hebdomadaires par groupe : celles du calculateur d'heures.
        mini = CalculateurHeures.OBJECTIF_MIN_HEURES
        maxi = CalculateurHeures.OBJECTIF_MAX_HEURES
        groupes_entre = sum(1 for h in charges_groupes.values() if mini - 1e-6 <= h <= maxi + 1e-6)
        groupes_sous = sum(1 for h in charges_groupes.values() if h < mini - 1e-6)
        groupes_sur = sum(1 for h in charges_groupes.values() if h > maxi + 1e-6)

        return {
            'unites_planifiees': len(previsions),
            'heures_demandees': round(heures_demandees, 2),
            'professeurs_surcharges_avant': len(surcharges),
            'professeurs_surcharges_apres': len(surcharges),
            'professeurs_surcharges': surcharges[:50],
            'objectif_groupe_min_h': mini,
            'objectif_groupe_max_h': maxi,
            'groupes_dans_objectif': groupes_entre,
            'groupes_sous_objectif': groupes_sous,
            'groupes_au_dessus_objectif': groupes_sur,
            # Anciennes clés conservées pour le frontend existant.
            'groupes_entre_30_et_35h': groupes_entre,
            'groupes_sous_30h': groupes_sous,
            'groupes_au_dessus_35h': groupes_sur,
            'groupes_charges': len(charges_groupes),
        }

    def _resume_phase2(self, seances) -> Dict[str, Any]:
        """Synthèse de la phase 2 (blocs, séances simples, distance)."""
        blocs = len({s.bloc_id for s in seances if s.bloc_id is not None})
        simples = sum(1 for s in seances if s.nature == 'simple')
        distance = sum(1 for s in seances if s.mode == 'distance')
        sans_professeur = sum(1 for s in seances if not s.professeur_ids)
        return {
            'seances': len(seances),
            'blocs': blocs,
            'simples': simples,
            'a_distance': distance,
            'presentiel': len(seances) - distance,
            'sans_professeur': sans_professeur,
            'heures': round(len(seances) * 2.5, 2),
        }

    def _resume_phase3(self, resultat: ResultatPlacement, seances_a_placer, creneaux) -> Dict[str, Any]:
        """Synthèse de la phase 3 : les trois emplois et leurs indicateurs."""
        placees = len(resultat.seances_placees)
        non_placees = max(0, len(seances_a_placer) - placees)
        emplois = resultat.emplois or {}
        formateurs = emplois.get('formateurs', {})
        stagiaires = emplois.get('stagiaires', {})
        return {
            'statut': resultat.statut,
            'objectif': resultat.score_penalite,
            'borne': resultat.borne,
            'seances_placees': placees,
            'non_placees': non_placees,
            'heures_non_placees': round(non_placees * DUREE_SEANCE_H, 2),
            # Clés historiques (affichées par le tableau de bord).
            'heures_creuses_groupes': stagiaires.get('trous', 0),
            'heures_creuses_professeurs': formateurs.get('trous', 0),
            'journees_10h': stagiaires.get('journees_10h', 0),
            'temps_resolution_ms': resultat.temps_resolution_ms,
            # Détail des trois emplois.
            'emploi_formateurs': formateurs,
            'emploi_stagiaires': stagiaires,
            'emploi_salles': emplois.get('salles', {}),
            'etapes': resultat.etapes,
            'efm_hors_date': resultat.avertissements,
        }

    # ─── Persistance ─────────────────────────────────────────────────────────
    @transaction.atomic
    def _persister_seances(self, resultat: ResultatPlacement, groupes_cibles_ids=None) -> int:
        """
        Remplace les anciens brouillons modifiables de la semaine par les nouvelles séances.

        Lors d'une génération ciblée (``groupes_cibles_ids``), seuls les brouillons
        qui concernent les groupes régénérés sont supprimés : ceux des autres
        groupes sont conservés (ils ont servi d'occupations pendant le calcul).
        """
        anciens = Seance.objects.filter(
            semaine=self.semaine,
            statut=Seance.STATUT_BROUILLON,
            verrouillee=False,
            origine=Seance.ORIGINE_AUTO,
        )
        if groupes_cibles_ids is not None:
            anciens = anciens.filter(
                Q(seance_groupes__groupe_id__in=list(groupes_cibles_ids))
                | Q(seance_groupes__isnull=True)
            )
        ids = list(anciens.values_list('id', flat=True).distinct())
        for i in range(0, len(ids), 500):
            Seance.objects.filter(id__in=ids[i:i + 500]).delete()

        seances_a_creer: List[Seance] = []
        prof_ids_par_seance: List[List[int]] = []
        for sp in resultat.seances_placees:
            prof_ids = list(sp.professeur_ids)
            if not prof_ids and sp.professeur_id:
                prof_ids = [sp.professeur_id]
            prof_ids = list(dict.fromkeys(prof_ids))
            prof_ids_par_seance.append(prof_ids)
            seance_obj = Seance(
                unite_id=sp.unite_id,
                semaine=self.semaine,
                creneau_id=sp.creneau_id,
                salle_id=sp.salle_id,
                professeur_id=prof_ids[0] if prof_ids else None,
                mode=sp.mode,
                nature=sp.nature,
                bloc_no=sp.bloc_no,
                statut=Seance.STATUT_BROUILLON,
                origine=Seance.ORIGINE_AUTO,
                verrouillee=False,
                tache=self.tache,
            )
            seances_a_creer.append(seance_obj)

        # Insertion groupée des séances
        created_seances = Seance.objects.bulk_create(seances_a_creer)

        # Création des tables de liaison d'unicité SeanceGroupe et SeanceProfesseur
        seance_groupes: List[SeanceGroupe] = []
        seance_profs: List[SeanceProfesseur] = []

        for seance_obj, sp, prof_ids in zip(created_seances, resultat.seances_placees, prof_ids_par_seance):
            # Liaison pour chaque groupe (ex: 2 groupes si fusion)
            for gid in sp.groupe_ids:
                seance_groupes.append(
                    SeanceGroupe(
                        seance=seance_obj,
                        groupe_id=gid,
                        semaine=self.semaine,
                        creneau_id=sp.creneau_id,
                    )
                )

            # Liaison de tous les formateurs (co-enseignement)
            for pid in prof_ids:
                seance_profs.append(
                    SeanceProfesseur(
                        seance=seance_obj,
                        professeur_id=pid,
                        semaine=self.semaine,
                        creneau_id=sp.creneau_id,
                    )
                )

        if seance_groupes:
            SeanceGroupe.objects.bulk_create(seance_groupes)

        if seance_profs:
            SeanceProfesseur.objects.bulk_create(seance_profs)

        return len(created_seances)
