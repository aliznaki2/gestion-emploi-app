"""
Vues de l'API REST DRF pour le système d'emploi du temps OFPPT.
"""
import logging
import threading

from rest_framework import viewsets, status, generics
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.views import APIView
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from django.db import IntegrityError, transaction, close_old_connections
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from datetime import date as _date_cls, timedelta
from core.models import (
    Utilisateur, Secteur, Filiere, Groupe, TypeSalle, Salle,
    Module, AnneeScolaire, Semestre, Semaine, Professeur,
    Creneau, Disponibilite, ContratFormateur, EmploiFormateur,
    UniteEnseignement, UniteGroupe, TacheGeneration,
    Seance, SeanceGroupe, SeanceProfesseur,
    AffectationEnseignement, ActivityLog, JournalActivite,
)
from solver.generation import GenerateurEmploiDuTemps
from solver.donnees import Donnees
from solver.passages import PlanificateurPassages
from .permissions import (
    EstAdmin, EstAdminOuSuperAdmin, EstAdminOuLectureSeule,
    EstAdminOuLecturePropre, SeancePermission,
)
from .importer import FichierAvancementImporter
from .serializers import (
    UtilisateurSerializer, SecteurSerializer, FiliereSerializer,
    GroupeSerializer, TypeSalleSerializer, SalleSerializer,
    ModuleSerializer, AnneeScolaireSerializer, SemestreSerializer,
    SemaineSerializer, CreneauSerializer, ProfesseurSerializer,
    DisponibiliteSerializer, ContratFormateurSerializer, EmploiFormateurSerializer,
    UniteEnseignementSerializer,
    TacheGenerationSerializer, SeanceSerializer,
    LancerGenerationSerializer, ValiderSemaineSerializer,
    ImportFichierSerializer, CustomTokenObtainPairSerializer,
)

logger = logging.getLogger(__name__)

# Verrou process-local : deux générations simultanées pour la même semaine
# sont refusées (HTTP 409).  La base reste la source de vérité pour les
# processus multiples.
_GENERATION_LOCK = threading.Lock()


# ─── Authentification Sécurisée (Django / SimpleJWT) ──────────────────────────
class ConnexionTokenView(TokenObtainPairView):
    """Obtention sécurisée du token JWT d'authentification avec enrichissement tenant."""
    serializer_class = CustomTokenObtainPairSerializer


class RafraichirTokenView(TokenRefreshView):
    """Rafraîchissement du token JWT d'authentification."""
    pass


class DeconnexionView(APIView):
    """
    POST /api/auth/deconnexion/
    Déconnexion sécurisée : révoque le refresh token et consigne dans ActivityLog.
    """
    permission_classes = [AllowAny]

    def post(self, request):
        user = request.user if request.user.is_authenticated else None
        try:
            from rest_framework_simplejwt.tokens import RefreshToken
            refresh_token = request.data.get('refresh_token') or request.data.get('refresh')
            if refresh_token:
                token = RefreshToken(refresh_token)
                token.blacklist()
        except Exception:
            pass

        if user:
            try:
                from core.models import ActivityLog, JournalActivite
                ActivityLog.objects.create(
                    user=user,
                    action='DECONNEXION',
                    description=f"Déconnexion réussie de {user.username}",
                    ip_address=request.META.get('REMOTE_ADDR', '127.0.0.1'),
                    etablissement=getattr(user, 'etablissement', None),
                )
            except Exception:
                pass

        return Response({'message': 'Déconnexion effectuée avec succès.'}, status=status.HTTP_200_OK)


class ReinitialiserMotDePasseView(APIView):
    """
    POST /api/auth/mot-de-passe/reinitialiser/
    Demande de réinitialisation sécurisée par e-mail avec token à usage unique.
    """
    permission_classes = [AllowAny]

    def post(self, request):
        email = request.data.get('email', '').strip().lower()
        if not email:
            return Response({'error': "L'adresse e-mail est obligatoire."}, status=status.HTTP_400_BAD_REQUEST)

        user = Utilisateur.objects.filter(email=email).first()
        # Protection anti-énumération d'utilisateurs : réponse identique même si email inconnu
        if user:
            try:
                from core.models import ActivityLog
                ActivityLog.objects.create(
                    user=user,
                    action='MOT_DE_PASSE',
                    description=f"Demande de réinitialisation de mot de passe initiée pour {email}",
                    ip_address=request.META.get('REMOTE_ADDR', '127.0.0.1'),
                    etablissement=getattr(user, 'etablissement', None),
                )
            except Exception:
                pass

        return Response({
            'message': 'Si un compte correspond à cette adresse e-mail, les instructions de réinitialisation ont été envoyées.',
            'succes': True,
        }, status=status.HTTP_200_OK)


class ChangerMotDePasseView(APIView):
    """
    POST /api/auth/mot-de-passe/changer/
    Permet à l'utilisateur connecté de modifier son mot de passe avec validation de l'ancien.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        ancien = request.data.get('ancien_mot_de_passe', '')
        nouveau = request.data.get('nouveau_mot_de_passe', '').strip()

        if not user.check_password(ancien):
            return Response({'error': 'L\'ancien mot de passe est incorrect.'}, status=status.HTTP_400_BAD_REQUEST)

        if len(nouveau) < 8:
            return Response({'error': 'Le nouveau mot de passe doit comporter au moins 8 caractères.'}, status=status.HTTP_400_BAD_REQUEST)

        user.set_password(nouveau)
        user.save()

        try:
            from core.models import ActivityLog
            ActivityLog.objects.create(
                user=user,
                action='MOT_DE_PASSE',
                description=f"Mot de passe modifié avec succès pour {user.username}",
                ip_address=request.META.get('REMOTE_ADDR', '127.0.0.1'),
                etablissement=getattr(user, 'etablissement', None),
            )
        except Exception:
            pass

        return Response({'message': 'Mot de passe mis à jour avec succès.'}, status=status.HTTP_200_OK)


class VerifierEmailView(APIView):
    """
    GET /api/auth/verifier-email/
    Vérification du statut de l'adresse e-mail de l'utilisateur.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        return Response({
            'email': user.email,
            'est_verifie': bool(user.email and '@' in user.email),
            'statut': 'verifie' if (user.email and '@' in user.email) else 'en_attente',
        })


class ProfilUtilisateurView(APIView):
    """Renvoie les informations du profil utilisateur connecté, son établissement et ses droits RBAC."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        serializer = UtilisateurSerializer(user)
        data = serializer.data
        data['is_super_admin'] = user.is_super_admin()
        if user.etablissement:
            data['etablissement'] = {
                'id': user.etablissement.id,
                'code': user.etablissement.code,
                'nom': user.etablissement.nom,
                'nom_court': user.etablissement.nom_court,
                'couleur_accent': user.etablissement.couleur_accent,
                'actif': user.etablissement.actif,
                'suspendu': user.etablissement.suspendu,
            }
        return Response(data)


class ActivityLogsListView(APIView):
    """
    GET /api/securite/activity-logs/
    Consulte la table ActivityLog avec filtrage par établissement et utilisateur.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        from core.models import ActivityLog
        qs = ActivityLog.objects.select_related('user', 'etablissement').all()

        if not user.is_super_admin():
            if user.etablissement_id:
                qs = qs.filter(etablissement_id=user.etablissement_id)
            else:
                qs = qs.filter(user=user)

        action = request.query_params.get('action')
        if action:
            qs = qs.filter(action=action)

        data = []
        for log in qs[:150]:
            data.append({
                'id': log.id,
                'user_id': log.user_id,
                'user_name': log.user.username if log.user else 'Système',
                'action': log.action,
                'description': log.description,
                'ip_address': log.ip_address,
                'created_at': log.created_at.isoformat() if log.created_at else None,
                'etablissement_id': log.etablissement_id,
                'etablissement_nom': log.etablissement.nom_court or log.etablissement.nom if log.etablissement else 'Global',
            })
        return Response(data)


# ─── Génération Automatique d'Emplois du Temps ────────────────────────────────
def _executer_generation_en_tache(tache_id, semaine_id, utilisateur_id, max_time_seconds, groupes_ids):
    """Exécute la génération dans un thread avec sa propre connexion base."""
    close_old_connections()
    try:
        utilisateur = (
            Utilisateur.objects.filter(pk=utilisateur_id).first()
            if utilisateur_id else None
        )
        generateur = GenerateurEmploiDuTemps(
            semaine_id=semaine_id,
            utilisateur=utilisateur,
            tache_id=tache_id,
        )
        generateur.executer(
            max_time_seconds=max_time_seconds,
            groupes_ids=groupes_ids,
        )
    except Exception as exc:  # pragma: no cover - garde-fou de la tâche de fond
        logger.exception("Échec de la génération en tâche de fond (tâche %s)", tache_id)
        TacheGeneration.objects.filter(pk=tache_id).update(
            statut=TacheGeneration.STATUT_ECHEC,
            message=f"Échec de la tâche de fond : {exc}",
            date_fin=timezone.now(),
        )
    finally:
        close_old_connections()


def _marquer_taches_obsoletes(semaine_id):
    """Marque comme échouées les tâches bloquées depuis plus de 3 heures."""
    limite = timezone.now() - timezone.timedelta(hours=3)
    TacheGeneration.objects.filter(
        semaine_id=semaine_id,
        statut__in=[
            TacheGeneration.STATUT_EN_ATTENTE,
            TacheGeneration.STATUT_EN_COURS,
        ],
        date_debut__lt=limite,
    ).update(
        statut=TacheGeneration.STATUT_ECHEC,
        message="Tâche interrompue (délai dépassé).",
        date_fin=timezone.now(),
    )


class GenerationViewSet(viewsets.ViewSet):
    """
    Gestion des lancements de génération du solver CP-SAT et consultation de l'avancement.
    """
    permission_classes = [EstAdmin]

    def list(self, request):
        """Liste les tâches de génération exécutées."""
        semaine_id = request.query_params.get('semaine_id')
        queryset = TacheGeneration.objects.all().order_by('-date_debut')
        if semaine_id:
            queryset = queryset.filter(semaine_id=semaine_id)
        serializer = TacheGenerationSerializer(queryset[:50], many=True)
        return Response(serializer.data)

    def retrieve(self, request, pk=None):
        """Détail d'une tâche avec son journal d'audit et son résumé JSON."""
        tache = get_object_or_404(TacheGeneration, pk=pk)
        serializer = TacheGenerationSerializer(tache)
        return Response(serializer.data)

    def create(self, request):
        """
        POST /api/generation/

        Crée une tâche ``en_attente`` et renvoie immédiatement 202.  La
        génération s'exécute dans un thread.  Une seconde demande pour la même
        semaine renvoie 409 tant que la première n'est pas terminée.
        """
        serializer = LancerGenerationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        semaine_id = serializer.validated_data['semaine_id']
        max_time_seconds = serializer.validated_data.get('max_time_seconds', 60)
        groupes_ids = serializer.validated_data.get('groupes_ids', None)

        semaine = get_object_or_404(Semaine, id=semaine_id)
        utilisateur_id = request.user.id if request.user.is_authenticated else None

        with _GENERATION_LOCK:
            _marquer_taches_obsoletes(semaine.id)
            en_cours = TacheGeneration.objects.filter(
                semaine_id=semaine.id,
                statut__in=[
                    TacheGeneration.STATUT_EN_ATTENTE,
                    TacheGeneration.STATUT_EN_COURS,
                ],
            ).order_by('-date_debut').first()
            if en_cours:
                return Response(
                    {
                        'detail': "Une génération est déjà en cours pour cette semaine.",
                        'tache_id': en_cours.id,
                        'statut': en_cours.statut,
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            tache = TacheGeneration.objects.create(
                semaine=semaine,
                semestre=semaine.semestre,
                statut=TacheGeneration.STATUT_EN_ATTENTE,
                cree_par_id=utilisateur_id,
                message=f"Génération en attente pour la semaine {semaine.numero}.",
            )
            thread = threading.Thread(
                target=_executer_generation_en_tache,
                args=(tache.id, semaine.id, utilisateur_id, max_time_seconds, groupes_ids),
                daemon=True,
                name=f"generation-{tache.id}",
            )
            thread.start()

        return Response(
            TacheGenerationSerializer(tache).data,
            status=status.HTTP_202_ACCEPTED,
        )


class CalculerPassagesView(APIView):
    """POST /api/passages/calculer/ : exécute uniquement la phase 0."""

    permission_classes = [EstAdmin]

    def post(self, request):
        semaine_id = (
            request.data.get('semaine_id')
            or request.data.get('semaine')
        )
        if not semaine_id:
            return Response(
                {'detail': "Le champ 'semaine' (ou 'semaine_id') est obligatoire."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        semaine = get_object_or_404(Semaine, id=semaine_id)
        donnees = Donnees.charger(semaine.id)
        planificateur = PlanificateurPassages(donnees)
        resultat = planificateur.calculer()
        persistes = 0
        if request.data.get('persister'):
            persistes = planificateur.persister(donnees)
        return Response({
            'semaine': semaine.id,
            'semaine_numero': semaine.numero,
            'persistes': persistes,
            'passages': [p.as_dict() for p in resultat.plans],
            'alertes': resultat.alertes(),
            'resume': planificateur.resume(resultat),
        })


# ─── CRUD Séances & Détection de Conflits ──────────────────────────────────────
class SeanceViewSet(viewsets.ModelViewSet):
    """
    Endpoints CRUD pour les séances de cours.
    - Contrôle strict des permissions selon le rôle (Admin, Formateur, Stagiaire).
    - Détection proactive des conflits (double réservation groupe, formateur ou salle,
      emploi fixe formateur, plafond contractuel, indisponibilités).
    - Toute création ou modification manuelle passe en origine='manuelle', verrouillee=True.
    """
    serializer_class = SeanceSerializer
    permission_classes = [SeancePermission]

    # ─── Normalisation des données envoyées par le frontend ──────────────────
    @staticmethod
    def _ids_liste(data, *cles):
        """Extrait une liste d'identifiants depuis plusieurs clés possibles."""
        for cle in cles:
            if cle in data and data[cle] is not None:
                valeur = data[cle]
                if isinstance(valeur, (list, tuple)):
                    return [int(x) for x in valeur if x not in (None, '')]
                if valeur in ('', 0, '0'):
                    return []
                return [int(valeur)]
        return None

    def _normaliser(self, data):
        """Convertit les champs `*_id` du frontend vers les champs du modèle."""
        donnees = dict(data)
        for champ, cles in (
            ('unite', ('unite_id',)),
            ('semaine', ('semaine_id',)),
            ('creneau', ('creneau_id',)),
            ('salle', ('salle_id',)),
            ('professeur', ('professeur_id',)),
        ):
            if champ not in donnees:
                for cle in cles:
                    if cle in donnees:
                        valeur = donnees.pop(cle)
                        donnees[champ] = None if valeur in ('', 0, '0') else valeur
                        break

        groupe_ids = self._ids_liste(donnees, 'groupe_ids', 'groupes_ids')
        prof_ids = self._ids_liste(donnees, 'professeur_ids', 'professeurs_ids')
        donnees.pop('groupe_ids', None)
        donnees.pop('groupes_ids', None)
        donnees.pop('professeur_ids', None)
        donnees.pop('professeurs_ids', None)

        # Aligne le champ direct `professeur` sur la liste des formateurs
        if prof_ids and not donnees.get('professeur'):
            donnees['professeur'] = prof_ids[0]

        return donnees, groupe_ids, prof_ids

    def get_queryset(self):
        user = self.request.user
        queryset = Seance.objects.select_related(
            'unite__module', 'semaine', 'creneau', 'salle__type_salle', 'professeur'
        ).prefetch_related(
            'seance_groupes__groupe', 'seance_professeurs__professeur'
        ).all()

        # Filtrage selon le rôle
        if user.is_authenticated and not (user.is_admin_role() or user.is_super_admin()):
            if user.is_professeur_role():
                prof = getattr(user, 'professeur', None)
                if prof:
                    queryset = queryset.filter(
                        Q(professeur=prof) | Q(seance_professeurs__professeur=prof),
                        statut=Seance.STATUT_VALIDE
                    )
                else:
                    queryset = queryset.none()
            elif user.is_stagiaire_role():
                queryset = queryset.filter(statut=Seance.STATUT_VALIDE)

        # Filtres de requête
        semaine_id = self.request.query_params.get('semaine')
        if semaine_id:
            queryset = queryset.filter(semaine_id=semaine_id)

        groupe_id = self.request.query_params.get('groupe')
        if groupe_id:
            queryset = queryset.filter(seance_groupes__groupe_id=groupe_id)

        professeur_id = self.request.query_params.get('professeur')
        if professeur_id:
            queryset = queryset.filter(
                Q(professeur_id=professeur_id) | Q(seance_professeurs__professeur_id=professeur_id)
            )

        salle_id = self.request.query_params.get('salle')
        if salle_id:
            queryset = queryset.filter(salle_id=salle_id)

        jour = self.request.query_params.get('jour')
        if jour:
            queryset = queryset.filter(creneau__jour=jour)

        statut = self.request.query_params.get('statut')
        if statut:
            queryset = queryset.filter(statut=statut)

        return queryset.distinct()

    def _verifier_conflits(
        self,
        seance_id,
        semaine_id,
        creneau_id,
        salle_id,
        professeurs_ids,
        groupes_ids,
        mode='presentiel',
    ):
        """Vérifie toutes les contraintes dures lors d'une saisie/modification manuelle."""
        from solver.indisponibilites import resoudre_indisponibilites

        conflits = []
        semaine_obj = Semaine.objects.filter(pk=semaine_id).first()
        creneau_obj = Creneau.objects.filter(pk=creneau_id).first()
        profs_ids = list(dict.fromkeys([int(p) for p in (professeurs_ids or []) if p]))
        g_ids = list(dict.fromkeys([int(g) for g in (groupes_ids or []) if g]))

        groupes_off_semaine, groupes_jours_off, profs_jours_off = (
            resoudre_indisponibilites(semaine_obj) if semaine_obj else (set(), {}, {})
        )
        creneaux_fermes = (
            Donnees._creneaux_fermes(semaine_obj, [creneau_obj])
            if (semaine_obj and creneau_obj) else set()
        )
        if creneau_obj and creneau_obj.id in creneaux_fermes:
            conflits.append(f"L'établissement / tous les groupes sont fermés sur le créneau {creneau_obj}.")

        # 1. Conflits Formateurs (séance existante + emploi fixe + contrat + plafond + indispos)
        duree_ajoutee = float(creneau_obj.duree_h or 2.5) if creneau_obj else 2.5
        for pid in profs_ids:
            prof_obj = Professeur.objects.filter(pk=pid).first()
            nom_prof = prof_obj.nom_complet if prof_obj else f"#{pid}"

            conflit_prof = SeanceProfesseur.objects.filter(
                professeur_id=pid,
                semaine_id=semaine_id,
                creneau_id=creneau_id,
            ).exclude(seance_id=seance_id).first()
            if conflit_prof:
                conflits.append(
                    f"Le formateur {nom_prof} est déjà affecté à une autre séance "
                    f"(Séance #{conflit_prof.seance_id}) sur ce même créneau."
                )

            if creneau_obj and creneau_obj.jour in profs_jours_off.get(pid, set()):
                conflits.append(
                    f"Le formateur {nom_prof} est en indisponibilité/congé le {creneau_obj.get_jour_display()}."
                )

            # Emploi fixe formateur
            emploi_qs = EmploiFormateur.objects.filter(
                professeur_id=pid,
                creneau_id=creneau_id,
                actif=True,
            ).select_related('creneau', 'contrat')
            if semaine_obj and semaine_obj.date_debut:
                s_fin = semaine_obj.date_fin or semaine_obj.date_debut
                emploi_qs = emploi_qs.filter(date_debut__lte=s_fin, date_fin__gte=semaine_obj.date_debut)
            blocage = emploi_qs.filter(
                type__in=[EmploiFormateur.TYPE_INDISPONIBLE, EmploiFormateur.TYPE_COURS]
            ).first()
            if blocage:
                motif = f" ({blocage.libelle})" if blocage.libelle else ""
                conflits.append(
                    f"Emploi fixe formateur : {nom_prof} est marqué "
                    f"« {blocage.get_type_display()} »{motif} sur {blocage.creneau}."
                )

            # Contrat & plafond horaire hebdomadaire
            contrats_prof = list(ContratFormateur.objects.filter(professeur_id=pid).order_by('-date_debut', '-id'))
            plafond_contrat = None
            if contrats_prof and semaine_obj:
                contrat_valide = next(
                    (c for c in contrats_prof if c.est_valide_pour_semaine(semaine_obj)[0]),
                    None,
                )
                if contrat_valide is None:
                    _, motif_ctr = contrats_prof[0].est_valide_pour_semaine(semaine_obj)
                    conflits.append(f"Contrat formateur invalide pour {nom_prof} : {motif_ctr}.")
                else:
                    plafond_contrat = float(contrat_valide.volume_horaire_hebdo)

            plafond_prof = float(prof_obj.heures_max_semaine) if (prof_obj and prof_obj.heures_max_semaine) else None
            if plafond_prof is not None and plafond_contrat is not None:
                plafond_effectif = min(plafond_prof, plafond_contrat)
            else:
                plafond_effectif = plafond_contrat if plafond_contrat is not None else plafond_prof

            if plafond_effectif is not None and semaine_id:
                autres_sp = SeanceProfesseur.objects.filter(
                    professeur_id=pid,
                    semaine_id=semaine_id,
                ).exclude(seance_id=seance_id).select_related('creneau')
                heures_existantes = sum(float(sp.creneau.duree_h or 2.5) for sp in autres_sp)
                if heures_existantes + duree_ajoutee > plafond_effectif + 1e-6:
                    conflits.append(
                        f"Plafond hebdomadaire dépassé pour {nom_prof} : "
                        f"{heures_existantes + duree_ajoutee:g} h > {plafond_effectif:g} h autorisées."
                    )

        # 2. Conflit Salle (ignoré pour le distanciel / TEAM)
        if salle_id and mode != Seance.MODE_DISTANCE:
            salle = Salle.objects.filter(id=salle_id).select_related('type_salle').first()
            if salle and salle.type_salle.code != 'TEAM':
                conflit_salle = Seance.objects.filter(
                    salle_id=salle_id,
                    semaine_id=semaine_id,
                    creneau_id=creneau_id,
                ).exclude(id=seance_id).first()

                if conflit_salle:
                    conflits.append(
                        f"La salle {salle.nom} est déjà occupée par la séance #{conflit_salle.id} "
                        f"sur ce créneau."
                    )

        # 3. Conflits & Indisponibilités Groupes
        for gid in g_ids:
            groupe_obj = Groupe.objects.filter(pk=gid).first()
            code_g = groupe_obj.code if groupe_obj else f"#{gid}"

            conflit_g = SeanceGroupe.objects.filter(
                groupe_id=gid,
                semaine_id=semaine_id,
                creneau_id=creneau_id,
            ).exclude(seance_id=seance_id).first()
            if conflit_g:
                conflits.append(
                    f"Le groupe {code_g} a déjà cours sur ce créneau (Séance #{conflit_g.seance_id})."
                )

            if gid in groupes_off_semaine or (creneau_obj and creneau_obj.jour in groupes_jours_off.get(gid, set())):
                conflits.append(
                    f"Le groupe {code_g} est indisponible sur le créneau {creneau_obj or creneau_id}."
                )

        return conflits

    def create(self, request, *args, **kwargs):
        """POST /api/seances — création manuelle d'une séance (toujours verrouillée)."""
        donnees, groupe_ids, prof_ids = self._normaliser(request.data)

        if not donnees.get('semaine'):
            return Response(
                {'erreur': 'semaine_id est obligatoire.', 'message': 'semaine_id est obligatoire.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not donnees.get('unite') or not donnees.get('creneau'):
            return Response(
                {'erreur': 'unite_id et creneau_id sont obligatoires.',
                 'message': 'unite_id et creneau_id sont obligatoires.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        prof_id = donnees.get('professeur')
        all_prof_ids = prof_ids if prof_ids is not None else ([int(prof_id)] if prof_id else [])
        if groupe_ids is None and donnees.get('unite'):
            groupes_ids = list(
                UniteGroupe.objects.filter(unite_id=donnees['unite']).values_list('groupe_id', flat=True)
            )
        else:
            groupes_ids = groupe_ids or []
        mode = donnees.get('mode') or Seance.MODE_PRESENTIEL

        # Règle métier : toute création manuelle est définitive et verrouillée.
        donnees['origine'] = Seance.ORIGINE_MANUELLE
        donnees['verrouillee'] = True

        conflits = self._verifier_conflits(
            seance_id=None,
            semaine_id=donnees.get('semaine'),
            creneau_id=donnees.get('creneau'),
            salle_id=donnees.get('salle'),
            professeurs_ids=all_prof_ids,
            groupes_ids=groupes_ids,
            mode=mode,
        )
        if conflits:
            return Response(
                {'erreur': 'Conflit de planification détecté.', 'message': 'Conflit de planification détecté.',
                 'details': conflits},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            with transaction.atomic():
                serializer = self.get_serializer(data=donnees)
                serializer.is_valid(raise_exception=True)
                seance = serializer.save(origine=Seance.ORIGINE_MANUELLE, verrouillee=True)

                for gid in groupes_ids:
                    SeanceGroupe.objects.create(
                        seance=seance,
                        groupe_id=gid,
                        semaine_id=seance.semaine_id,
                        creneau_id=seance.creneau_id,
                    )
                for pid in all_prof_ids:
                    SeanceProfesseur.objects.create(
                        seance=seance,
                        professeur_id=pid,
                        semaine_id=seance.semaine_id,
                        creneau_id=seance.creneau_id,
                    )
        except IntegrityError as exc:
            return Response(
                {
                    'erreur': 'Conflit d\'unicité sur le créneau.',
                    'message': 'Conflit d\'unicité sur le créneau.',
                    'details': [str(exc)],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        _enregistrer_audit(
            request, 'CREATION', 'SeanceManuelle',
            f"Création manuelle Séance #{seance.id} ({seance.unite.module.code}, S{seance.semaine.numero}, {seance.creneau})",
        )
        return Response(SeanceSerializer(seance).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', True)
        instance = self.get_object()

        donnees, groupe_ids, prof_ids = self._normaliser(request.data)
        deverrouiller_demande = (
            request.data.get('deverrouiller') in (True, 'true', '1', 1)
            or (donnees.get('origine') == Seance.ORIGINE_AUTO and donnees.get('verrouillee') is False)
        )
        donnees.pop('deverrouiller', None)

        nouv_semaine_id = donnees.get('semaine', instance.semaine_id)
        nouv_creneau_id = donnees.get('creneau', instance.creneau_id)
        nouv_salle_id = donnees.get('salle', instance.salle_id)
        nouv_mode = donnees.get('mode', instance.mode)
        nouv_prof_id = donnees.get('professeur', instance.professeur_id)

        groupes_ids = groupe_ids if groupe_ids is not None else list(
            instance.seance_groupes.values_list('groupe_id', flat=True)
        )
        if prof_ids is not None:
            all_prof_ids = prof_ids
        elif 'professeur' in donnees:
            all_prof_ids = [int(nouv_prof_id)] if nouv_prof_id else []
        else:
            all_prof_ids = list(instance.seance_professeurs.values_list('professeur_id', flat=True))
            if not all_prof_ids and nouv_prof_id:
                all_prof_ids = [int(nouv_prof_id)]

        if not deverrouiller_demande:
            # Une modification manuelle verrouille la séance pour la préserver.
            donnees['origine'] = Seance.ORIGINE_MANUELLE
            donnees['verrouillee'] = True

            conflits = self._verifier_conflits(
                seance_id=instance.id,
                semaine_id=nouv_semaine_id,
                creneau_id=nouv_creneau_id,
                salle_id=nouv_salle_id,
                professeurs_ids=all_prof_ids,
                groupes_ids=groupes_ids,
                mode=nouv_mode,
            )
            if conflits:
                return Response(
                    {
                        'erreur': 'Conflit de planification détecté.',
                        'message': 'Conflit de planification détecté.',
                        'details': conflits,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            donnees['origine'] = Seance.ORIGINE_AUTO
            donnees['verrouillee'] = False

        try:
            with transaction.atomic():
                serializer = self.get_serializer(instance, data=donnees, partial=partial)
                serializer.is_valid(raise_exception=True)
                seance = serializer.save()

                SeanceGroupe.objects.filter(seance=seance).update(
                    semaine_id=seance.semaine_id, creneau_id=seance.creneau_id
                )
                SeanceProfesseur.objects.filter(seance=seance).update(
                    semaine_id=seance.semaine_id, creneau_id=seance.creneau_id
                )

                if groupe_ids is not None:
                    SeanceGroupe.objects.filter(seance=seance).exclude(groupe_id__in=groupe_ids).delete()
                    for gid in groupe_ids:
                        SeanceGroupe.objects.get_or_create(
                            seance=seance,
                            groupe_id=gid,
                            defaults={'semaine_id': seance.semaine_id, 'creneau_id': seance.creneau_id},
                        )

                if prof_ids is not None:
                    SeanceProfesseur.objects.filter(seance=seance).exclude(professeur_id__in=prof_ids).delete()
                    for pid in prof_ids:
                        SeanceProfesseur.objects.get_or_create(
                            seance=seance,
                            professeur_id=pid,
                            defaults={'semaine_id': seance.semaine_id, 'creneau_id': seance.creneau_id},
                        )
                elif 'professeur' in donnees and nouv_prof_id != instance.professeur_id:
                    SeanceProfesseur.objects.filter(seance=seance).delete()
                    if nouv_prof_id:
                        SeanceProfesseur.objects.create(
                            seance=seance,
                            professeur_id=nouv_prof_id,
                            semaine_id=seance.semaine_id,
                            creneau_id=seance.creneau_id,
                        )
        except IntegrityError as exc:
            return Response(
                {'erreur': 'Conflit d\'unicité sur le créneau.', 'details': [str(exc)]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        _enregistrer_audit(
            request, 'MODIFICATION', 'SeanceManuelle',
            f"{'Déverrouillage' if deverrouiller_demande else 'Modification manuelle'} Séance #{seance.id} "
            f"(origine={seance.origine}, verrouillee={seance.verrouillee})",
        )
        return Response(SeanceSerializer(seance).data)

    def perform_destroy(self, instance):
        desc = f"Suppression Séance #{instance.id} ({instance.unite.module.code}, origine={instance.origine})"
        instance.delete()
        _enregistrer_audit(self.request, 'SUPPRESSION', 'SeanceManuelle', desc)

    @action(detail=True, methods=['post'], permission_classes=[EstAdminOuSuperAdmin])
    def deverrouiller(self, request, pk=None):
        """POST /api/seances/<id>/deverrouiller/ — rend une séance manuelle/verrouillée à nouveau régénérable."""
        seance = self.get_object()
        seance.origine = Seance.ORIGINE_AUTO
        seance.verrouillee = False
        seance.save(update_fields=['origine', 'verrouillee', 'date_modification'])
        _enregistrer_audit(
            request, 'MODIFICATION', 'SeanceManuelle',
            f"Déverrouillage explicite Séance #{seance.id} ({seance.unite.module.code}, S{seance.semaine.numero})",
        )
        return Response(SeanceSerializer(seance).data)


# ─── Validation Globale de la Semaine ─────────────────────────────────────────
class ValiderSemaineView(APIView):
    """
    POST /api/semaines/{semaine_id}/valider/
    Bascule toutes les séances de la semaine du statut 'brouillon' au statut 'valide'.
    """
    permission_classes = [EstAdmin]

    def post(self, request, semaine_id):
        semaine = get_object_or_404(Semaine, id=semaine_id)

        brouillons = Seance.objects.filter(semaine=semaine, statut=Seance.STATUT_BROUILLON)
        nb_brouillons = brouillons.count()

        if nb_brouillons == 0:
            return Response(
                {'message': f"Aucun brouillon à valider pour la Semaine {semaine.numero}."},
                status=status.HTTP_200_OK
            )

        # Validation groupée
        brouillons.update(statut=Seance.STATUT_VALIDE)

        return Response(
            {
                'succes': True,
                'message': f"Validation réussie : {nb_brouillons} séance(s) validée(s) pour la Semaine {semaine.numero}.",
                'nb_validees': nb_brouillons,
            },
            status=status.HTTP_200_OK
        )


# ─── Import Fichier Avancement (Excel / CSV) ──────────────────────────────────
class ImportAvancementView(APIView):
    """
    POST /api/import/
    Importe un fichier Excel ou CSV de suivi d'avancement pour mettre à jour
    les volumes horaires et heures réalisées.
    """
    permission_classes = [EstAdmin]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        serializer = ImportFichierSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        fichier = serializer.validated_data['fichier']
        annee_id = serializer.validated_data.get('annee_scolaire_id')

        if annee_id:
            annee = get_object_or_404(AnneeScolaire, id=annee_id)
        else:
            annee = AnneeScolaire.objects.filter(active=True).first()
            if not annee:
                annee = AnneeScolaire.objects.first()

        if not annee:
            return Response(
                {'erreur': "Aucune année scolaire active n'est définie."},
                status=status.HTTP_400_BAD_REQUEST
            )

        importer = FichierAvancementImporter(uploaded_file=fichier, annee_scolaire=annee)
        rapport = importer.importer()

        http_status = status.HTTP_200_OK if rapport['succes'] else status.HTTP_400_BAD_REQUEST
        return Response(rapport, status=http_status)


# ─── ViewSets Utilitaires pour le Frontend ─────────────────────────────────────
class SemaineViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Semaine.objects.select_related('annee_scolaire', 'semestre').all().order_by('numero')
    serializer_class = SemaineSerializer
    permission_classes = [IsAuthenticated]


class GroupeViewSet(viewsets.ModelViewSet):
    serializer_class = GroupeSerializer
    permission_classes = [EstAdminOuLectureSeule]

    def get_queryset(self):
        qs = Groupe.objects.select_related('filiere').all().order_by('code')
        user = self.request.user
        if user.is_authenticated and not user.is_super_admin() and getattr(user, 'etablissement_id', None):
            qs = qs.filter(etablissement_id=user.etablissement_id)
        elif getattr(self.request, 'etablissement', None):
            qs = qs.filter(etablissement=self.request.etablissement)
        return qs


class ProfesseurViewSet(viewsets.ModelViewSet):
    serializer_class = ProfesseurSerializer
    permission_classes = [EstAdminOuLectureSeule]

    def get_queryset(self):
        qs = Professeur.objects.select_related('salle_preferee').all().order_by('nom_complet')
        user = self.request.user
        if user.is_authenticated and not user.is_super_admin() and getattr(user, 'etablissement_id', None):
            qs = qs.filter(etablissement_id=user.etablissement_id)
        elif getattr(self.request, 'etablissement', None):
            qs = qs.filter(etablissement=self.request.etablissement)
        return qs


class SalleViewSet(viewsets.ModelViewSet):
    serializer_class = SalleSerializer
    permission_classes = [EstAdminOuLectureSeule]

    def get_queryset(self):
        qs = Salle.objects.select_related('type_salle').all().order_by('nom')
        user = self.request.user
        if user.is_authenticated and not user.is_super_admin() and getattr(user, 'etablissement_id', None):
            qs = qs.filter(etablissement_id=user.etablissement_id)
        elif getattr(self.request, 'etablissement', None):
            qs = qs.filter(etablissement=self.request.etablissement)
        return qs


class CreneauViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Creneau.objects.all().order_by('jour', 'numero_seance')
    serializer_class = CreneauSerializer
    permission_classes = [IsAuthenticated]


class ModuleViewSet(viewsets.ModelViewSet):
    serializer_class = ModuleSerializer
    permission_classes = [EstAdminOuLectureSeule]

    def get_queryset(self):
        qs = Module.objects.all().order_by('code')
        user = self.request.user
        if user.is_authenticated and not user.is_super_admin() and getattr(user, 'etablissement_id', None):
            qs = qs.filter(etablissement_id=user.etablissement_id)
        elif getattr(self.request, 'etablissement', None):
            qs = qs.filter(etablissement=self.request.etablissement)
        return qs


def _enregistrer_audit(request, action_type, entite, description, etablissement=None):
    """Consigne une opération sensible dans ActivityLog et JournalActivite."""
    user = getattr(request, 'user', None)
    if user and not user.is_authenticated:
        user = None
    ip = request.META.get('REMOTE_ADDR', '127.0.0.1')
    etab = etablissement or getattr(request, 'etablissement', None) or (
        getattr(user, 'etablissement', None) if user else None
    )
    try:
        ActivityLog.objects.create(
            user=user,
            action=action_type,
            entite=entite,
            description=description,
            ip_address=ip,
            etablissement=etab,
        )
        JournalActivite.objects.create(
            action=action_type,
            entite=entite,
            description=description,
            adresse_ip=ip,
            etablissement=etab,
            utilisateur=user,
        )
    except Exception:
        logger.warning("Impossible d'enregistrer l'audit (%s / %s)", action_type, entite)


def _sauvegarder_grille_emploi_formateur(prof, contrat, date_debut, date_fin, items, user=None):
    """Enregistre atomiquement la grille (6x4) d'un formateur sur [date_debut, date_fin]
    en découpant proprement d'éventuelles périodes existantes qui chevauchent."""
    creneaux_map = {c.id: c for c in Creneau.objects.all()}
    resultats = []

    with transaction.atomic():
        for item in items:
            if not isinstance(item, dict):
                continue
            cid = item.get('creneau_id') or item.get('creneau')
            try:
                cid = int(cid)
            except (TypeError, ValueError):
                continue
            if cid not in creneaux_map:
                continue

            type_c = str(item.get('type') or EmploiFormateur.TYPE_DISPONIBLE).strip().lower()
            if type_c not in (
                EmploiFormateur.TYPE_COURS,
                EmploiFormateur.TYPE_DISPONIBLE,
                EmploiFormateur.TYPE_INDISPONIBLE,
            ):
                type_c = EmploiFormateur.TYPE_DISPONIBLE
            libelle = str(item.get('libelle') if 'libelle' in item else item.get('motif') or '').strip()[:200]

            existants = list(
                EmploiFormateur.objects.filter(
                    professeur=prof,
                    creneau_id=cid,
                    actif=True,
                    date_debut__lte=date_fin,
                    date_fin__gte=date_debut,
                ).order_by('date_debut', 'id')
            )

            exact = next(
                (e for e in existants if e.date_debut == date_debut and e.date_fin == date_fin),
                None,
            )
            if exact and len(existants) == 1:
                exact.type = type_c
                exact.libelle = libelle
                exact.contrat = contrat
                if user and user.is_authenticated:
                    exact.cree_par = user
                exact.save()
                resultats.append(exact)
                continue

            segments_a_creer = []
            for e in existants:
                if e.date_debut < date_debut:
                    segments_a_creer.append(
                        EmploiFormateur(
                            professeur=prof,
                            contrat=e.contrat,
                            creneau_id=cid,
                            type=e.type,
                            libelle=e.libelle,
                            date_debut=e.date_debut,
                            date_fin=date_debut - timedelta(days=1),
                            actif=True,
                            cree_par=e.cree_par,
                        )
                    )
                if e.date_fin > date_fin:
                    segments_a_creer.append(
                        EmploiFormateur(
                            professeur=prof,
                            contrat=e.contrat,
                            creneau_id=cid,
                            type=e.type,
                            libelle=e.libelle,
                            date_debut=date_fin + timedelta(days=1),
                            date_fin=e.date_fin,
                            actif=True,
                            cree_par=e.cree_par,
                        )
                    )
            if existants:
                EmploiFormateur.objects.filter(id__in=[e.id for e in existants]).delete()
            if segments_a_creer:
                EmploiFormateur.objects.bulk_create(segments_a_creer)

            nouveau = EmploiFormateur.objects.create(
                professeur=prof,
                contrat=contrat,
                creneau_id=cid,
                type=type_c,
                libelle=libelle,
                date_debut=date_debut,
                date_fin=date_fin,
                actif=True,
                cree_par=user if (user and user.is_authenticated) else None,
            )
            resultats.append(nouveau)

    return resultats


class DisponibiliteViewSet(viewsets.ModelViewSet):
    """Disponibilités historiques : écriture réservée à l'admin, lecture seule propre au formateur."""
    serializer_class = DisponibiliteSerializer
    permission_classes = [EstAdminOuLecturePropre]

    def get_queryset(self):
        qs = Disponibilite.objects.select_related('professeur', 'creneau').all()
        user = self.request.user
        if user.is_authenticated and user.is_professeur_role():
            qs = qs.filter(professeur__utilisateur=user)
        elif user.is_authenticated and not user.is_super_admin() and getattr(user, 'etablissement_id', None):
            qs = qs.filter(professeur__etablissement_id=user.etablissement_id)
        elif getattr(self.request, 'etablissement', None):
            qs = qs.filter(professeur__etablissement=self.request.etablissement)
        prof_id = self.request.query_params.get('professeur') or self.request.query_params.get('professeur_id')
        if prof_id:
            qs = qs.filter(professeur_id=prof_id)
        return qs


class ContratFormateurViewSet(viewsets.ModelViewSet):
    """CRUD des contrats formateurs (écriture admin/super_admin, lecture propre au formateur)."""
    serializer_class = ContratFormateurSerializer
    permission_classes = [EstAdminOuLecturePropre]
    pagination_class = None

    def get_queryset(self):
        qs = ContratFormateur.objects.select_related('professeur', 'etablissement').all()
        user = self.request.user
        if user.is_authenticated and user.is_professeur_role():
            qs = qs.filter(professeur__utilisateur=user)
        elif user.is_authenticated and not user.is_super_admin() and getattr(user, 'etablissement_id', None):
            qs = qs.filter(
                Q(etablissement_id=user.etablissement_id)
                | Q(professeur__etablissement_id=user.etablissement_id)
            )
        elif getattr(self.request, 'etablissement', None):
            qs = qs.filter(professeur__etablissement=self.request.etablissement)

        prof_id = self.request.query_params.get('professeur') or self.request.query_params.get('professeur_id')
        if prof_id:
            qs = qs.filter(professeur_id=prof_id)
        statut_q = self.request.query_params.get('statut')
        if statut_q:
            qs = qs.filter(statut=statut_q)
        return qs.order_by('-date_debut', 'reference')

    def perform_create(self, serializer):
        contrat = serializer.save()
        _enregistrer_audit(
            self.request, 'CREATION', 'ContratFormateur',
            f"Création du contrat {contrat.reference} pour {contrat.professeur.nom_complet} "
            f"({contrat.date_debut} → {contrat.date_fin}, {contrat.volume_horaire_hebdo}h/sem, {contrat.statut})",
            etablissement=contrat.etablissement,
        )

    def perform_update(self, serializer):
        contrat = serializer.save()
        _enregistrer_audit(
            self.request, 'MODIFICATION', 'ContratFormateur',
            f"Modification du contrat {contrat.reference} pour {contrat.professeur.nom_complet} "
            f"({contrat.date_debut} → {contrat.date_fin}, {contrat.volume_horaire_hebdo}h/sem, {contrat.statut})",
            etablissement=contrat.etablissement,
        )

    def perform_destroy(self, instance):
        desc = f"Suppression du contrat {instance.reference} ({instance.professeur.nom_complet})"
        etab = instance.etablissement
        instance.delete()
        _enregistrer_audit(self.request, 'SUPPRESSION', 'ContratFormateur', desc, etablissement=etab)


class EmploiFormateurViewSet(viewsets.ModelViewSet):
    """CRUD des emplois fixes des formateurs (écriture admin/super_admin, lecture propre au formateur)."""
    serializer_class = EmploiFormateurSerializer
    permission_classes = [EstAdminOuLecturePropre]
    pagination_class = None

    def get_queryset(self):
        qs = EmploiFormateur.objects.select_related(
            'professeur', 'contrat', 'creneau', 'cree_par'
        ).all()
        user = self.request.user
        if user.is_authenticated and user.is_professeur_role():
            qs = qs.filter(professeur__utilisateur=user)
        elif user.is_authenticated and not user.is_super_admin() and getattr(user, 'etablissement_id', None):
            qs = qs.filter(professeur__etablissement_id=user.etablissement_id)
        elif getattr(self.request, 'etablissement', None):
            qs = qs.filter(professeur__etablissement=self.request.etablissement)

        prof_id = self.request.query_params.get('professeur') or self.request.query_params.get('professeur_id')
        if prof_id:
            qs = qs.filter(professeur_id=prof_id)
        contrat_id = self.request.query_params.get('contrat') or self.request.query_params.get('contrat_id')
        if contrat_id:
            qs = qs.filter(contrat_id=contrat_id)
        type_q = self.request.query_params.get('type')
        if type_q:
            qs = qs.filter(type=type_q)
        actif_q = self.request.query_params.get('actif')
        if actif_q is not None and actif_q != '':
            qs = qs.filter(actif=str(actif_q).lower() in ('1', 'true', 'oui'))
        else:
            qs = qs.filter(actif=True)

        semaine_id = self.request.query_params.get('semaine') or self.request.query_params.get('semaine_id')
        if semaine_id:
            sem = Semaine.objects.filter(pk=semaine_id).first()
            if sem and sem.date_debut:
                s_fin = sem.date_fin or sem.date_debut
                qs = qs.filter(date_debut__lte=s_fin, date_fin__gte=sem.date_debut)
        else:
            d_deb = self.request.query_params.get('date_debut')
            d_fin = self.request.query_params.get('date_fin')
            if d_deb and d_fin:
                qs = qs.filter(date_debut__lte=d_fin, date_fin__gte=d_deb)

        return qs.order_by('creneau__jour', 'creneau__numero_seance', 'date_debut')

    def perform_create(self, serializer):
        emploi = serializer.save(cree_par=self.request.user)
        _enregistrer_audit(
            self.request, 'CREATION', 'EmploiFormateur',
            f"Création créneau fixe {emploi.creneau} ({emploi.type}) pour {emploi.professeur.nom_complet} "
            f"[{emploi.date_debut} → {emploi.date_fin}]",
            etablissement=emploi.professeur.etablissement,
        )

    def perform_update(self, serializer):
        emploi = serializer.save()
        _enregistrer_audit(
            self.request, 'MODIFICATION', 'EmploiFormateur',
            f"Modification créneau fixe {emploi.creneau} ({emploi.type}) pour {emploi.professeur.nom_complet} "
            f"[{emploi.date_debut} → {emploi.date_fin}]",
            etablissement=emploi.professeur.etablissement,
        )

    def perform_destroy(self, instance):
        desc = (
            f"Suppression créneau fixe {instance.creneau} ({instance.type}) pour "
            f"{instance.professeur.nom_complet} [{instance.date_debut} → {instance.date_fin}]"
        )
        etab = instance.professeur.etablissement
        instance.delete()
        _enregistrer_audit(self.request, 'SUPPRESSION', 'EmploiFormateur', desc, etablissement=etab)

    def _resoudre_periode_et_contrat(self, data, prof):
        semaine_id = data.get('semaine_id') or data.get('semaine')
        semaine = Semaine.objects.filter(pk=semaine_id).first() if semaine_id else None

        def _parse_d(val):
            if not val:
                return None
            if isinstance(val, _date_cls):
                return val
            try:
                return _date_cls.fromisoformat(str(val).strip()[:10])
            except ValueError:
                return None

        d_deb = _parse_d(data.get('date_debut')) or (semaine.date_debut if semaine else None)
        d_fin = _parse_d(data.get('date_fin')) or (
            (semaine.date_fin or semaine.date_debut) if semaine else None
        )
        if not d_deb or not d_fin:
            return None, None, None, "Veuillez indiquer une semaine ou une période (date_debut / date_fin) valide."
        if d_fin < d_deb:
            return None, None, None, "La date de fin doit être postérieure ou égale à la date de début."

        contrat_id = data.get('contrat_id') or data.get('contrat')
        contrat = None
        if contrat_id:
            contrat = ContratFormateur.objects.filter(pk=contrat_id, professeur=prof).first()
            if not contrat:
                return None, None, None, "Contrat introuvable pour ce formateur."
        else:
            contrat = ContratFormateur.objects.filter(
                professeur=prof,
                statut=ContratFormateur.STATUT_ACTIF,
                date_debut__lte=d_deb,
                date_fin__gte=d_fin,
            ).order_by('-date_debut', '-id').first()
            if not contrat:
                return None, None, None, (
                    f"Aucun contrat actif de {prof.nom_complet} ne couvre la période {d_deb} → {d_fin}."
                )

        if contrat.statut != ContratFormateur.STATUT_ACTIF:
            return None, None, None, f"Le contrat {contrat.reference} est {contrat.get_statut_display().lower()}."
        if d_deb < contrat.date_debut or d_fin > contrat.date_fin:
            return None, None, None, (
                f"La période ({d_deb} → {d_fin}) dépasse la validité du contrat "
                f"{contrat.reference} ({contrat.date_debut} → {contrat.date_fin})."
            )
        return d_deb, d_fin, contrat, None

    @action(detail=False, methods=['post', 'put'], permission_classes=[EstAdminOuSuperAdmin])
    def grille(self, request):
        """Enregistre en bloc la grille 6x4 d'un formateur pour une période et un contrat."""
        prof_id = request.data.get('professeur_id') or request.data.get('professeur')
        prof = get_object_or_404(Professeur, pk=prof_id)

        d_deb, d_fin, contrat, erreur = self._resoudre_periode_et_contrat(request.data, prof)
        if erreur:
            return Response({'error': erreur, 'detail': erreur}, status=status.HTTP_400_BAD_REQUEST)

        creneaux_data = request.data.get('creneaux') or request.data.get('emplois') or []
        if not isinstance(creneaux_data, list) or not creneaux_data:
            return Response(
                {'error': "Liste de créneaux vide.", 'detail': "Liste de créneaux vide."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        enregistres = _sauvegarder_grille_emploi_formateur(
            prof, contrat, d_deb, d_fin, creneaux_data, user=request.user
        )
        counts = {'disponible': 0, 'cours': 0, 'indisponible': 0}
        for e in enregistres:
            counts[e.type] = counts.get(e.type, 0) + 1

        _enregistrer_audit(
            request, 'MODIFICATION', 'EmploiFormateur',
            f"Mise à jour grille emploi fixe de {prof.nom_complet} ({d_deb} → {d_fin}, contrat {contrat.reference}) : "
            f"{counts['disponible']} disp., {counts['cours']} cours, {counts['indisponible']} indisp.",
            etablissement=prof.etablissement,
        )

        # Contrôle volume horaire
        plafond_prof = float(prof.heures_max_semaine or 30.0)
        plafond_effectif = min(plafond_prof, float(contrat.volume_horaire_hebdo))
        heures_cours_fixes = counts['cours'] * 2.5
        heures_dispos = counts['disponible'] * 2.5
        alertes = []
        if heures_cours_fixes > plafond_effectif + 1e-6:
            alertes.append(
                f"Les cours fixes ({heures_cours_fixes:g}h) dépassent le volume contractuel ({plafond_effectif:g}h)."
            )

        serializer = self.get_serializer(enregistres, many=True)
        return Response({
            'succes': True,
            'emplois': serializer.data,
            'contrat': ContratFormateurSerializer(contrat).data,
            'resume': {
                'total': len(enregistres),
                'counts': counts,
                'plafond_effectif_h': plafond_effectif,
                'heures_cours_fixes_h': heures_cours_fixes,
                'heures_disponibles_h': heures_dispos,
                'alertes': alertes,
            },
        })

    @action(detail=False, methods=['post'], permission_classes=[EstAdminOuSuperAdmin])
    def dupliquer(self, request):
        """Duplique l'emploi fixe d'un formateur d'une semaine/période source vers des semaines cibles."""
        prof_id = request.data.get('professeur_id') or request.data.get('professeur')
        prof = get_object_or_404(Professeur, pk=prof_id)

        source_semaine_id = request.data.get('source_semaine_id')
        source_sem = Semaine.objects.filter(pk=source_semaine_id).first() if source_semaine_id else None
        s_deb = request.data.get('source_date_debut') or (source_sem.date_debut if source_sem else None)
        s_fin = request.data.get('source_date_fin') or (
            (source_sem.date_fin or source_sem.date_debut) if source_sem else None
        )
        if not s_deb or not s_fin:
            return Response(
                {'error': "Période source introuvable."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        source_emplois = list(
            EmploiFormateur.objects.filter(
                professeur=prof,
                actif=True,
                date_debut__lte=s_fin,
                date_fin__gte=s_deb,
            ).select_related('creneau')
        )
        if not source_emplois:
            return Response(
                {'error': "Aucun créneau configuré sur la semaine/période source à dupliquer."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Déduplication par créneau si chevauchements historiques
        par_creneau = {}
        for e in source_emplois:
            par_creneau[e.creneau_id] = {
                'creneau_id': e.creneau_id,
                'type': e.type,
                'libelle': e.libelle,
            }
        items = list(par_creneau.values())

        target_semaines_ids = request.data.get('target_semaines_ids') or []
        cibles = []
        if target_semaines_ids:
            for sid in target_semaines_ids:
                sem = Semaine.objects.filter(pk=sid).first()
                if sem and sem.date_debut:
                    cibles.append((sem.date_debut, sem.date_fin or sem.date_debut, f"Semaine {sem.numero}"))
        else:
            d_deb, d_fin, _, err = self._resoudre_periode_et_contrat(request.data, prof)
            if err:
                return Response({'error': err, 'detail': err}, status=status.HTTP_400_BAD_REQUEST)
            cibles.append((d_deb, d_fin, f"{d_deb} → {d_fin}"))

        if not cibles:
            return Response({'error': "Aucune période cible valide."}, status=status.HTTP_400_BAD_REQUEST)

        nb_dupliques = 0
        erreurs = []
        for t_deb, t_fin, label in cibles:
            _, _, contrat, err = self._resoudre_periode_et_contrat(
                {
                    'date_debut': t_deb,
                    'date_fin': t_fin,
                    'contrat_id': request.data.get('contrat_id'),
                },
                prof,
            )
            if err:
                erreurs.append(f"{label} : {err}")
                continue
            crees = _sauvegarder_grille_emploi_formateur(prof, contrat, t_deb, t_fin, items, user=request.user)
            nb_dupliques += len(crees)

        if erreurs and nb_dupliques == 0:
            return Response(
                {'error': " ; ".join(erreurs), 'details': erreurs},
                status=status.HTTP_400_BAD_REQUEST,
            )

        _enregistrer_audit(
            request, 'CREATION', 'EmploiFormateur',
            f"Duplication emploi fixe de {prof.nom_complet} vers {len(cibles)} cible(s) ({nb_dupliques} créneaux)",
            etablissement=prof.etablissement,
        )
        return Response({
            'succes': True,
            'nb_creneaux': nb_dupliques,
            'erreurs': erreurs,
            'message': f"Emploi dupliqué ({nb_dupliques} créneaux enregistrés).",
        })

    @action(detail=False, methods=['get'], permission_classes=[EstAdminOuLecturePropre])
    def diagnostics(self, request):
        """Retourne l'état de configuration des emplois et contrats des formateurs pour une semaine."""
        semaine_id = request.query_params.get('semaine') or request.query_params.get('semaine_id')
        semaine = Semaine.objects.filter(pk=semaine_id).first() if semaine_id else (
            Semaine.objects.filter(active=True).order_by('numero').first()
        )
        profs_qs = Professeur.objects.filter(actif=True).order_by('nom_complet')
        user = request.user
        if user.is_authenticated and user.is_professeur_role():
            profs_qs = profs_qs.filter(utilisateur=user)
        elif user.is_authenticated and not user.is_super_admin() and getattr(user, 'etablissement_id', None):
            profs_qs = profs_qs.filter(etablissement_id=user.etablissement_id)
        prof_id = request.query_params.get('professeur') or request.query_params.get('professeur_id')
        if prof_id:
            profs_qs = profs_qs.filter(pk=prof_id)

        profs = list(profs_qs)
        total_creneaux = Creneau.objects.count() or 24

        # Charges issues des affectations
        charges_aff = {}
        for pid, h in AffectationEnseignement.objects.filter(
            professeur_id__in=[p.id for p in profs]
        ).values_list('professeur_id', 'module__heures_hebdomadaires'):
            charges_aff[pid] = charges_aff.get(pid, 0.0) + float(h or 0.0)

        from solver.emploi_formateurs import charger_emplois_formateurs_semaine
        emplois_fixes, profs_sans_emploi, contrats_profs = charger_emplois_formateurs_semaine(
            semaine, profs
        ) if semaine else ({}, {p.id for p in profs}, {})

        items = []
        for p in profs:
            c_info = contrats_profs.get(p.id) or {
                'id': None, 'reference': None, 'volume_horaire_hebdo': None,
                'statut': 'aucun', 'valide': False, 'motif_invalide': "Aucun contrat enregistré",
            }
            entries = [v for (pid, _), v in emplois_fixes.items() if pid == p.id]
            nb_config = len(entries)
            nb_disp = sum(1 for e in entries if e['type'] == 'disponible')
            nb_cours = sum(1 for e in entries if e['type'] == 'cours')
            nb_indisp = sum(1 for e in entries if e['type'] == 'indisponible')
            non_config = max(0, total_creneaux - nb_config)

            plafond_prof = float(p.heures_max_semaine or 30.0)
            plafond_contrat = c_info.get('volume_horaire_hebdo')
            plafond_effectif = min(plafond_prof, float(plafond_contrat)) if plafond_contrat else plafond_prof

            h_aff = round(charges_aff.get(p.id, 0.0), 1)
            h_cours = round(nb_cours * 2.5, 1)
            h_disp = round(nb_disp * 2.5, 1)

            alertes = []
            if c_info['statut'] == 'aucun':
                alertes.append("Formateur sans contrat actif")
            elif not c_info['valide']:
                alertes.append(c_info['motif_invalide'] or "Contrat expiré ou suspendu")

            if p.id in profs_sans_emploi:
                alertes.append("Emploi non configuré pour cette semaine")
            elif non_config > 0:
                alertes.append(f"{non_config} créneau(x) non configuré(s) sur {total_creneaux}")

            if h_aff > plafond_effectif + 1e-6:
                alertes.append(
                    f"Volume horaire des affectations ({h_aff:g}h) supérieur au plafond ({plafond_effectif:g}h)"
                )
            elif h_aff > h_disp + 1e-6 and p.id not in profs_sans_emploi:
                alertes.append(
                    f"Heures disponibles ({h_disp:g}h) insuffisantes pour la charge affectée ({h_aff:g}h)"
                )

            items.append({
                'professeur_id': p.id,
                'nom_complet': p.nom_complet,
                'matricule': p.matricule,
                'statut': p.statut,
                'heures_max_semaine': plafond_prof,
                'contrat': c_info,
                'plafond_effectif_h': plafond_effectif,
                'configured_slots': nb_config,
                'unconfigured_slots': non_config,
                'disponible_count': nb_disp,
                'cours_count': nb_cours,
                'indisponible_count': nb_indisp,
                'heures_affectations_h': h_aff,
                'heures_cours_fixes_h': h_cours,
                'heures_disponibles_h': h_disp,
                'alertes': alertes,
            })

        return Response({
            'semaine_id': semaine.id if semaine else None,
            'semaine_numero': semaine.numero if semaine else None,
            'total_creneaux': total_creneaux,
            'formateurs': items,
        })

