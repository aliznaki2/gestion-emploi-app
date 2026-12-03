
"""
Sérialiseurs Django REST Framework pour l'application OFPPT.
"""
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from django.contrib.auth import authenticate
from core.models import (
    Utilisateur, Secteur, Filiere, Groupe, TypeSalle, Salle,
    Module, AnneeScolaire, Semestre, Semaine, Professeur,
    Creneau, Disponibilite, ContratFormateur, EmploiFormateur,
    UniteEnseignement, VolumeHoraire,
    Passage, TacheGeneration, Journal, Seance, SeanceGroupe,
    SeanceProfesseur
)


# ─── Utilisateur ───────────────────────────────────────────────────────────────
class UtilisateurSerializer(serializers.ModelSerializer):
    professeur_id = serializers.SerializerMethodField()

    class Meta:
        model = Utilisateur
        fields = [
            'id', 'username', 'email', 'first_name', 'last_name',
            'role', 'telephone', 'professeur_id'
        ]
        read_only_fields = ['id', 'professeur_id']

    def get_professeur_id(self, obj):
        prof = getattr(obj, 'professeur', None)
        return prof.id if prof else None


# ─── Données de Base ──────────────────────────────────────────────────────────
class SecteurSerializer(serializers.ModelSerializer):
    class Meta:
        model = Secteur
        fields = '__all__'


class FiliereSerializer(serializers.ModelSerializer):
    secteur_nom = serializers.ReadOnlyField(source='secteur.intitule')
    modules = serializers.PrimaryKeyRelatedField(many=True, read_only=True)

    class Meta:
        model = Filiere
        fields = ['id', 'code', 'intitule', 'secteur', 'secteur_nom', 'niveau', 'modules']


class GroupeSerializer(serializers.ModelSerializer):
    filiere_code = serializers.ReadOnlyField(source='filiere.code')
    filiere_nom = serializers.ReadOnlyField(source='filiere.intitule')

    class Meta:
        model = Groupe
        fields = [
            'id', 'code', 'filiere', 'filiere_code', 'filiere_nom',
            'annee_etude', 'effectif', 'regime', 'mode_formation', 'actif'
        ]


class TypeSalleSerializer(serializers.ModelSerializer):
    class Meta:
        model = TypeSalle
        fields = '__all__'


class SalleSerializer(serializers.ModelSerializer):
    type_salle_code = serializers.ReadOnlyField(source='type_salle.code')
    type_salle_libelle = serializers.ReadOnlyField(source='type_salle.libelle')
    est_virtuelle = serializers.ReadOnlyField()

    class Meta:
        model = Salle
        fields = [
            'id', 'nom', 'type_salle', 'type_salle_code', 'type_salle_libelle',
            'capacite', 'actif', 'est_virtuelle'
        ]


class ModuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Module
        fields = [
            'id', 'code', 'intitule', 'type_module', 'regional',
            'efm_fin_module', 'date_efm', 'seances_2_5_autorisees',
            'types_salles_compatibles',
        ]


class AnneeScolaireSerializer(serializers.ModelSerializer):
    class Meta:
        model = AnneeScolaire
        fields = '__all__'


class SemestreSerializer(serializers.ModelSerializer):
    annee_libelle = serializers.ReadOnlyField(source='annee_scolaire.libelle')

    class Meta:
        model = Semestre
        fields = ['id', 'annee_scolaire', 'annee_libelle', 'numero', 'date_debut', 'date_fin']


class SemaineSerializer(serializers.ModelSerializer):
    annee_libelle = serializers.ReadOnlyField(source='annee_scolaire.libelle')
    semestre_numero = serializers.ReadOnlyField(source='semestre.numero')
    nb_seances = serializers.SerializerMethodField()

    class Meta:
        model = Semaine
        fields = [
            'id', 'annee_scolaire', 'annee_libelle', 'semestre', 'semestre_numero',
            'numero', 'date_debut', 'date_fin', 'active', 'nb_seances'
        ]

    def get_nb_seances(self, obj):
        return obj.seances.count()


class CreneauSerializer(serializers.ModelSerializer):
    periode = serializers.ReadOnlyField()
    jour_nom = serializers.CharField(source='get_jour_display', read_only=True)

    class Meta:
        model = Creneau
        fields = ['id', 'jour', 'jour_nom', 'numero_seance', 'heure_debut', 'heure_fin', 'duree_h', 'periode']


class ProfesseurSerializer(serializers.ModelSerializer):
    salle_preferee_nom = serializers.ReadOnlyField(source='salle_preferee.nom')
    salle_preferee_matin_nom = serializers.ReadOnlyField(source='salle_preferee_matin.nom')
    salle_preferee_apm_nom = serializers.ReadOnlyField(source='salle_preferee_apm.nom')
    modules = serializers.PrimaryKeyRelatedField(many=True, read_only=True)
    affectations = serializers.SerializerMethodField()

    class Meta:
        model = Professeur
        fields = [
            'id', 'matricule', 'nom_complet', 'utilisateur', 'email', 'telephone',
            'statut',
            'heures_max_semaine', 'taux_presence', 'salle_preferee',
            'salle_preferee_nom', 'salle_preferee_matin', 'salle_preferee_matin_nom',
            'salle_preferee_apm', 'salle_preferee_apm_nom', 'actif', 'modules',
            'affectations',
        ]

    def get_affectations(self, obj):
        return [
            {'module_id': a.module_id, 'groupe_id': a.groupe_id}
            for a in obj.affectations_enseignement.all()
        ]


class DisponibiliteSerializer(serializers.ModelSerializer):
    creneau_details = CreneauSerializer(source='creneau', read_only=True)

    class Meta:
        model = Disponibilite
        fields = ['id', 'professeur', 'creneau', 'creneau_details', 'etat']


class ContratFormateurSerializer(serializers.ModelSerializer):
    professeur_nom = serializers.ReadOnlyField(source='professeur.nom_complet')
    professeur_matricule = serializers.ReadOnlyField(source='professeur.matricule')
    statut_libelle = serializers.CharField(source='get_statut_display', read_only=True)
    est_expire = serializers.SerializerMethodField()

    class Meta:
        model = ContratFormateur
        fields = [
            'id', 'professeur', 'professeur_nom', 'professeur_matricule',
            'etablissement', 'reference', 'date_debut', 'date_fin',
            'volume_horaire_hebdo', 'statut', 'statut_libelle', 'est_expire',
            'notes', 'date_creation', 'date_modification',
        ]
        read_only_fields = ['id', 'date_creation', 'date_modification']

    def get_est_expire(self, obj):
        from datetime import date
        return obj.statut == ContratFormateur.STATUT_EXPIRE or (
            bool(obj.date_fin) and obj.date_fin < date.today()
        )

    def validate(self, attrs):
        date_debut = attrs.get('date_debut', getattr(self.instance, 'date_debut', None))
        date_fin = attrs.get('date_fin', getattr(self.instance, 'date_fin', None))
        volume = attrs.get('volume_horaire_hebdo', getattr(self.instance, 'volume_horaire_hebdo', 30))
        if date_debut and date_fin and date_fin < date_debut:
            raise serializers.ValidationError({
                'date_fin': "La date de fin du contrat doit être postérieure à la date de début."
            })
        if volume is not None and (float(volume) <= 0 or float(volume) > 60):
            raise serializers.ValidationError({
                'volume_horaire_hebdo': "Le volume horaire hebdomadaire doit être compris entre 0,5 et 60 h."
            })
        return attrs


class EmploiFormateurSerializer(serializers.ModelSerializer):
    professeur_nom = serializers.ReadOnlyField(source='professeur.nom_complet')
    contrat_reference = serializers.ReadOnlyField(source='contrat.reference')
    contrat_statut = serializers.ReadOnlyField(source='contrat.statut')
    contrat_date_debut = serializers.ReadOnlyField(source='contrat.date_debut')
    contrat_date_fin = serializers.ReadOnlyField(source='contrat.date_fin')
    contrat_volume_horaire = serializers.ReadOnlyField(source='contrat.volume_horaire_hebdo')
    creneau_details = CreneauSerializer(source='creneau', read_only=True)
    jour = serializers.ReadOnlyField(source='creneau.jour')
    numero_seance = serializers.ReadOnlyField(source='creneau.numero_seance')
    heure_debut = serializers.SerializerMethodField()
    heure_fin = serializers.SerializerMethodField()
    type_libelle = serializers.CharField(source='get_type_display', read_only=True)
    motif = serializers.CharField(source='libelle', required=False, allow_blank=True)
    cree_par_nom = serializers.ReadOnlyField(source='cree_par.username')

    class Meta:
        model = EmploiFormateur
        fields = [
            'id', 'professeur', 'professeur_nom', 'contrat', 'contrat_reference',
            'contrat_statut', 'contrat_date_debut', 'contrat_date_fin',
            'contrat_volume_horaire', 'creneau', 'creneau_details', 'jour',
            'numero_seance', 'heure_debut', 'heure_fin', 'type', 'type_libelle',
            'libelle', 'motif', 'date_debut', 'date_fin', 'actif',
            'cree_par', 'cree_par_nom', 'date_creation', 'date_modification',
        ]
        read_only_fields = ['id', 'cree_par', 'date_creation', 'date_modification']

    def get_heure_debut(self, obj):
        return obj.creneau.heure_debut.strftime('%H:%M') if obj.creneau_id else None

    def get_heure_fin(self, obj):
        return obj.creneau.heure_fin.strftime('%H:%M') if obj.creneau_id else None

    def validate(self, attrs):
        from django.core.exceptions import ValidationError as DjangoValidationError
        instance = self.instance or EmploiFormateur()
        for champ in ('professeur', 'contrat', 'creneau', 'type', 'libelle', 'date_debut', 'date_fin', 'actif'):
            if champ in attrs:
                setattr(instance, champ, attrs[champ])
        try:
            instance.clean()
        except DjangoValidationError as exc:
            raise serializers.ValidationError({'detail': exc.messages[0] if exc.messages else str(exc)})
        return attrs


# ─── Unités Pédagogiques & Volumes ───────────────────────────────────────────
class VolumeHoraireSerializer(serializers.ModelSerializer):
    heures_restantes = serializers.ReadOnlyField()

    class Meta:
        model = VolumeHoraire
        fields = [
            'id', 'unite', 'h_total', 'h_presentiel', 'h_synchrone',
            'h_asynchrone', 'heures_effectuees', 'heures_restantes'
        ]


class PassageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Passage
        fields = '__all__'


class UniteEnseignementSerializer(serializers.ModelSerializer):
    module_details = ModuleSerializer(source='module', read_only=True)
    volume_horaire = VolumeHoraireSerializer(read_only=True)
    groupes = serializers.SerializerMethodField()
    professeurs = serializers.SerializerMethodField()

    class Meta:
        model = UniteEnseignement
        fields = [
            'id', 'module', 'module_details', 'annee_scolaire', 'semestre',
            'code_fusion', 'volume_horaire', 'groupes', 'professeurs'
        ]

    def get_groupes(self, obj):
        return [{'id': g.id, 'code': g.code} for g in Groupe.objects.filter(groupe_unites__unite=obj)]

    def get_professeurs(self, obj):
        return [
            {'id': p.id, 'nom_complet': p.nom_complet, 'matricule': p.matricule}
            for p in Professeur.objects.filter(professeur_unites__unite=obj)
        ]


# ─── Tâches de Génération & Logs ─────────────────────────────────────────────
class JournalSerializer(serializers.ModelSerializer):
    class Meta:
        model = Journal
        fields = ['id', 'tache', 'niveau', 'message', 'horodatage']


class TacheGenerationSerializer(serializers.ModelSerializer):
    semaine_numero = serializers.ReadOnlyField(source='semaine.numero')
    journaux = JournalSerializer(many=True, read_only=True)
    cree_par_nom = serializers.ReadOnlyField(source='cree_par.username')

    class Meta:
        model = TacheGeneration
        fields = [
            'id', 'semaine', 'semaine_numero', 'semestre', 'statut',
            'message', 'temps_resolution_ms', 'score_penalite', 'resume',
            'cree_par', 'cree_par_nom', 'date_debut', 'date_fin', 'journaux'
        ]


# ─── Séances & Emplois du Temps ───────────────────────────────────────────────
class SeanceGroupeSerializer(serializers.ModelSerializer):
    groupe_code = serializers.ReadOnlyField(source='groupe.code')

    class Meta:
        model = SeanceGroupe
        fields = ['id', 'seance', 'groupe', 'groupe_code', 'semaine', 'creneau']


class SeanceProfesseurSerializer(serializers.ModelSerializer):
    professeur_nom = serializers.ReadOnlyField(source='professeur.nom_complet')

    class Meta:
        model = SeanceProfesseur
        fields = ['id', 'seance', 'professeur', 'professeur_nom', 'semaine', 'creneau']


class SeanceSerializer(serializers.ModelSerializer):
    module_code = serializers.ReadOnlyField(source='unite.module.code')
    module_intitule = serializers.ReadOnlyField(source='unite.module.intitule')
    module_type = serializers.ReadOnlyField(source='unite.module.type_module')
    salle_nom = serializers.ReadOnlyField(source='salle.nom')
    professeur_nom = serializers.ReadOnlyField(source='professeur.nom_complet')
    creneau_details = CreneauSerializer(source='creneau', read_only=True)
    origine_libelle = serializers.CharField(source='get_origine_display', read_only=True)
    groupes = serializers.SerializerMethodField()
    professeurs = serializers.SerializerMethodField()

    class Meta:
        model = Seance
        fields = [
            'id', 'unite', 'module_code', 'module_intitule', 'module_type',
            'semaine', 'creneau', 'creneau_details', 'salle', 'salle_nom',
            'professeur', 'professeur_nom', 'mode', 'nature', 'bloc_no',
            'statut', 'origine', 'origine_libelle', 'verrouillee', 'tache',
            'date_creation', 'date_modification', 'groupes', 'professeurs'
        ]

    def get_groupes(self, obj):
        return [
            {'id': sg.groupe_id, 'code': sg.groupe.code}
            for sg in obj.seance_groupes.select_related('groupe').all()
        ]

    def get_professeurs(self, obj):
        return [
            {'id': sp.professeur_id, 'nom_complet': sp.professeur.nom_complet}
            for sp in obj.seance_professeurs.select_related('professeur').all()
        ]


# ─── Requêtes d'Actions Métier ────────────────────────────────────────────────
class LancerGenerationSerializer(serializers.Serializer):
    semaine_id = serializers.IntegerField(required=False)
    semaine = serializers.IntegerField(required=False)
    max_time_seconds = serializers.IntegerField(default=60, min_value=5, max_value=600)
    groupes_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        allow_empty=True,
    )

    def validate(self, attrs):
        semaine_id = attrs.get('semaine_id') or attrs.get('semaine')
        if not semaine_id:
            raise serializers.ValidationError(
                {'semaine_id': "Le champ 'semaine' ou 'semaine_id' est obligatoire."}
            )
        attrs['semaine_id'] = semaine_id
        return attrs


class ValiderSemaineSerializer(serializers.Serializer):
    confirmer = serializers.BooleanField(default=True)


class ImportFichierSerializer(serializers.Serializer):
    fichier = serializers.FileField(required=True)
    annee_scolaire_id = serializers.IntegerField(required=False)


# ─── Authentification Sécurisée Multi-Tenant ──────────────────────────────────
class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """
    Sérialiseur JWT enrichi avec validation de tenant et audit de sécurité.
    Supporte l'authentification par email ou nom d'utilisateur.
    """
    username_field = 'username'

    def validate(self, attrs):
        identifiant = attrs.get('username', '').strip()
        password = attrs.get('password', '')

        user = authenticate(username=identifiant, password=password)
        if not user:
            from core.models import Utilisateur
            user_by_email = Utilisateur.objects.filter(email=identifiant).first()
            if user_by_email:
                user = authenticate(username=user_by_email.username, password=password)

        if not user:
            try:
                from core.models import HistoriqueConnexion
                HistoriqueConnexion.objects.create(
                    identifiant=identifiant,
                    succes=False,
                    est_suspect=False,
                    motif_suspect="Mot de passe ou identifiant invalide",
                )
            except Exception:
                pass
            raise serializers.ValidationError({"detail": "Identifiant ou mot de passe incorrect."})

        if not user.is_active:
            raise serializers.ValidationError({"detail": "Ce compte utilisateur a été désactivé."})

        if user.etablissement and user.etablissement.suspendu and not user.is_super_admin():
            raise serializers.ValidationError({
                "detail": f"L'accès pour l'établissement {user.etablissement.nom} est temporairement suspendu."
            })

        data = super().validate({'username': user.username, 'password': password})

        etab_data = None
        if user.etablissement:
            etab = user.etablissement
            etab_data = {
                'id': etab.id,
                'code': etab.code,
                'nom': etab.nom,
                'nom_court': etab.nom_court,
                'couleur_accent': etab.couleur_accent,
                'actif': etab.actif,
                'suspendu': etab.suspendu,
            }

        data['user'] = {
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'nom_complet': f"{user.first_name} {user.last_name}".strip() or user.username,
            'role': user.role,
            'is_super_admin': user.is_super_admin(),
            'professeur_id': getattr(user, 'professeur', None).id if getattr(user, 'professeur', None) else None,
        }
        data['etablissement'] = etab_data

        try:
            from core.models import HistoriqueConnexion, ActivityLog, JournalActivite
            HistoriqueConnexion.objects.create(
                identifiant=user.username,
                succes=True,
                utilisateur=user,
                etablissement=user.etablissement,
            )
            ActivityLog.objects.create(
                user=user,
                action='CONNEXION',
                description=f"Connexion réussie de l'utilisateur {user.username} ({user.get_role_display()})",
                etablissement=user.etablissement,
            )
            JournalActivite.objects.create(
                action='CONNEXION',
                entite='Authentification',
                description=f"Connexion réussie de l'utilisateur {user.username} ({user.get_role_display()})",
                utilisateur=user,
                etablissement=user.etablissement,
            )
        except Exception:
            pass

        return data

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token['role'] = user.role
        token['is_super_admin'] = user.is_super_admin()
        token['etablissement_id'] = user.etablissement_id
        token['etablissement_code'] = user.etablissement.code if user.etablissement else None
        return token


