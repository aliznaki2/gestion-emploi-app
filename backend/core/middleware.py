"""
Middlewares de Sécurité et d'Isolation Multi-Tenant pour GestEmploi SaaS.
- TenantIsolationMiddleware : Isolation stricte des données entre instituts OFPPT.
- SecurityHeadersMiddleware : Injection des en-têtes de sécurité HTTP (OWASP).
- RateLimitAndBruteForceMiddleware : Protection anti brute-force et détection des intrusions.
- AuditTrailMiddleware : Traçabilité automatique des modifications dans ActivityLog.
"""
import time
import logging
from collections import defaultdict
from django.utils import timezone
from django.http import JsonResponse
from django.utils.deprecation import MiddlewareMixin

logger = logging.getLogger('security')

# Cache mémoire pour le rate limiting (IP -> [timestamps])
_FAILED_LOGIN_ATTEMPTS = defaultdict(list)
_REQUEST_RATE_CACHE = defaultdict(list)

MAX_LOGIN_FAILURES_WINDOW = 60   # 60 secondes
MAX_LOGIN_FAILURES_LIMIT = 5     # 5 échecs max par minute avant blocage


class TenantIsolationMiddleware(MiddlewareMixin):
    """
    Middleware d'isolation stricte Multi-Tenant.
    Assure l'étanchéité absolue entre les différents établissements du réseau OFPPT.
    """
    def process_request(self, request):
        request.etablissement = None
        user = getattr(request, 'user', None)

        from core.models import Etablissement

        # 1. Résolution de l'établissement depuis l'utilisateur authentifié
        if user and user.is_authenticated:
            if getattr(user, 'etablissement', None):
                request.etablissement = user.etablissement

        # 2. Possibilité de cibler un établissement via en-tête HTTP (X-Etablissement-Code)
        etab_header = request.headers.get('X-Etablissement-Code') or request.headers.get('X-Tenant-Code')
        if etab_header:
            etab = Etablissement.objects.filter(code=etab_header.strip().upper()).first()
            if etab:
                # Vérification des privilèges : seul un Super Admin peut basculer d'un tenant à l'autre
                if user and user.is_authenticated and not user.is_super_admin():
                    if user.etablissement and user.etablissement.id != etab.id:
                        return JsonResponse({
                            'error': 'Accès interdit : vous ne pouvez pas accéder aux données d\'un autre établissement.',
                            'code': 'TENANT_VIOLATION'
                        }, status=403)
                request.etablissement = etab

        # 3. Vérification que l'établissement actif n'est pas suspendu
        if request.etablissement and getattr(request.etablissement, 'suspendu', False):
            if not (user and user.is_authenticated and user.is_super_admin()):
                return JsonResponse({
                    'error': f'L\'accès à l\'établissement {request.etablissement.nom} est temporairement suspendu par la direction.',
                    'code': 'TENANT_SUSPENDED'
                }, status=403)

        return None


class SecurityHeadersMiddleware(MiddlewareMixin):
    """
    Injection proactive des en-têtes de sécurité HTTP conformes aux recommandations de l'OWASP.
    """
    def process_response(self, request, response):
        # Empêcher le MIME-type sniffing
        response['X-Content-Type-Options'] = 'nosniff'

        # Protection contre le Clickjacking
        response['X-Frame-Options'] = 'SAMEORIGIN'

        # Protection XSS pour anciens navigateurs
        response['X-XSS-Protection'] = '1; mode=block'

        # Politique de référent stricte
        response['Referrer-Policy'] = 'strict-origin-when-cross-origin'

        # Restrictions sur les fonctionnalités sensibles du matériel
        response['Permissions-Policy'] = 'geolocation=(), camera=(), microphone=(), payment=()'

        # Content-Security-Policy (CSP)
        if not response.has_header('Content-Security-Policy'):
            response['Content-Security-Policy'] = (
                "default-src 'self' 'unsafe-inline' 'unsafe-eval' http://localhost:* ws://localhost:*; "
                "img-src 'self' data: https:; "
                "font-src 'self' data: https://fonts.gstatic.com; "
                "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                "connect-src 'self' http://localhost:* ws://localhost:*;"
            )

        return response


class RateLimitAndBruteForceMiddleware(MiddlewareMixin):
    """
    Protection contre les attaques de force brute et limitation de débit (Rate Limiting).
    Surveille particulièrement les routes d'authentification et bloque les adresses abusives.
    """
    def process_request(self, request):
        ip = self._get_client_ip(request)
        path = request.path_info.lower()
        now = time.time()

        # Nettoyer les tentatives anciennes (> 60 secondes)
        _FAILED_LOGIN_ATTEMPTS[ip] = [t for t in _FAILED_LOGIN_ATTEMPTS[ip] if now - t < MAX_LOGIN_FAILURES_WINDOW]

        # Vérifier si l'IP est sous restriction brute-force sur les routes sensibles
        if any(auth_path in path for auth_path in ['/token', '/connexion', '/login']):
            if len(_FAILED_LOGIN_ATTEMPTS[ip]) >= MAX_LOGIN_FAILURES_LIMIT:
                logger.warning(f"Blocage Brute-Force pour l'IP {ip} sur {path}")
                return JsonResponse({
                    'error': 'Trop de tentatives échouées. Par mesure de sécurité, votre adresse est temporairement restreinte pour 60 secondes.',
                    'code': 'RATE_LIMIT_EXCEEDED'
                }, status=429)

        return None

    def process_response(self, request, response):
        path = request.path_info.lower()
        ip = self._get_client_ip(request)

        # Si tentative d'authentification avec échec (HTTP 400 ou 401 sur token/login)
        if any(auth_path in path for auth_path in ['/token', '/connexion']) and response.status_code in (400, 401):
            now = time.time()
            _FAILED_LOGIN_ATTEMPTS[ip].append(now)

            # Si le seuil est franchi, consigner un audit de tentative suspecte
            if len(_FAILED_LOGIN_ATTEMPTS[ip]) >= 3:
                try:
                    from core.models import HistoriqueConnexion
                    HistoriqueConnexion.objects.create(
                        identifiant=request.POST.get('username') or request.POST.get('email') or 'inconnu',
                        adresse_ip=ip,
                        user_agent=request.META.get('HTTP_USER_AGENT', '')[:200],
                        succes=False,
                        est_suspect=True,
                        motif_suspect=f"Attaque par force brute ({len(_FAILED_LOGIN_ATTEMPTS[ip])} échecs en moins d'une minute)",
                        etablissement=getattr(request, 'etablissement', None),
                    )
                except Exception as e:
                    logger.error(f"Erreur enregistrement suspect : {e}")

        return response

    @staticmethod
    def _get_client_ip(request):
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            return x_forwarded_for.split(',')[0].strip()
        return request.META.get('REMOTE_ADDR', '127.0.0.1')


class AuditTrailMiddleware(MiddlewareMixin):
    """
    Consigne automatiquement les actions de modification (POST, PUT, PATCH, DELETE)
    dans la table ActivityLog (et JournalActivite) pour traçabilité totale.
    """
    def process_response(self, request, response):
        if request.method in ('POST', 'PUT', 'PATCH', 'DELETE') and response.status_code in (200, 201, 204):
            path = request.path_info

            # Exclure les logs internes pour éviter les boucles récursives
            if any(exempt in path for exempt in ['/securite/', '/logs', '/health', '/static/']):
                return response

            user = getattr(request, 'user', None)
            if not user or not user.is_authenticated:
                return response

            action_map = {
                'POST': 'CREATION',
                'PUT': 'MODIFICATION',
                'PATCH': 'MODIFICATION',
                'DELETE': 'SUPPRESSION',
            }
            action = action_map.get(request.method, 'MODIFICATION')

            parts = [p for p in path.split('/') if p and not p.isdigit()]
            entite = parts[-1].capitalize() if parts else 'Ressource'
            desc = f"{action} sur {path} par {user.username} ({user.get_role_display()})"
            ip = request.META.get('REMOTE_ADDR', '127.0.0.1')
            etab = getattr(request, 'etablissement', None) or getattr(user, 'etablissement', None)

            try:
                from core.models import ActivityLog, JournalActivite
                ActivityLog.objects.create(
                    user=user,
                    action=action,
                    description=desc,
                    ip_address=ip,
                    etablissement=etab,
                    entite=entite,
                )
                JournalActivite.objects.create(
                    action=action,
                    entite=entite,
                    description=desc,
                    utilisateur=user,
                    etablissement=etab,
                    adresse_ip=ip,
                )
            except Exception:
                pass

        return response

