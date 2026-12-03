"""Étape 1 — Emploi des formateurs.

C'est le point de départ de la génération : on place chaque séance sur un
créneau de la semaine en partant de ce qui contraint le plus directement un
formateur (disponibilités, jours de congé, plafond hebdomadaire, une seule
séance à la fois, blocs de 5 h).  Les emplois des stagiaires et des salles en
sont ensuite *dérivés* (voir ``emploi_stagiaires`` et ``emploi_salles``).

Pourquoi les groupes apparaissent quand même ici
-------------------------------------------------
Une séance relie un formateur *et* des groupes.  Si l'on ignorait les groupes
à cette étape, deux formateurs différents pourraient faire cours au même
groupe au même créneau, et l'emploi du temps du stagiaire déduit serait
impossible.  L'unicité par groupe est donc une contrainte dure de l'étape 1 ;
en revanche **la qualité** de l'emploi des groupes (trous, journées de 10 h…)
passe après celle des formateurs :

* passe A : on minimise les pénalités propres aux formateurs (trous, EFM à
  la bonne date, créneaux préférés) ;
* passe B : on fige ce résultat (``F <= F*``) et, à qualité formateur égale,
  on minimise les pénalités des groupes.

Un emploi de groupe ne peut donc jamais dégrader l'emploi d'un formateur.
"""
from __future__ import annotations

import itertools
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Set, Tuple

from ortools.sat.python import cp_model

from .parametres import DUREE_SEANCE_H, Poids


@dataclass
class ResultatEmploiFormateurs:
    """Sortie de l'étape 1 : un créneau par séance."""

    succes: bool
    statut: str
    message: str = ""
    creneau_par_seance: Dict[int, int] = field(default_factory=dict)
    objectif_formateurs: int = 0
    objectif_stagiaires: int = 0
    borne: Optional[int] = None
    diagnostics: List[str] = field(default_factory=list)
    avertissements: List[str] = field(default_factory=list)
    temps_ms: int = 0


def charger_emplois_formateurs_semaine(semaine, professeurs, creneaux=None):
    """Charge l'emploi fixe (``EmploiFormateur``) et les contrats (``ContratFormateur``)
    des formateurs actifs pour une semaine pédagogique donnée.

    Retourne ``(emplois_fixes, profs_sans_emploi, contrats_profs)``.
    """
    from core.models import ContratFormateur, EmploiFormateur

    prof_ids = [p.id for p in professeurs]
    emplois_fixes: Dict[Tuple[int, int], dict] = {}
    profs_sans_emploi: Set[int] = set()
    contrats_profs: Dict[int, dict] = {}

    if not prof_ids:
        return emplois_fixes, profs_sans_emploi, contrats_profs

    contrats_par_prof: Dict[int, list] = defaultdict(list)
    for contrat in ContratFormateur.objects.filter(professeur_id__in=prof_ids).order_by('-date_debut', '-id'):
        contrats_par_prof[contrat.professeur_id].append(contrat)

    for prof in professeurs:
        liste = contrats_par_prof.get(prof.id, [])
        if not liste:
            contrats_profs[prof.id] = {
                'id': None,
                'reference': None,
                'volume_horaire_hebdo': None,
                'statut': 'aucun',
                'valide': False,
                'motif_invalide': "Aucun contrat enregistré",
            }
            continue

        choisi = None
        for contrat in liste:
            ok, _ = contrat.est_valide_pour_semaine(semaine)
            if ok:
                choisi = contrat
                break
        if choisi is None:
            choisi = liste[0]
        ok, motif = choisi.est_valide_pour_semaine(semaine)
        contrats_profs[prof.id] = {
            'id': choisi.id,
            'reference': choisi.reference,
            'volume_horaire_hebdo': float(choisi.volume_horaire_hebdo),
            'statut': choisi.statut,
            'valide': ok,
            'motif_invalide': motif,
        }

    s_deb = getattr(semaine, 'date_debut', None)
    s_fin = getattr(semaine, 'date_fin', None) or s_deb

    qs = EmploiFormateur.objects.filter(
        professeur_id__in=prof_ids,
        actif=True,
    ).select_related('creneau', 'contrat')
    if s_deb and s_fin:
        qs = qs.filter(date_debut__lte=s_fin, date_fin__gte=s_deb)

    priorite = {
        EmploiFormateur.TYPE_INDISPONIBLE: 3,
        EmploiFormateur.TYPE_COURS: 2,
        EmploiFormateur.TYPE_DISPONIBLE: 1,
    }
    profs_avec_emploi: Set[int] = set()
    for ef in qs:
        profs_avec_emploi.add(ef.professeur_id)
        cle = (ef.professeur_id, ef.creneau_id)
        existant = emplois_fixes.get(cle)
        if existant is None or priorite.get(ef.type, 0) >= priorite.get(existant['type'], 0):
            emplois_fixes[cle] = {
                'id': ef.id,
                'type': ef.type,
                'libelle': ef.libelle or '',
                'contrat_id': ef.contrat_id,
                'lie_a_seance': False,
            }

    profs_sans_emploi = {pid for pid in prof_ids if pid not in profs_avec_emploi}
    return emplois_fixes, profs_sans_emploi, contrats_profs


class EmploiFormateurs:
    """Construit et résout l'emploi des formateurs (CP-SAT)."""

    # Tolérance (en points de pénalité) accordée à la passe B sur la qualité
    # de l'emploi des formateurs obtenue en passe A.  0 = ne jamais dégrader.
    TOLERANCE_FORMATEURS = 0

    # Écart relatif toléré avec la borne pour arrêter la passe B (2 % ≈ quelques
    # dizaines de points de pénalité) : évite de passer des dizaines de secondes
    # à prouver l'optimalité d'un emploi déjà excellent.
    ECART_RELATIF_PASSE_B = 0.02

    # Durée maximale de la passe B (en secondes) : la solution est généralement
    # trouvée en quelques secondes, la fin du temps ne sert qu'à la prouver optimale.
    BUDGET_MAX_PASSE_B_S = 5.0

    def __init__(
        self,
        seances,
        creneaux,
        professeurs_map: Dict[int, object],
        salles,
        candidats_salles: Dict[int, List[object]],
        disponibilites: Dict[Tuple[int, int], str],
        occupations_groupes: Set[Tuple[int, int]],
        occupations_profs: Set[Tuple[int, int]],
        occupations_salles: Set[Tuple[int, int]],
        charges_conservees: Optional[Dict[int, float]] = None,
        poids: Optional[Poids] = None,
        emplois_fixes: Optional[Dict[Tuple[int, int], dict]] = None,
        profs_sans_emploi: Optional[Iterable[int]] = None,
        contrats_profs: Optional[Dict[int, dict]] = None,
        semaine_numero: Optional[int] = None,
    ):
        self.seances = list(seances)
        self.creneaux = sorted(creneaux, key=lambda c: (c.jour, c.numero_seance))
        self.professeurs_map = professeurs_map
        self.salles = salles
        self.candidats_salles = candidats_salles
        self.disponibilites = disponibilites
        self.occ_groupes = set(occupations_groupes)
        self.occ_profs = set(occupations_profs)
        self.occ_salles = set(occupations_salles)
        self.charges_conservees = charges_conservees or {}
        self.poids = poids or Poids()
        self.emplois_fixes = emplois_fixes
        self.profs_sans_emploi = set(profs_sans_emploi or ())
        self.contrats_profs = dict(contrats_profs or {})
        self.semaine_numero = semaine_numero

        # Contrainte dure : les créneaux marqués 'indisponible' ou déjà occupés par
        # un 'cours' fixe deviennent des occupations formateur.
        if self.emplois_fixes is not None:
            for (pid, cid), entry in self.emplois_fixes.items():
                if entry.get('type') == 'indisponible':
                    self.occ_profs.add((cid, pid))
                elif entry.get('type') == 'cours' and not entry.get('lie_a_seance'):
                    self.occ_profs.add((cid, pid))

        self.creneaux_map = {c.id: c for c in self.creneaux}
        self.par_jour: Dict[int, Dict[int, object]] = defaultdict(dict)
        for c in self.creneaux:
            self.par_jour[c.jour][c.numero_seance] = c

        # Paires de créneaux consécutifs d'un bloc de 5 h : (S1,S2) et (S3,S4).
        self.paires_blocs: List[Tuple[int, int]] = []
        for jour, slots in self.par_jour.items():
            for debut in (1, 3):
                if debut in slots and debut + 1 in slots:
                    self.paires_blocs.append((slots[debut].id, slots[debut + 1].id))

        self.blocs: Dict[int, List[object]] = defaultdict(list)
        for s in self.seances:
            if s.bloc_id is not None:
                self.blocs[s.bloc_id].append(s)
        for b in self.blocs.values():
            b.sort(key=lambda s: (s.bloc_part or 0, s.id))

        # Index séances ↔ ressources
        self.seances_par_groupe: Dict[int, List[int]] = defaultdict(list)
        self.seances_par_prof: Dict[int, List[int]] = defaultdict(list)
        for s in self.seances:
            for gid in s.groupe_ids:
                self.seances_par_groupe[gid].append(s.id)
            for pid in s.professeur_ids:
                if pid in self.professeurs_map:
                    self.seances_par_prof[pid].append(s.id)
        self.seance_par_id = {s.id: s for s in self.seances}

        self.autorises: Dict[int, List[int]] = {}
        self.X: Dict[Tuple[int, int], cp_model.IntVar] = {}

    # ─── Créneaux autorisés (pré-filtrage) ────────────────────────────────
    def _creneau_libre_pour(self, s, c) -> bool:
        for gid in s.groupe_ids:
            if (c.id, gid) in self.occ_groupes:
                return False
        for pid in s.professeur_ids:
            if pid not in self.professeurs_map:
                continue
            if (c.id, pid) in self.occ_profs:
                return False
            if self.emplois_fixes is not None:
                if pid in self.profs_sans_emploi:
                    return False
                contrat_info = self.contrats_profs.get(pid)
                if contrat_info and contrat_info.get('statut') != 'aucun' and not contrat_info.get('valide', True):
                    return False
                entry = self.emplois_fixes.get((pid, c.id))
                if entry is None:
                    return False
                if entry.get('type') == 'indisponible':
                    return False
                if entry.get('type') == 'cours' and not entry.get('lie_a_seance'):
                    return False
            elif self.disponibilites.get((pid, c.id)) == 'bloque':
                return False
        return True

    def _libelle_creneau(self, cid: int) -> str:
        c = self.creneaux_map.get(cid)
        if c is None:
            return f"créneau #{cid}"
        jours = {1: 'Lundi', 2: 'Mardi', 3: 'Mercredi', 4: 'Jeudi', 5: 'Vendredi', 6: 'Samedi'}
        return f"{jours.get(c.jour, f'J{c.jour}')} S{c.numero_seance}"

    def _plafond_effectif_prof(self, pid: int) -> Tuple[Optional[float], Optional[str]]:
        """Retourne ``(plafond_heures, ref_contrat)``. Si le contrat prévoit moins
        d'heures que ``Professeur.heures_max_semaine``, le contrat s'applique."""
        plafond_prof = getattr(self.professeurs_map[pid], 'heures_max_semaine', None)
        contrat_info = self.contrats_profs.get(pid) or {}
        plafond_contrat = contrat_info.get('volume_horaire_hebdo')
        ref = contrat_info.get('reference')

        val_prof = float(plafond_prof) if plafond_prof else None
        val_contrat = float(plafond_contrat) if plafond_contrat else None
        if val_prof is not None and val_contrat is not None:
            if val_contrat <= val_prof:
                return val_contrat, ref
            return val_prof, None
        if val_contrat is not None:
            return val_contrat, ref
        return val_prof, None

    def _calculer_autorises(self) -> None:
        for s in self.seances:
            self.autorises[s.id] = [c.id for c in self.creneaux if self._creneau_libre_pour(s, c)]

        # Propagation des blocs : une moitié n'est possible que si l'autre
        # moitié peut occuper le créneau voisin.
        for pair in self.blocs.values():
            if len(pair) != 2:
                continue
            s1, s2 = pair
            ok1, ok2 = set(self.autorises[s1.id]), set(self.autorises[s2.id])
            valides = [(a, b) for a, b in self.paires_blocs if a in ok1 and b in ok2]
            self.autorises[s1.id] = sorted({a for a, _ in valides})
            self.autorises[s2.id] = sorted({b for _, b in valides})

    # ─── Diagnostics ──────────────────────────────────────────────────────
    def _causes_blocage_prof(self, pid: int) -> List[str]:
        """Détaille les créneaux bloqués par l'emploi fixe pour un formateur."""
        if self.emplois_fixes is None:
            return []
        indispos = []
        cours = []
        non_config = 0
        for c in self.creneaux:
            entry = self.emplois_fixes.get((pid, c.id))
            if entry is None:
                non_config += 1
            elif entry.get('type') == 'indisponible':
                motif = f" ({entry['libelle']})" if entry.get('libelle') else ""
                indispos.append(f"{self._libelle_creneau(c.id)}{motif}")
            elif entry.get('type') == 'cours' and not entry.get('lie_a_seance'):
                lib = f" ({entry['libelle']})" if entry.get('libelle') else ""
                cours.append(f"{self._libelle_creneau(c.id)}{lib}")
        causes = []
        if indispos:
            causes.append("créneaux indisponibles : " + ", ".join(indispos[:6]) + (" …" if len(indispos) > 6 else ""))
        if cours:
            causes.append("créneaux occupés par cours fixe : " + ", ".join(cours[:6]) + (" …" if len(cours) > 6 else ""))
        if non_config:
            causes.append(f"{non_config} créneau(x) non configuré(s)")
        return causes

    def diagnostiquer(self) -> List[str]:
        """Explications lisibles quand le problème est impossible."""
        messages: List[str] = []
        sem_txt = f" sur la semaine {self.semaine_numero}" if self.semaine_numero else ""

        if self.emplois_fixes is not None:
            for pid in sorted(self.seances_par_prof):
                nom = getattr(self.professeurs_map[pid], 'nom_complet', pid)
                c_info = self.contrats_profs.get(pid) or {}
                if pid in self.profs_sans_emploi:
                    extra = " (aucun contrat actif)" if c_info.get('statut') == 'aucun' else ""
                    messages.append(
                        f"emploi non configuré pour le formateur {nom}{sem_txt}{extra}"
                    )
                elif c_info and c_info.get('statut') != 'aucun' and not c_info.get('valide', True):
                    messages.append(
                        f"{c_info.get('motif_invalide', 'Contrat invalide')} pour le formateur {nom}{sem_txt}"
                    )

        def libelle(s) -> str:
            profs_noms = [
                getattr(self.professeurs_map[p], 'nom_complet', str(p))
                for p in s.professeur_ids if p in self.professeurs_map
            ]
            return f"{s.module_code} (groupes {list(s.groupe_ids)}, formateurs {profs_noms or list(s.professeur_ids)})"

        sans = [s for s in self.seances if not self.autorises.get(s.id)]
        if sans:
            details_profs = []
            profs_impliques = sorted({pid for s in sans for pid in s.professeur_ids if pid in self.professeurs_map})
            for pid in profs_impliques[:4]:
                if pid in self.profs_sans_emploi:
                    continue
                causes = self._causes_blocage_prof(pid)
                if causes:
                    nom = getattr(self.professeurs_map[pid], 'nom_complet', pid)
                    details_profs.append(f"{nom} [{'; '.join(causes)}]")
            suffixe = " — Causes emploi fixe : " + " | ".join(details_profs) if details_profs else ""
            messages.append(
                "séance(s) sans aucun créneau possible : "
                + " ; ".join(libelle(s) for s in sans[:6])
                + (" …" if len(sans) > 6 else "")
                + suffixe
            )

        for pid, sids in self.seances_par_prof.items():
            if pid in self.profs_sans_emploi:
                continue
            libres = {cid for sid in sids for cid in self.autorises[sid]}
            if len(sids) > len(libres):
                nom = getattr(self.professeurs_map[pid], 'nom_complet', pid)
                causes = self._causes_blocage_prof(pid)
                detail = f" ({'; '.join(causes)})" if causes else ""
                messages.append(
                    f"formateur {nom} : {len(sids)} séance(s) à placer pour "
                    f"{len(libres)} créneau(x) disponible(s){detail}"
                )
        for gid, sids in self.seances_par_groupe.items():
            libres = {cid for sid in sids for cid in self.autorises[sid]}
            if len(sids) > len(libres):
                messages.append(
                    f"groupe {gid} : {len(sids)} séance(s) à placer pour "
                    f"{len(libres)} créneau(x) disponible(s)"
                )
        return messages

    def depassements_plafond(self) -> List[str]:
        """Formateurs dont la charge à placer dépasse le plafond hebdomadaire.

        Chaque séance est placée exactement une fois, la charge d'un formateur
        est donc connue avant la résolution : c'est une vérification, pas une
        contrainte du modèle.  Les séances déjà conservées sont déduites.
        Si le contrat prévoit un volume inférieur à ``heures_max_semaine``,
        c'est le contrat qui s'applique.
        """
        messages = []
        for pid, sids in self.seances_par_prof.items():
            plafond_h, ref_contrat = self._plafond_effectif_prof(pid)
            if not plafond_h:
                continue
            reste_h = float(plafond_h) - float(self.charges_conservees.get(pid, 0.0))
            max_seances = max(0, int((reste_h + 1e-9) / DUREE_SEANCE_H))
            if len(sids) > max_seances:
                nom = getattr(self.professeurs_map[pid], 'nom_complet', pid)
                source_txt = f" (contrat {ref_contrat} : {float(plafond_h):g} h max)" if ref_contrat else f" ({float(plafond_h):g} h max)"
                messages.append(
                    f"plafond hebdomadaire dépassé pour {nom} : {len(sids)} séance(s) "
                    f"demandée(s), {max_seances} possible(s){source_txt}"
                )
        return messages

    def _diagnostiquer_conflits_combinatoires(self) -> List[str]:
        """Produit un diagnostic ciblé lorsque CP-SAT échoue malgré des domaines non vides."""
        indices: List[str] = []
        for pid, sids in self.seances_par_prof.items():
            libres = sorted({cid for sid in sids for cid in self.autorises.get(sid, ())})
            if len(libres) <= len(sids) + 1:
                nom = getattr(self.professeurs_map[pid], 'nom_complet', pid)
                slots_txt = ", ".join(self._libelle_creneau(cid) for cid in libres[:6])
                modules_txt = ", ".join(sorted({self.seance_par_id[sid].module_code for sid in sids}))
                causes = self._causes_blocage_prof(pid)
                extra = f" ; {'; '.join(causes)}" if causes else ""
                indices.append(
                    f"formateur {nom} contraint sur {len(libres)} créneau(x) [{slots_txt}] "
                    f"pour {len(sids)} séance(s) [{modules_txt}]{extra}"
                )
        return indices

    def _avertissements_contrats(self) -> List[str]:
        """Signale les formateurs sollicités qui n'ont pas de contrat actif rattaché."""
        if self.emplois_fixes is None:
            return []
        alertes: List[str] = []
        for pid in sorted(self.seances_par_prof):
            c_info = self.contrats_profs.get(pid)
            if c_info and c_info.get('statut') == 'aucun':
                nom = getattr(self.professeurs_map[pid], 'nom_complet', pid)
                alertes.append(f"Formateur {nom} sans contrat actif associé.")
        return alertes

    # ─── Modèle ───────────────────────────────────────────────────────────
    def _occ(self, ids: Iterable[int], cid: int):
        """Somme des variables ``X[s, c]`` de ces séances (ou None si aucune)."""
        termes = [self.X[sid, cid] for sid in ids if (sid, cid) in self.X]
        return sum(termes) if termes else None

    def _ajouter_variables_et_contraintes(self, m: cp_model.CpModel) -> None:
        for s in self.seances:
            for cid in self.autorises[s.id]:
                self.X[s.id, cid] = m.NewBoolVar(f"x_{s.id}_{cid}")
            m.AddExactlyOne([self.X[s.id, cid] for cid in self.autorises[s.id]])

        # Blocs : les deux séances occupent S1+S2 ou S3+S4 du même jour.
        for pair in self.blocs.values():
            if len(pair) != 2:
                continue
            s1, s2 = pair
            partenaire = {a: b for a, b in self.paires_blocs}
            for cid in self.autorises[s1.id]:
                m.Add(self.X[s1.id, cid] == self.X[s2.id, partenaire[cid]])

        # Un groupe ne suit qu'une séance à la fois.
        for gid, sids in self.seances_par_groupe.items():
            for c in self.creneaux:
                variables = [self.X[sid, c.id] for sid in sids if (sid, c.id) in self.X]
                if len(variables) > 1:
                    m.AddAtMostOne(variables)

        # Un formateur n'enseigne qu'une séance à la fois.
        for pid, sids in self.seances_par_prof.items():
            for c in self.creneaux:
                variables = [self.X[sid, c.id] for sid in sids if (sid, c.id) in self.X]
                if len(variables) > 1:
                    m.AddAtMostOne(variables)

        self._ajouter_capacite_salles(m)

    def _ajouter_capacite_salles(self, m: cp_model.CpModel) -> None:
        """Garantit que l'étape 3 (salles) aura toujours une solution.

        Condition de Hall sur les types de salles : pour tout ensemble ``T`` de
        types, les séances qui ne peuvent aller que dans ``T`` ne dépassent
        jamais le nombre de salles libres de ces types, à chaque créneau.
        Les salles d'un même type étant interchangeables, c'est exact.
        """
        physiques = [r for r in self.salles if r.actif and r.type_salle.code != 'TEAM']
        types_present = sorted({r.type_salle_id for r in physiques})
        presentiel = [s for s in self.seances if s.mode == 'presentiel']
        if not presentiel or not types_present:
            return

        types_candidats = {
            s.id: frozenset(r.type_salle_id for r in self.candidats_salles.get(s.id, []))
            for s in presentiel
        }
        libres: Dict[Tuple[int, int], int] = {}
        for c in self.creneaux:
            for t in types_present:
                libres[c.id, t] = sum(
                    1 for r in physiques
                    if r.type_salle_id == t and (c.id, r.id) not in self.occ_salles
                )

        deja: Set[Tuple[int, ...]] = set()
        for taille in range(1, len(types_present) + 1):
            for sous_ensemble in itertools.combinations(types_present, taille):
                T = frozenset(sous_ensemble)
                confinees = [
                    s.id for s in presentiel
                    if types_candidats[s.id] and types_candidats[s.id] <= T
                ]
                if not confinees:
                    continue
                signature = tuple(sorted(confinees))
                if signature in deja:
                    continue
                deja.add(signature)
                for c in self.creneaux:
                    variables = [self.X[sid, c.id] for sid in confinees if (sid, c.id) in self.X]
                    if not variables:
                        continue
                    capacite = sum(libres[c.id, t] for t in T)
                    if len(variables) > capacite:
                        m.Add(sum(variables) <= capacite)

    # ─── Pénalités ────────────────────────────────────────────────────────
    def _termes_trous(self, m, occ_par_numero: Dict[int, object], poids: int, nom: str) -> list:
        """Pénalise chaque créneau vide situé entre deux créneaux occupés.

        Pour un créneau intermédiaire ``j`` et deux créneaux ``i < j < k`` :
        ``occ_i + occ_k - occ_j - 1 <= trou_j``.  Cela couvre aussi le cas
        S1 + S4 (deux créneaux vides au milieu), que l'ancien modèle ignorait.
        """
        numeros = sorted(occ_par_numero)
        termes = []
        for idx in range(1, len(numeros) - 1):
            j = numeros[idx]
            trou = None
            for i in numeros[:idx]:
                for k in numeros[idx + 1:]:
                    if occ_par_numero[i] is None or occ_par_numero[k] is None:
                        continue
                    if trou is None:
                        trou = m.NewBoolVar(f"trou_{nom}_{j}")
                    milieu = occ_par_numero[j] if occ_par_numero[j] is not None else 0
                    m.Add(occ_par_numero[i] + occ_par_numero[k] - milieu - 1 <= trou)
            if trou is not None:
                termes.append(poids * trou)
        return termes

    def _penalites_formateurs(self, m) -> list:
        termes = []
        P = self.poids

        # EFM : le plus près possible de la date prévue (écart en jours).
        for s in self.seances:
            if s.nature == 'examen' and s.jour_efm:
                for cid in self.autorises[s.id]:
                    ecart = abs(self.creneaux_map[cid].jour - s.jour_efm)
                    if ecart:
                        termes.append(P.efm_par_jour * ecart * self.X[s.id, cid])

        # Trous dans la journée d'un formateur.
        for pid, sids in self.seances_par_prof.items():
            for jour, slots in self.par_jour.items():
                occ = {n: self._occ(sids, c.id) for n, c in slots.items()}
                termes += self._termes_trous(m, occ, P.trou_formateur, f"p{pid}_j{jour}")
        return termes

    def _bonus_preferences(self) -> list:
        """Créneaux « préférés » (inactif lorsque l'emploi fixe est la source de vérité)."""
        if self.emplois_fixes is not None:
            return []
        termes = []
        for pid, sids in self.seances_par_prof.items():
            for c in self.creneaux:
                if self.disponibilites.get((pid, c.id)) == 'prefere':
                    occ = self._occ(sids, c.id)
                    if occ is not None:
                        termes.append(-self.poids.preference * occ)
        return termes

    def _penalites_groupes(self, m) -> list:
        termes = []
        P = self.poids
        for gid, sids in self.seances_par_groupe.items():
            jours_actifs: Dict[int, object] = {}
            for jour, slots in self.par_jour.items():
                occ = {n: self._occ(sids, c.id) for n, c in slots.items()}
                termes += self._termes_trous(m, occ, P.trou_groupe, f"g{gid}_j{jour}")

                presentes = [v for v in occ.values() if v is not None]
                if not presentes:
                    continue
                total = sum(presentes)
                nb = len(slots)

                actif = m.NewBoolVar(f"g{gid}_j{jour}_actif")
                m.Add(total >= actif)
                m.Add(total <= nb * actif)
                jours_actifs[jour] = actif

                if nb >= 4:
                    complet = m.NewBoolVar(f"g{gid}_j{jour}_10h")
                    m.Add(total >= 4 * complet)
                    termes.append(P.journee_10h * complet)

                surcharge = m.NewIntVar(0, max(0, nb - 2), f"g{gid}_j{jour}_surcharge")
                m.Add(surcharge >= total - 2)
                termes.append(P.surcharge * surcharge)

            for jour in self.par_jour:
                if jour <= 5:
                    actif = jours_actifs.get(jour)
                    if actif is not None:
                        termes.append(P.jour_vide * (1 - actif))
        return termes

    # ─── Résolution ───────────────────────────────────────────────────────
    def resoudre(self, temps_max_s: float = 60.0) -> ResultatEmploiFormateurs:
        debut = time.time()
        self._calculer_autorises()

        diagnostics = self.depassements_plafond() + self.diagnostiquer()
        if diagnostics and (
            any(not self.autorises.get(s.id) for s in self.seances)
            or any(d.startswith('plafond hebdomadaire') for d in diagnostics)
            or any(d.startswith('emploi non configuré') for d in diagnostics)
            or any(d.startswith('Contrat ') for d in diagnostics)
            or any('séance(s) à placer pour' in d for d in diagnostics)
        ):
            return ResultatEmploiFormateurs(
                succes=False,
                statut='INFEASIBLE',
                message="Emploi des formateurs impossible : " + "; ".join(diagnostics[:5]),
                diagnostics=diagnostics,
                avertissements=diagnostics,
                temps_ms=int((time.time() - debut) * 1000),
            )

        m = cp_model.CpModel()
        self._ajouter_variables_et_contraintes(m)
        F = sum(self._penalites_formateurs(m))
        G = sum(self._penalites_groupes(m)) + sum(self._bonus_preferences())

        # ── Passe A : qualité de l'emploi des formateurs ─────────────────
        budget_a = max(3.0, 0.35 * float(temps_max_s))
        m.Minimize(F)
        solveur = cp_model.CpSolver()
        solveur.parameters.max_time_in_seconds = budget_a
        solveur.parameters.num_workers = 4
        statut_a = solveur.Solve(m)
        nom_a = solveur.StatusName(statut_a)

        if statut_a not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            ms = int((time.time() - debut) * 1000)
            if not diagnostics:
                diagnostics = self._diagnostiquer_conflits_combinatoires()
            if statut_a == cp_model.UNKNOWN:
                message = f"Délai de {budget_a:.0f}s dépassé pendant l'emploi des formateurs."
            else:
                message = (
                    "Aucun emploi des formateurs ne respecte toutes les contraintes"
                    + (" : " + "; ".join(diagnostics[:5]) if diagnostics else ".")
                )
            return ResultatEmploiFormateurs(
                succes=False, statut=nom_a, message=message,
                diagnostics=diagnostics, avertissements=diagnostics, temps_ms=ms,
            )

        creneau_a = self._extraire(solveur)
        self.temps_passe_a_ms = int((time.time() - debut) * 1000)
        f_etoile = int(round(solveur.ObjectiveValue()))
        borne_a = int(solveur.BestObjectiveBound())

        # ── Passe B : emploi des groupes, sans dégrader celui des formateurs ──
        creneau_final, g_val, statut_final = creneau_a, 0, nom_a
        reste = min(self.BUDGET_MAX_PASSE_B_S, max(3.0, float(temps_max_s) - (time.time() - debut)))
        if not isinstance(F, int):
            m.Add(F <= f_etoile + self.TOLERANCE_FORMATEURS)
        m.Minimize(G)
        m.ClearHints()
        for (sid, cid), var in self.X.items():
            m.AddHint(var, 1 if creneau_a[sid] == cid else 0)
        solveur_b = cp_model.CpSolver()
        solveur_b.parameters.max_time_in_seconds = reste
        solveur_b.parameters.num_workers = 4
        solveur_b.parameters.relative_gap_limit = self.ECART_RELATIF_PASSE_B
        statut_b = solveur_b.Solve(m)
        if statut_b in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            creneau_final = self._extraire(solveur_b)
            g_val = int(round(solveur_b.ObjectiveValue()))
            statut_final = solveur_b.StatusName(statut_b)

        return ResultatEmploiFormateurs(
            succes=True,
            statut=statut_final if statut_final == 'OPTIMAL' and nom_a == 'OPTIMAL' else 'FEASIBLE',
            message="Emploi des formateurs établi.",
            creneau_par_seance=creneau_final,
            objectif_formateurs=f_etoile,
            objectif_stagiaires=g_val,
            borne=borne_a,
            diagnostics=diagnostics,
            avertissements=self._avertissements_contrats() + self._avertissements_efm(creneau_final),
            temps_ms=int((time.time() - debut) * 1000),
        )

    def _extraire(self, solveur) -> Dict[int, int]:
        resultat: Dict[int, int] = {}
        for (sid, cid), var in self.X.items():
            if solveur.Value(var) == 1:
                resultat[sid] = cid
        return resultat

    def _avertissements_efm(self, creneau_par_seance: Dict[int, int]) -> List[str]:
        """EFM qui n'ont pas pu être placés à leur date, avec la cause probable."""
        alertes: List[str] = []
        for s in self.seances:
            if s.nature != 'examen' or not s.jour_efm:
                continue
            c = self.creneaux_map[creneau_par_seance[s.id]]
            if c.jour == s.jour_efm:
                continue
            causes = []
            for pid in s.professeur_ids:
                prof = self.professeurs_map.get(pid)
                if prof is None:
                    continue
                ce_jour = [
                    t for t in self.seances_par_prof[pid]
                    if t != s.id and (self.seance_par_id[t].nature == 'examen'
                                      and self.seance_par_id[t].jour_efm == s.jour_efm)
                ]
                if len(ce_jour) + 1 > len(self.par_jour.get(s.jour_efm, {})) // 2:
                    causes.append(
                        f"{prof.nom_complet} a {len(ce_jour) + 1} EFM le même jour"
                    )
            alertes.append(
                f"EFM {s.module_code} (groupes {list(s.groupe_ids)}) prévu le jour {s.jour_efm}, "
                f"placé le jour {c.jour}"
                + (" — " + ", ".join(causes) if causes else " — jour saturé ou indisponible")
            )
        return alertes
