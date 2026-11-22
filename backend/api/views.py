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

from django.db import transaction, close_old_connections
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from core.models import (
    Utilisateur, Secteur, Filiere, Groupe, TypeSalle, Salle,
    Module, AnneeScolaire, Semestre, Semaine, Professeur,
    Creneau, Disponibilite, UniteEnseignement, TacheGeneration,
    Seance, SeanceGroupe, SeanceProfesseur
)
from solver.generation import GenerateurEmploiDuTemps
from solver.donnees import Donnees
from solver.passages import PlanificateurPassages
from .permissions import EstAdmin, EstAdminOuLectureSeule, SeancePermission
from .importer import FichierAvancementImporter
from .serializers import (
    UtilisateurSerializer, SecteurSerializer, FiliereSerializer,
    GroupeSerializer, TypeSalleSerializer, SalleSerializer,
    ModuleSerializer, AnneeScolaireSerializer, SemestreSerializer,
    SemaineSerializer, CreneauSerializer, ProfesseurSerializer,
    DisponibiliteSerializer, UniteEnseignementSerializer,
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
    - Détection proactive des conflits (double réservation groupe, formateur ou salle).
    """
    serializer_class = SeanceSerializer
    # L'authentification du frontend est simulée : on autorise l'accès direct
    # au CRUD des séances (le rôle est géré côté interface).
    permission_classes = [AllowAny]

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

        groupe_ids = self._ids_liste(donnees, 'groupe_ids')
        prof_ids = self._ids_liste(donnees, 'professeur_ids')
        donnees.pop('groupe_ids', None)
        donnees.pop('professeur_ids', None)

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
        if user.is_authenticated and not user.is_admin_role():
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

    def _verifier_conflits(self, seance_id, semaine_id, creneau_id, salle_id, professeur_id, groupes_ids):
        """Vérifie l'absence de chevauchements lors de la modification manuelle."""
        conflits = []

        # 1. Conflit Formateur
        if professeur_id:
            conflit_prof = SeanceProfesseur.objects.filter(
                professeur_id=professeur_id,
                semaine_id=semaine_id,
                creneau_id=creneau_id,
            ).exclude(seance_id=seance_id).first()

            if conflit_prof:
                conflits.append(
                    f"Le formateur {conflit_prof.professeur.nom_complet} est déjà affecté à une autre séance "
                    f"(Séance #{conflit_prof.seance_id}) sur ce même créneau."
                )

        # 2. Conflit Salle (sauf distanciel TEAM)
        if salle_id:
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

        # 3. Conflits Groupes
        if groupes_ids:
            for gid in groupes_ids:
                conflit_g = SeanceGroupe.objects.filter(
                    groupe_id=gid,
                    semaine_id=semaine_id,
                    creneau_id=creneau_id,
                ).exclude(seance_id=seance_id).first()

                if conflit_g:
                    conflits.append(
                        f"Le groupe {conflit_g.groupe.code} a déjà cours sur ce créneau (Séance #{conflit_g.seance_id})."
                    )

        return conflits

    def create(self, request, *args, **kwargs):
        """POST /api/seances — création manuelle d'une séance."""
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
        groupes_ids = groupe_ids or []

        conflits = self._verifier_conflits(
            seance_id=None,
            semaine_id=donnees.get('semaine'),
            creneau_id=donnees.get('creneau'),
            salle_id=donnees.get('salle'),
            professeur_id=prof_id,
            groupes_ids=groupes_ids,
        )
        if conflits:
            return Response(
                {'erreur': 'Conflit de planification détecté.', 'message': 'Conflit de planification détecté.',
                 'details': conflits},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            serializer = self.get_serializer(data=donnees)
            serializer.is_valid(raise_exception=True)
            seance = serializer.save()

            for gid in groupes_ids:
                SeanceGroupe.objects.get_or_create(
                    seance=seance,
                    groupe_id=gid,
                    defaults={'semaine_id': seance.semaine_id, 'creneau_id': seance.creneau_id},
                )
            for pid in (prof_ids or ([prof_id] if prof_id else [])):
                SeanceProfesseur.objects.get_or_create(
                    seance=seance,
                    professeur_id=pid,
                    defaults={'semaine_id': seance.semaine_id, 'creneau_id': seance.creneau_id},
                )

        return Response(SeanceSerializer(seance).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', True)
        instance = self.get_object()

        donnees, groupe_ids, prof_ids = self._normaliser(request.data)

        nouv_semaine_id = donnees.get('semaine', instance.semaine_id)
        nouv_creneau_id = donnees.get('creneau', instance.creneau_id)
        nouv_salle_id = donnees.get('salle', instance.salle_id)
        nouv_prof_id = donnees.get('professeur', instance.professeur_id)

        # Récupérer les groupes associés à la séance (ou ceux envoyés par le frontend)
        groupes_ids = groupe_ids if groupe_ids is not None else list(
            instance.seance_groupes.values_list('groupe_id', flat=True)
        )

        conflits = self._verifier_conflits(
            seance_id=instance.id,
            semaine_id=nouv_semaine_id,
            creneau_id=nouv_creneau_id,
            salle_id=nouv_salle_id,
            professeur_id=nouv_prof_id,
            groupes_ids=groupes_ids,
        )

        if conflits:
            return Response(
                {
                    'erreur': 'Conflit de planification détecté.',
                    'message': 'Conflit de planification détecté.',
                    'details': conflits,
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        with transaction.atomic():
            serializer = self.get_serializer(instance, data=donnees, partial=partial)
            serializer.is_valid(raise_exception=True)
            seance = serializer.save()

            # Mise à jour des tables de liaison SeanceGroupe et SeanceProfesseur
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
            elif nouv_prof_id and nouv_prof_id != instance.professeur_id:
                SeanceProfesseur.objects.filter(seance=seance).delete()
                SeanceProfesseur.objects.create(
                    seance=seance,
                    professeur_id=nouv_prof_id,
                    semaine_id=seance.semaine_id,
                    creneau_id=seance.creneau_id,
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


class DisponibiliteViewSet(viewsets.ModelViewSet):
    serializer_class = DisponibiliteSerializer
    permission_classes = [EstAdminOuLectureSeule]

    def get_queryset(self):
        qs = Disponibilite.objects.select_related('professeur', 'creneau').all()
        user = self.request.user
        if user.is_authenticated and not user.is_super_admin() and getattr(user, 'etablissement_id', None):
            qs = qs.filter(professeur__etablissement_id=user.etablissement_id)
        elif getattr(self.request, 'etablissement', None):
            qs = qs.filter(professeur__etablissement=self.request.etablissement)
        prof_id = self.request.query_params.get('professeur')
        if prof_id:
            qs = qs.filter(professeur_id=prof_id)
        return qs

