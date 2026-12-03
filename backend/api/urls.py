"""
Configuration des routes d'API REST (DRF et routes de compatibilité Frontend).
"""
from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import (
    ConnexionTokenView, RafraichirTokenView, ProfilUtilisateurView,
    DeconnexionView, ReinitialiserMotDePasseView, ChangerMotDePasseView,
    VerifierEmailView, ActivityLogsListView,
    GenerationViewSet, CalculerPassagesView, SeanceViewSet, ValiderSemaineView,
    ImportAvancementView, SemaineViewSet, GroupeViewSet,
    ProfesseurViewSet, SalleViewSet, CreneauViewSet,
    ModuleViewSet, DisponibiliteViewSet,
    ContratFormateurViewSet, EmploiFormateurViewSet,
)
from .compat_views import (
    health_check, get_semaines_compat, init_semaines_compat,
    get_creneaux_compat, get_types_salles_compat, get_unites_compat,
    get_emploi_du_temps_compat, get_stats_compat,
    generer_semaine_compat, valider_semaine_compat, vider_semaine_compat,
    vider_annee_compat,
    groupes_collection, groupe_detail,
    professeurs_collection, professeur_detail,
    demandes_profil_collection, demande_profil_detail,
    approuver_demande_profil, refuser_demande_profil,
    salles_collection, salle_detail,
    modules_collection, module_detail,
    filieres_collection, filiere_detail,
    secteurs_collection, secteur_detail,
    indisponibilites_collection, indisponibilite_detail,
    disponibilites_collection, disponibilite_detail,
    affectations_collection, affectation_detail,
)

router = DefaultRouter()
router.register(r'seances', SeanceViewSet, basename='seance')
router.register(r'semaines', SemaineViewSet, basename='semaine')
router.register(r'groupes', GroupeViewSet, basename='groupe')
router.register(r'professeurs', ProfesseurViewSet, basename='professeur')
router.register(r'salles', SalleViewSet, basename='salle')
router.register(r'creneaux', CreneauViewSet, basename='creneau')
router.register(r'modules', ModuleViewSet, basename='module')
router.register(r'disponibilites', DisponibiliteViewSet, basename='disponibilite')
router.register(r'contrats-formateurs', ContratFormateurViewSet, basename='contrat-formateur')
router.register(r'emplois-formateurs', EmploiFormateurViewSet, basename='emploi-formateur')

urlpatterns = [
    # ─── Routes Directes pour le Dashboard React (Compatibilité Port 3001) ───
    path('health', health_check, name='compat_health'),
    path('health/', health_check),
    path('semaines', get_semaines_compat, name='compat_semaines'),
    path('init-semaines', init_semaines_compat, name='compat_init_semaines'),
    path('creneaux', get_creneaux_compat, name='compat_creneaux'),
    path('types-salles', get_types_salles_compat, name='compat_types_salles'),
    path('unites', get_unites_compat, name='compat_unites'),

    # ─── CRUD Séances (routes sans slash final utilisées par React) ──────────
    path('seances', SeanceViewSet.as_view({'get': 'list', 'post': 'create'}), name='compat_seances'),
    path('seances/<int:pk>', SeanceViewSet.as_view({
        'get': 'retrieve', 'put': 'update', 'patch': 'partial_update', 'delete': 'destroy'
    }), name='compat_seance_detail'),
    path('seances/<int:pk>/deverrouiller', SeanceViewSet.as_view({'post': 'deverrouiller'}), name='compat_seance_deverrouiller'),

    # ─── CRUD Données de Base (sans slash final, format attendu par React) ───
    path('groupes', groupes_collection, name='compat_groupes'),
    path('groupes/<int:pk>', groupe_detail, name='compat_groupe_detail'),
    path('professeurs', professeurs_collection, name='compat_professeurs'),
    path('professeurs/<int:pk>', professeur_detail, name='compat_professeur_detail'),
    path('demandes-profil', demandes_profil_collection, name='compat_demandes_profil'),
    path('demandes-profil/<int:pk>', demande_profil_detail, name='compat_demande_profil_detail'),
    path('demandes-profil/<int:pk>/approuver', approuver_demande_profil, name='compat_demande_profil_approuver'),
    path('demandes-profil/<int:pk>/refuser', refuser_demande_profil, name='compat_demande_profil_refuser'),
    path('salles', salles_collection, name='compat_salles'),
    path('salles/<int:pk>', salle_detail, name='compat_salle_detail'),
    path('modules', modules_collection, name='compat_modules'),
    path('modules/<int:pk>', module_detail, name='compat_module_detail'),
    path('filieres', filieres_collection, name='compat_filieres'),
    path('filieres/<int:pk>', filiere_detail, name='compat_filiere_detail'),
    path('secteurs', secteurs_collection, name='compat_secteurs'),
    path('secteurs/<int:pk>', secteur_detail, name='compat_secteur_detail'),
    path('indisponibilites', indisponibilites_collection, name='compat_indisponibilites'),
    path('indisponibilites/<int:pk>', indisponibilite_detail, name='compat_indisponibilite_detail'),
    path('affectations', affectations_collection, name='compat_affectations'),
    path('affectations/<int:pk>', affectation_detail, name='compat_affectation_detail'),
    path('disponibilites', disponibilites_collection, name='compat_disponibilites'),
    path('disponibilites/<int:pk>', disponibilite_detail, name='compat_disponibilite_detail'),

    # ─── Emploi du temps, statistiques & actions ─────────────────────────────
    path('emploi-du-temps/<int:semaine_id>', get_emploi_du_temps_compat, name='compat_emploi_du_temps'),
    path('emploi-du-temps/<int:semaine_id>/', get_emploi_du_temps_compat),
    path('stats/<int:semaine_id>', get_stats_compat, name='compat_stats'),
    path('stats/<int:semaine_id>/', get_stats_compat),
    path('generer/<int:semaine_id>', generer_semaine_compat, name='compat_generer'),
    path('generer/<int:semaine_id>/', generer_semaine_compat),
    path('semaines/<int:semaine_id>/valider', valider_semaine_compat, name='compat_valider'),
    path('vider-semaine/<int:semaine_id>', vider_semaine_compat, name='compat_vider'),
    path('vider-semaine/<int:semaine_id>/', vider_semaine_compat),
    path('vider-annee', vider_annee_compat, name='compat_vider_annee'),
    path('vider-annee/', vider_annee_compat),
    path('vider-annee/<int:annee_id>', vider_annee_compat, name='compat_vider_annee_id'),
    path('vider-annee/<int:annee_id>/', vider_annee_compat),

    # ─── Authentification JWT, Sécurité & Profil ─────────────────────────────
    path('auth/connexion/', ConnexionTokenView.as_view(), name='token_obtain_pair'),
    path('auth/rafraichir/', RafraichirTokenView.as_view(), name='token_refresh'),
    path('auth/deconnexion/', DeconnexionView.as_view(), name='auth_deconnexion'),
    path('auth/profil/', ProfilUtilisateurView.as_view(), name='profil_utilisateur'),
    path('auth/mot-de-passe/reinitialiser/', ReinitialiserMotDePasseView.as_view(), name='auth_reinitialiser_mdp'),
    path('auth/mot-de-passe/changer/', ChangerMotDePasseView.as_view(), name='auth_changer_mdp'),
    path('auth/verifier-email/', VerifierEmailView.as_view(), name='auth_verifier_email'),
    path('securite/activity-logs/', ActivityLogsListView.as_view(), name='activity_logs_list'),

    # ─── Génération Automatique DRF ──────────────────────────────────────────
    path('generation/', GenerationViewSet.as_view({'get': 'list', 'post': 'create'}), name='generation_list_create'),
    path('generation/<int:pk>/', GenerationViewSet.as_view({'get': 'retrieve'}), name='generation_detail'),
    path('passages/calculer/', CalculerPassagesView.as_view(), name='calculer_passages'),

    # ─── Validation Semaine DRF ──────────────────────────────────────────────
    path('semaines/<int:semaine_id>/valider/', ValiderSemaineView.as_view(), name='valider_semaine'),

    # ─── Import & Normalisation Excel / CSV ──────────────────────────────────
    path('import/', ImportAvancementView.as_view(), name='import_avancement'),

    # ─── DRF ViewSets Router ─────────────────────────────────────────────────
    path('', include(router.urls)),
]
