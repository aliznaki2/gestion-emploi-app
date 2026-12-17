"""Vues d'authentification personnalisées pour connexion unique."""
import hashlib
import logging
import re
from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from rest_framework import status
from rest_framework.response import Response
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework.decorators import api_view

from core.models import Utilisateur

logger = logging.getLogger(__name__)
User = get_user_model()


def _identifiant_existe_deja(email_normalise):
    """Vérifie si un compte avec cet e-mail existe déjà (unique)."""
    return User.objects.filter(email__iexact=email_normalise).count() > 1


class ConnexionUniqueSerializer(TokenObtainPairSerializer):
    """Sérialiseur de connexion qui accepte identifiant (e-mail ou username) + mot de passe.

    - Corps attendu : {identifiant, password} ou {username, password} (compatibilité).
    - L'identifiant est d'abord cherché comme e-mail (unique, insensible à la casse).
    - En cas d'échec, recherche en username.
    - Tous les échecs renvoient le même message 401 : « Identifiant ou mot de passe incorrect. ».
    - En cas de succès : {access, refresh, utilisateur: {id, nom_complet, role, espace, professeur_id}}.
    """

    def validate(self, attrs):
        # Garder la compatibilité avec {username, password}
        identifiant = attrs.get('identifiant', attrs.get('username', '')).strip()
        password = attrs.get('password', '').strip()

        if not identifiant or not password:
            raise Exception('Identifiant ou mot de passe manquant.')

        user = None
        espace = None

        # 1. Essayer d'abord comme e-mail (insensible à la casse, unique exigée)
        email_normalise = identifiant.lower().strip()
        try:
            users_by_email = User.objects.filter(email__iexact=email_normalise)
            if users_by_email.count() == 1:
                user = users_by_email.first()
            elif users_by_email.count() > 1:
                # Plusieurs comptes avec le même e-mail : échec générique
                logger.warning(
                    "Tentative de connexion avec e-mail ambigu : %s (comptes trouvés : %d)",
                    email_normalise,
                    users_by_email.count(),
                )
                raise Exception('Identifiant ou mot de passe incorrect.')
            else:
                # E-mail non trouvé, essayer en username
                pass
        except Exception:
            raise Exception('Identifiant ou mot de passe incorrect.')

        if user is None:
            # 2. Essayer en username
            users_by_username = User.objects.filter(username__iexact=identifiant)
            if users_by_username.count() == 1:
                user = users_by_username.first()
            elif users_by_username.count() > 1:
                logger.warning(
                    "Tentative de connexion avec username ambigu : %s (comptes trouvés : %d)",
                    identifiant,
                    users_by_username.count(),
                )
                raise Exception('Identifiant ou mot de passe incorrect.')
            else:
                raise Exception('Identifiant ou mot de passe incorrect.')

        # 3. Vérifier que le compte est actif
        if not user.is_active:
            logger.warning("Tentative de connexion avec compte inactif : %s", user.username)
            raise Exception('Identifiant ou mot de passe incorrect.')

        # 4. Vérifier le mot de passe
        if not user.check_password(password):
            logger.warning("Échec mot de passe pour : %s", user.username)
            raise Exception('Identifiant ou mot de passe incorrect.')

        # 5. Tout est bon : générer les tokens
        data = super().validate(attrs)

        # Ajouter les informations personnalisées
        nom_complet = user.get_full_name() or user.username
        role = user.role

        # Calculer l'espace
        if role == 'super_admin' or user.is_superuser:
            espace = 'super_admin'
        elif role == 'admin':
            espace = 'admin'
        elif role == 'professeur':
            espace = 'professeur'
        elif role == 'stagiaire':
            espace = 'stagiaire'
        else:
            espace = role  # Fallback

        data['utilisateur'] = {
            'id': user.id,
            'nom_complet': nom_complet,
            'role': role,
            'espace': espace,
            'professeur_id': user.professeur_id,
        }

        return data


class ConnexionUniqueView(TokenObtainPairView):
    """Vue de connexion unique avec le sérialiseur personnalisé."""
    serializer_class = ConnexionUniqueSerializer


@api_view(['POST'])
def connexion_demo(request):
    """Endpoint de démonstration pour les comptes fixes (non utilisé en production)."""
    pass


def _fail_login(request, message='Identifiant ou mot de passe incorrect.'):
    """Réponse d'échec uniforme pour tous les cas de figure."""
    return Response(
        {'detail': message},
        status=status.HTTP_401_UNAUTHORIZED,
    )


@api_view(['POST'])
def connexion_retourne_401_toujours(request):
    """Point d'entrée compatible : accepte {username, password} ou {identifiant, password}."""
    from rest_framework_simplejwt.exceptions import TokenError

    # Essayer d'abord le sérialiseur personnalisé
    serializer = ConnexionUniqueSerializer(data=request.data)
    if serializer.is_valid():
        return ConnexionUniqueView.as_view()(request._request)

    # Si le sérialiseur personnalisé échoue (mauvais format ou erreur),
    # tenter le(TokenObtainPairSerializer standard pour compatibilité)
    from rest_framework_simplejwt.serializers import TokenObtainPairSerializer as StdSerializer
    std_serializer = StdSerializer(data=request.data)
    if std_serializer.is_valid():
        # Déjà un succès via le standard, mais on applique quand même le format uniforme
        data = std_serializer.validated_data
        # Extraire l'utilisateur
        from django.contrib.auth import get_user_model
        User = get_user_model()
        user = User.objects.get(username=data['user'].username)
        # Construire la réponse uniforme
        nom_complet = user.get_full_name() or user.username
        return Response({
            'access': data['access'],
            'refresh': data['refresh'],
            'utilisateur': {
                'id': user.id,
                'nom_complet': nom_complet,
                'role': user.role,
                'espace': user.role,  # fallback
                'professeur_id': user.professeur_id,
            },
        }, status=status.HTTP_200_OK)

    # Tout échec => message uniforme 401
    return _fail_login(request)


def fail_login(request, message='Identifiant ou mot de passe incorrect.'):
    """Alias pour réponse d'échec uniforme."""
    return Response({'detail': message}, status=status.HTTP_401_UNAUTHORIZED)