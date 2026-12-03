"""
Modèles du Domaine Métier OFPPT (MCD / MLD).
Génération automatique d'emplois du temps sous contraintes.
"""
from django.db import models
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _


# ─── 0. Établissement (Tenant SaaS) ────────────────────────────────────────────
class Etablissement(models.Model):
    """Établissement de formation (tenant SaaS multi-établissement)."""
    code = models.CharField(max_length=30, unique=True, verbose_name=_("Code"))
    nom = models.CharField(max_length=150, verbose_name=_("Nom complet"))
    nom_court = models.CharField(max_length=50, blank=True, default='', verbose_name=_("Nom court"))
    ville = models.CharField(max_length=100, blank=True, default='', verbose_name=_("Ville"))
    quartier = models.CharField(max_length=100, blank=True, default='', verbose_name=_("Quartier / District"))
    adresse = models.TextField(blank=True, default='', verbose_name=_("Adresse"))
    email = models.EmailField(blank=True, default='', verbose_name=_("Email de contact"))
    telephone = models.CharField(max_length=20, blank=True, default='', verbose_name=_("Téléphone"))
    site_web = models.URLField(blank=True, default='', verbose_name=_("Site web"))
    couleur_accent = models.CharField(max_length=7, default='#1a5fa8', verbose_name=_("Couleur d'accent (hex)"))
    actif = models.BooleanField(default=True, verbose_name=_("Actif"))
    suspendu = models.BooleanField(default=False, verbose_name=_("Suspendu"))
    max_formateurs = models.PositiveIntegerField(default=100, verbose_name=_("Limite formateurs"))
    max_groupes = models.PositiveIntegerField(default=50, verbose_name=_("Limite groupes"))
    date_creation = models.DateTimeField(auto_now_add=True, verbose_name=_("Date de création"))
    date_modification = models.DateTimeField(auto_now=True, verbose_name=_("Dernière modification"))

    class Meta:
        verbose_name = _("Établissement")
        verbose_name_plural = _("Établissements")
        ordering = ['nom']

    def __str__(self):
        return f"{self.code} - {self.nom}"

    @property
    def est_accessible(self):
        """L'établissement est accessible s'il est actif et non suspendu."""
        return self.actif and not self.suspendu


# ─── 1. Utilisateur & Rôles ────────────────────────────────────────────────────
class Utilisateur(AbstractUser):
    """
    Utilisateur du système avec contrôle des accès basé sur le rôle.
    Roles: 'super_admin', 'admin', 'professeur', 'stagiaire'.
    """
    ROLE_SUPER_ADMIN = 'super_admin'
    ROLE_ADMIN = 'admin'
    ROLE_PROFESSEUR = 'professeur'
    ROLE_STAGIAIRE = 'stagiaire'

    ROLE_CHOICES = [
        (ROLE_SUPER_ADMIN, 'Super Administrateur'),
        (ROLE_ADMIN, 'Administrateur / Planificateur'),
        (ROLE_PROFESSEUR, 'Formateur / Professeur'),
        (ROLE_STAGIAIRE, 'Stagiaire / Délégué de Groupe'),
    ]

    role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES,
        default=ROLE_STAGIAIRE,
        verbose_name=_("Rôle"),
    )
    telephone = models.CharField(max_length=20, blank=True, null=True, verbose_name=_("Téléphone"))
    etablissement = models.ForeignKey(
        Etablissement,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='utilisateurs',
        verbose_name=_("Établissement"),
        help_text=_("Null pour les super administrateurs (accès global)."),
    )

    class Meta:
        verbose_name = _("Utilisateur")
        verbose_name_plural = _("Utilisateurs")
        ordering = ['last_name', 'first_name']

    def is_super_admin(self) -> bool:
        return self.role == self.ROLE_SUPER_ADMIN

    def is_admin_role(self) -> bool:
        return self.role == self.ROLE_ADMIN or self.is_superuser

    def is_professeur_role(self) -> bool:
        return self.role == self.ROLE_PROFESSEUR

    def is_stagiaire_role(self) -> bool:
        return self.role == self.ROLE_STAGIAIRE


# ─── 2. Secteur, Filière & Groupe ──────────────────────────────────────────────
class Secteur(models.Model):
    """Secteur de formation (ex: NTIC, AGC, Génie Mécanique)."""
    etablissement = models.ForeignKey(
        Etablissement, on_delete=models.CASCADE, null=True, blank=True,
        related_name='secteurs', verbose_name=_("Établissement"),
    )
    code = models.CharField(max_length=20, unique=True, verbose_name=_("Code Secteur"))
    intitule = models.CharField(max_length=150, verbose_name=_("Intitulé"))

    class Meta:
        verbose_name = _("Secteur")
        verbose_name_plural = _("Secteurs")
        ordering = ['code']

    def __str__(self):
        return f"{self.code} - {self.intitule}"


class Filiere(models.Model):
    """Filière d'études appartenant à un secteur."""
    code = models.CharField(max_length=30, unique=True, verbose_name=_("Code Filière"))
    intitule = models.CharField(max_length=150, verbose_name=_("Intitulé"))
    secteur = models.ForeignKey(Secteur, on_delete=models.CASCADE, related_name='filieres', verbose_name=_("Secteur"))
    niveau = models.CharField(max_length=50, default='TS', verbose_name=_("Niveau de formation"))
    modules = models.ManyToManyField(
        'Module',
        blank=True,
        related_name='filieres',
        verbose_name=_("Modules enseignés"),
        help_text=_("Modules dispensés dans cette filière."),
    )

    class Meta:
        verbose_name = _("Filière")
        verbose_name_plural = _("Filières")
        ordering = ['code']

    def __str__(self):
        return f"{self.code} - {self.intitule}"


class Groupe(models.Model):
    """Groupe de stagiaires (ex: DEV101, DEV201, ID102)."""
    MODE_PRESENTIEL = 'presentiel'
    MODE_ALTERNANCE = 'alternance'
    MODE_HYBRIDE = 'hybride'

    MODE_CHOICES = [
        (MODE_PRESENTIEL, 'Présentiel'),
        (MODE_ALTERNANCE, 'Alternance'),
        (MODE_HYBRIDE, 'Hybride'),
    ]

    code = models.CharField(max_length=30, unique=True, verbose_name=_("Code Groupe"))
    etablissement = models.ForeignKey(
        Etablissement, on_delete=models.CASCADE, null=True, blank=True,
        related_name='groupes', verbose_name=_("Établissement"),
    )
    filiere = models.ForeignKey(Filiere, on_delete=models.CASCADE, related_name='groupes', verbose_name=_("Filière"))
    annee_etude = models.PositiveSmallIntegerField(default=1, verbose_name=_("Année d'étude (1 ou 2)"))
    effectif = models.PositiveIntegerField(default=25, verbose_name=_("Effectif"))
    regime = models.CharField(max_length=10, default='CDJ', verbose_name=_("Régime (CDJ / CDS)"))
    mode_formation = models.CharField(max_length=20, choices=MODE_CHOICES, default=MODE_PRESENTIEL, verbose_name=_("Mode de Formation"))
    actif = models.BooleanField(default=True, verbose_name=_("Actif"))

    class Meta:
        verbose_name = _("Groupe")
        verbose_name_plural = _("Groupes")
        ordering = ['code']

    def __str__(self):
        return f"{self.code} ({self.effectif} stagiaires)"


# ─── 3. Types de Salles & Salles ───────────────────────────────────────────────
class TypeSalle(models.Model):
    """Type de salle: Salle de Cours (SC), Salle Pratique (SP), Labo Réseau (LABO), Virtuelle (TEAM)."""
    code = models.CharField(max_length=20, unique=True, verbose_name=_("Code Type Salle"))
    libelle = models.CharField(max_length=100, verbose_name=_("Libellé"))

    class Meta:
        verbose_name = _("Type de Salle")
        verbose_name_plural = _("Types de Salle")
        ordering = ['code']

    def __str__(self):
        return f"{self.code} - {self.libelle}"


class Salle(models.Model):
    """Salle physique ou virtuelle de l'établissement."""
    etablissement = models.ForeignKey(
        Etablissement, on_delete=models.CASCADE, null=True, blank=True,
        related_name='salles', verbose_name=_("Établissement"),
    )
    nom = models.CharField(max_length=50, unique=True, verbose_name=_("Nom / Numéro Salle"))
    type_salle = models.ForeignKey(TypeSalle, on_delete=models.PROTECT, related_name='salles', verbose_name=_("Type de Salle"))
    capacite = models.PositiveIntegerField(default=30, verbose_name=_("Capacité"))
    actif = models.BooleanField(default=True, verbose_name=_("Actif"))

    class Meta:
        verbose_name = _("Salle")
        verbose_name_plural = _("Salles")
        ordering = ['nom']

    def __str__(self):
        return f"{self.nom} ({self.type_salle.code}, cap. {self.capacite})"

    @property
    def est_virtuelle(self) -> bool:
        return self.type_salle.code == 'TEAM'


# ─── 4. Modules ────────────────────────────────────────────────────────────────
class Module(models.Model):
    """Module de formation (M101, EGTS101, etc.)."""
    etablissement = models.ForeignKey(
        Etablissement, on_delete=models.CASCADE, null=True, blank=True,
        related_name='modules', verbose_name=_("Établissement"),
    )
    TYPE_TECHNIQUE = 'technique'
    TYPE_GENERAL = 'general'

    TYPE_CHOICES = [
        (TYPE_TECHNIQUE, 'Technique (Métier)'),
        (TYPE_GENERAL, 'Général (Soft Skills / Langues)'),
    ]

    code = models.CharField(max_length=30, unique=True, verbose_name=_("Code Module"))
    intitule = models.CharField(max_length=150, verbose_name=_("Intitulé"))
    type_module = models.CharField(max_length=20, choices=TYPE_CHOICES, default=TYPE_TECHNIQUE, verbose_name=_("Type de Module"))
    regional = models.BooleanField(default=False, verbose_name=_("Épreuve régionale (EFM)"))
    efm_fin_module = models.BooleanField(
        default=True,
        verbose_name=_("Examen de fin de module (EFM)"),
        help_text=_("La dernière séance du module est marquée « EFM » dans "
                    "l'emploi du temps afin que les stagiaires la repèrent."),
    )
    date_efm = models.DateField(
        null=True,
        blank=True,
        verbose_name=_("Date de l'EFM"),
        help_text=_("Date prévue de l'examen de fin de module. Le moteur "
                    "répartit les heures restantes pour terminer le module "
                    "avant cette date et place l'EFM ce jour-là."),
    )
    seances_2_5_autorisees = models.BooleanField(
        default=True,
        verbose_name=_("Autoriser les séances de 2,5 h"),
        help_text=_("Les séances de 2,5 h sont autorisées par défaut. "
                    "Décochez cette case pour planifier le module uniquement en blocs de 5 h."),
    )
    heures_hebdomadaires = models.FloatField(
        default=5.0,
        verbose_name=_("Heures par semaine (par groupe)"),
        help_text=_("Volume horaire hebdomadaire planifié pour ce module, pour chaque groupe."),
    )
    prerequis = models.ManyToManyField(
        'self',
        symmetrical=False,
        blank=True,
        related_name='debloque',
        verbose_name=_("Modules prérequis"),
        help_text=_("Modules qui doivent être terminés avant de commencer "
                    "celui-ci. Le moteur respecte cet ordre par groupe."),
    )
    types_salles_compatibles = models.ManyToManyField(
        TypeSalle,
        blank=True,
        related_name='modules_compatibles',
        verbose_name=_("Types de salles compatibles"),
    )

    class Meta:
        verbose_name = _("Module")
        verbose_name_plural = _("Modules")
        ordering = ['code']

    @property
    def est_technique_m10(self) -> bool:
        return (self.code or '').upper().startswith('M10')

    @property
    def peut_avoir_seance_2_5(self) -> bool:
        """Une séance isolée de 2,5 h est possible si le module l'autorise."""
        return bool(self.seances_2_5_autorisees)

    def __str__(self):
        return f"{self.code} - {self.intitule} ({self.get_type_module_display()})"


# ─── 5. Année Scolaire, Semestre & Semaine ─────────────────────────────────────
class AnneeScolaire(models.Model):
    etablissement = models.ForeignKey(
        Etablissement, on_delete=models.CASCADE, null=True, blank=True,
        related_name='annees_scolaires', verbose_name=_("Établissement"),
    )
    libelle = models.CharField(max_length=20, unique=True, verbose_name=_("Libellé (ex: 2025/2026)"))
    date_debut = models.DateField(verbose_name=_("Date de début"))
    date_fin = models.DateField(verbose_name=_("Date de fin"))
    active = models.BooleanField(default=True, verbose_name=_("Année en cours"))

    class Meta:
        verbose_name = _("Année Scolaire")
        verbose_name_plural = _("Années Scolaires")
        ordering = ['-date_debut']

    def __str__(self):
        return self.libelle


class Semestre(models.Model):
    annee_scolaire = models.ForeignKey(AnneeScolaire, on_delete=models.CASCADE, related_name='semestres')
    numero = models.PositiveSmallIntegerField(default=1, verbose_name=_("Semestre (1 ou 2)"))
    date_debut = models.DateField(null=True, blank=True)
    date_fin = models.DateField(null=True, blank=True)

    class Meta:
        verbose_name = _("Semestre")
        verbose_name_plural = _("Semestres")
        constraints = [
            models.UniqueConstraint(fields=['annee_scolaire', 'numero'], name='unique_semestre_par_annee')
        ]
        ordering = ['annee_scolaire', 'numero']

    def __str__(self):
        return f"S{self.numero} ({self.annee_scolaire.libelle})"


class Semaine(models.Model):
    """Semaine du calendrier pédagogique (S1 à S36)."""
    annee_scolaire = models.ForeignKey(AnneeScolaire, on_delete=models.CASCADE, related_name='semaines')
    semestre = models.ForeignKey(Semestre, on_delete=models.SET_NULL, null=True, blank=True, related_name='semaines')
    numero = models.PositiveIntegerField(verbose_name=_("Numéro Semaine"))
    date_debut = models.DateField(null=True, blank=True, verbose_name=_("Date début"))
    date_fin = models.DateField(null=True, blank=True, verbose_name=_("Date fin"))
    active = models.BooleanField(default=True, verbose_name=_("Active"))

    class Meta:
        verbose_name = _("Semaine Pédagogique")
        verbose_name_plural = _("Semaines Pédagogiques")
        constraints = [
            models.UniqueConstraint(fields=['annee_scolaire', 'numero'], name='unique_semaine_par_annee')
        ]
        ordering = ['numero']

    def __str__(self):
        return f"Semaine {self.numero} ({self.annee_scolaire.libelle})"


# ─── 6. Professeur (Formateur) ────────────────────────────────────────────────
class Professeur(models.Model):
    """Formateur de l'établissement."""
    etablissement = models.ForeignKey(
        Etablissement, on_delete=models.CASCADE, null=True, blank=True,
        related_name='professeurs', verbose_name=_("Établissement"),
    )
    STATUT_PERMANENT = 'permanent'
    STATUT_VACATAIRE = 'vacataire'

    STATUT_CHOICES = [
        (STATUT_PERMANENT, 'Permanent'),
        (STATUT_VACATAIRE, 'Vacataire'),
    ]

    matricule = models.CharField(max_length=30, unique=True, verbose_name=_("Matricule"))
    nom_complet = models.CharField(max_length=120, verbose_name=_("Nom Complet"))
    utilisateur = models.OneToOneField(
        Utilisateur,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='professeur',
        verbose_name=_("Compte Utilisateur lié"),
    )
    email = models.EmailField(blank=True, default='', verbose_name=_("Email"))
    telephone = models.CharField(max_length=20, blank=True, default='', verbose_name=_("Téléphone"))
    statut = models.CharField(max_length=20, choices=STATUT_CHOICES, default=STATUT_PERMANENT, verbose_name=_("Statut"))
    heures_max_semaine = models.DecimalField(max_digits=4, decimal_places=1, default=30.0, verbose_name=_("Heures Max / Semaine"))
    taux_presence = models.FloatField(default=1.0, verbose_name=_("Taux de présence (0 à 1)"))
    salle_preferee = models.ForeignKey(
        Salle,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='professeurs_preferes',
        verbose_name=_("Salle préférée (générale)"),
    )
    salle_preferee_matin = models.ForeignKey(
        Salle,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='professeurs_preferes_matin',
        verbose_name=_("Salle préférée (Matin / AM)"),
    )
    salle_preferee_apm = models.ForeignKey(
        Salle,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='professeurs_preferes_apm',
        verbose_name=_("Salle préférée (Après-midi / PM)"),
    )
    actif = models.BooleanField(default=True, verbose_name=_("Actif"))
    modules = models.ManyToManyField(
        'Module',
        blank=True,
        related_name='professeurs',
        verbose_name=_("Modules enseignés"),
        help_text=_("Modules que ce formateur peut enseigner."),
    )

    class Meta:
        verbose_name = _("Professeur / Formateur")
        verbose_name_plural = _("Professeurs / Formateurs")
        ordering = ['nom_complet']

    def __str__(self):
        return f"{self.nom_complet} ({self.matricule} - {self.get_statut_display()})"

    def salle_preferee_pour_creneau(self, creneau):
        """Retourne la salle préférée du formateur selon la période (AM/PM)."""
        if creneau is not None and getattr(creneau, 'periode', None) == 'apm':
            return self.salle_preferee_apm or self.salle_preferee
        return self.salle_preferee_matin or self.salle_preferee


# ─── 7. Créneaux Horaires ─────────────────────────────────────────────────────
class Creneau(models.Model):
    """
    Créneau horaire type d'une journée OFPPT:
    - Jour: 1=Lundi, 2=Mardi, 3=Mercredi, 4=Jeudi, 5=Vendredi, 6=Samedi
    - Séance: 1 (08h30-11h00), 2 (11h00-13h30), 3 (13h30-16h00), 4 (16h00-18h30)
    - Durée: 2.5h
    """
    JOUR_LUNDI = 1
    JOUR_MARDI = 2
    JOUR_MERCREDI = 3
    JOUR_JEUDI = 4
    JOUR_VENDREDI = 5
    JOUR_SAMEDI = 6

    JOUR_CHOICES = [
        (JOUR_LUNDI, 'Lundi'),
        (JOUR_MARDI, 'Mardi'),
        (JOUR_MERCREDI, 'Mercredi'),
        (JOUR_JEUDI, 'Jeudi'),
        (JOUR_VENDREDI, 'Vendredi'),
        (JOUR_SAMEDI, 'Samedi'),
    ]

    jour = models.PositiveSmallIntegerField(choices=JOUR_CHOICES, verbose_name=_("Jour de la semaine (1 à 6)"))
    numero_seance = models.PositiveSmallIntegerField(verbose_name=_("Numéro de séance (1 à 4)"))
    heure_debut = models.TimeField(verbose_name=_("Heure de début"))
    heure_fin = models.TimeField(verbose_name=_("Heure de fin"))
    duree_h = models.DecimalField(max_digits=3, decimal_places=1, default=2.5, verbose_name=_("Durée en heures"))

    class Meta:
        verbose_name = _("Créneau Horaire")
        verbose_name_plural = _("Créneaux Horaires")
        constraints = [
            models.UniqueConstraint(fields=['jour', 'numero_seance'], name='unique_jour_numero_seance')
        ]
        ordering = ['jour', 'numero_seance']

    def __str__(self):
        return f"{self.get_jour_display()} S{self.numero_seance} ({self.heure_debut.strftime('%H:%M')}-{self.heure_fin.strftime('%H:%M')})"

    @property
    def periode(self) -> str:
        """'matin' (S1, S2) ou 'apm' (S3, S4)."""
        return 'matin' if self.numero_seance in (1, 2) else 'apm'


# ─── 8. Disponibilités (historique) & Emploi Fixe / Contrats Formateurs ───────
class Disponibilite(models.Model):
    """Disponibilité historique d'un formateur (conservée en lecture seule / migration).

    Décision métier : la planification utilise désormais ``EmploiFormateur``
    défini par l'administration selon ``ContratFormateur``.
    """
    ETAT_DISPONIBLE = 'disponible'
    ETAT_BLOQUE = 'bloque'
    ETAT_PREFERE = 'prefere'

    ETAT_CHOICES = [
        (ETAT_DISPONIBLE, 'Disponible'),
        (ETAT_BLOQUE, 'Bloqué / Indisponible'),
        (ETAT_PREFERE, 'Préféré / Souhaité'),
    ]

    professeur = models.ForeignKey(Professeur, on_delete=models.CASCADE, related_name='disponibilites')
    creneau = models.ForeignKey(Creneau, on_delete=models.CASCADE, related_name='disponibilites')
    etat = models.CharField(max_length=20, choices=ETAT_CHOICES, default=ETAT_DISPONIBLE)

    class Meta:
        verbose_name = _("Disponibilité Formateur (historique)")
        verbose_name_plural = _("Disponibilités Formateurs (historique)")
        constraints = [
            models.UniqueConstraint(fields=['professeur', 'creneau'], name='unique_professeur_creneau')
        ]

    def __str__(self):
        return f"{self.professeur.nom_complet} @ {self.creneau} : {self.get_etat_display()}"


class ContratFormateur(models.Model):
    """Contrat signé d'un formateur : source de vérité pour ses dates et son volume horaire."""
    STATUT_ACTIF = 'actif'
    STATUT_EXPIRE = 'expire'
    STATUT_SUSPENDU = 'suspendu'

    STATUT_CHOICES = [
        (STATUT_ACTIF, 'Actif'),
        (STATUT_EXPIRE, 'Expiré'),
        (STATUT_SUSPENDU, 'Suspendu'),
    ]

    professeur = models.ForeignKey(
        Professeur,
        on_delete=models.CASCADE,
        related_name='contrats',
        verbose_name=_("Formateur"),
    )
    etablissement = models.ForeignKey(
        Etablissement,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='contrats_formateurs',
        verbose_name=_("Établissement"),
    )
    reference = models.CharField(max_length=60, unique=True, verbose_name=_("Référence du contrat"))
    date_debut = models.DateField(verbose_name=_("Date de début"))
    date_fin = models.DateField(verbose_name=_("Date de fin"))
    volume_horaire_hebdo = models.DecimalField(
        max_digits=4,
        decimal_places=1,
        default=30.0,
        verbose_name=_("Volume horaire hebdomadaire contractuel (h)"),
    )
    statut = models.CharField(
        max_length=20,
        choices=STATUT_CHOICES,
        default=STATUT_ACTIF,
        verbose_name=_("Statut"),
    )
    notes = models.TextField(blank=True, default='', verbose_name=_("Notes / Observations"))
    date_creation = models.DateTimeField(auto_now_add=True, verbose_name=_("Date de création"))
    date_modification = models.DateTimeField(auto_now=True, verbose_name=_("Dernière modification"))

    class Meta:
        verbose_name = _("Contrat Formateur")
        verbose_name_plural = _("Contrats Formateurs")
        ordering = ['-date_debut', 'reference']

    def __str__(self):
        return f"{self.reference} — {self.professeur.nom_complet} ({self.get_statut_display()})"

    def clean(self):
        super().clean()
        if not self.professeur_id:
            raise ValidationError("Un formateur est requis pour un contrat.")
        if not (self.reference or '').strip():
            raise ValidationError("La référence du contrat est obligatoire.")
        if not self.date_debut or not self.date_fin:
            raise ValidationError("Les dates de début et de fin du contrat sont obligatoires.")
        if self.date_fin < self.date_debut:
            raise ValidationError("La date de fin du contrat doit être postérieure à la date de début.")
        vol = float(self.volume_horaire_hebdo or 0)
        if vol <= 0 or vol > 60:
            raise ValidationError("Le volume horaire hebdomadaire contractuel doit être compris entre 0,5 et 60 h.")

    def save(self, *args, **kwargs):
        if not self.etablissement_id and self.professeur_id:
            self.etablissement_id = self.professeur.etablissement_id
        super().save(*args, **kwargs)

    def est_valide_pour_semaine(self, semaine=None):
        """Retourne ``(True, '')`` si le contrat est actif et couvre la semaine, sinon ``(False, motif)``."""
        if self.statut == self.STATUT_SUSPENDU:
            return False, f"Contrat {self.reference} suspendu"
        if self.statut == self.STATUT_EXPIRE:
            return False, f"Contrat {self.reference} expiré"
        if semaine is not None and semaine.date_debut:
            s_deb = semaine.date_debut
            s_fin = semaine.date_fin or semaine.date_debut
            if self.date_fin < s_deb:
                return False, f"Contrat {self.reference} expiré le {self.date_fin.isoformat()}"
            if self.date_debut > s_fin:
                return False, f"Contrat {self.reference} non encore démarré (début le {self.date_debut.isoformat()})"
        return True, ""


class EmploiFormateur(models.Model):
    """Emploi fixe d'un formateur défini par l'administration selon son contrat.

    Donnée d'entrée DURE du solveur CP-SAT :
    - ``disponible`` : créneau ouvert pour la génération ;
    - ``cours`` : le formateur est déjà mobilisé sur ce créneau (occupation fixe) ;
    - ``indisponible`` : congé, formation, réunion ou autre établissement (interdit).
    """
    TYPE_COURS = 'cours'
    TYPE_DISPONIBLE = 'disponible'
    TYPE_INDISPONIBLE = 'indisponible'

    TYPE_CHOICES = [
        (TYPE_COURS, 'Cours fixe'),
        (TYPE_DISPONIBLE, 'Disponible'),
        (TYPE_INDISPONIBLE, 'Indisponible'),
    ]

    professeur = models.ForeignKey(
        Professeur,
        on_delete=models.CASCADE,
        related_name='emplois_fixes',
        verbose_name=_("Formateur"),
    )
    contrat = models.ForeignKey(
        ContratFormateur,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='emplois',
        verbose_name=_("Contrat associé"),
    )
    creneau = models.ForeignKey(
        Creneau,
        on_delete=models.CASCADE,
        related_name='emplois_formateurs',
        verbose_name=_("Créneau horaire"),
    )
    type = models.CharField(
        max_length=20,
        choices=TYPE_CHOICES,
        default=TYPE_DISPONIBLE,
        verbose_name=_("Type de créneau"),
    )
    libelle = models.CharField(
        max_length=200,
        blank=True,
        default='',
        verbose_name=_("Libellé / Motif"),
    )
    date_debut = models.DateField(verbose_name=_("Date de début"))
    date_fin = models.DateField(verbose_name=_("Date de fin"))
    actif = models.BooleanField(default=True, verbose_name=_("Actif"))
    cree_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='emplois_formateurs_crees',
        verbose_name=_("Configuré par"),
    )
    date_creation = models.DateTimeField(auto_now_add=True, verbose_name=_("Date de création"))
    date_modification = models.DateTimeField(auto_now=True, verbose_name=_("Dernière modification"))

    class Meta:
        verbose_name = _("Emploi Fixe Formateur")
        verbose_name_plural = _("Emplois Fixes Formateurs")
        ordering = ['professeur__nom_complet', 'date_debut', 'creneau__jour', 'creneau__numero_seance']
        constraints = [
            models.UniqueConstraint(
                fields=['professeur', 'creneau', 'date_debut', 'date_fin'],
                condition=models.Q(actif=True),
                name='unique_emploi_prof_creneau_periode_active',
            )
        ]

    @property
    def motif(self) -> str:
        return self.libelle

    def __str__(self):
        return f"{self.professeur.nom_complet} @ {self.creneau} [{self.type}] ({self.date_debut} -> {self.date_fin})"

    def clean(self):
        super().clean()
        if not self.professeur_id:
            raise ValidationError("Un formateur est requis pour l'emploi fixe.")
        if not self.creneau_id:
            raise ValidationError("Un créneau horaire est requis pour l'emploi fixe.")
        if not self.date_debut or not self.date_fin:
            raise ValidationError("Les dates de début et de fin sont obligatoires.")
        if self.date_fin < self.date_debut:
            raise ValidationError("La date de fin doit être postérieure ou égale à la date de début.")
        if self.type not in (self.TYPE_COURS, self.TYPE_DISPONIBLE, self.TYPE_INDISPONIBLE):
            raise ValidationError("Type de créneau invalide (attendu : cours, disponible ou indisponible).")

        if self.contrat_id:
            if self.contrat.professeur_id != self.professeur_id:
                raise ValidationError("Le contrat sélectionné n'appartient pas à ce formateur.")
            if self.actif and self.contrat.statut != ContratFormateur.STATUT_ACTIF:
                raise ValidationError(
                    f"Le contrat {self.contrat.reference} n'est pas actif ({self.contrat.get_statut_display()})."
                )
            if self.date_debut < self.contrat.date_debut or self.date_fin > self.contrat.date_fin:
                raise ValidationError(
                    f"La période ({self.date_debut} → {self.date_fin}) dépasse les dates du contrat "
                    f"{self.contrat.reference} ({self.contrat.date_debut} → {self.contrat.date_fin})."
                )

        if self.actif:
            chevauche = EmploiFormateur.objects.filter(
                professeur_id=self.professeur_id,
                creneau_id=self.creneau_id,
                actif=True,
                date_debut__lte=self.date_fin,
                date_fin__gte=self.date_debut,
            )
            if self.pk:
                chevauche = chevauche.exclude(pk=self.pk)
            if chevauche.exists():
                raise ValidationError(
                    "Un créneau actif existe déjà pour ce formateur sur une période qui se chevauche."
                )


# ─── 8 bis. Demandes de modification de profil ────────────────────────────────
class DemandeModificationProfil(models.Model):
    """Demande de modification de la fiche formateur, validée par l'administration."""
    STATUT_EN_ATTENTE = 'en_attente'
    STATUT_APPROUVEE = 'approuvee'
    STATUT_REFUSEE = 'refusee'

    STATUT_CHOICES = [
        (STATUT_EN_ATTENTE, 'En attente'),
        (STATUT_APPROUVEE, 'Approuvée'),
        (STATUT_REFUSEE, 'Refusée'),
    ]

    professeur = models.ForeignKey(
        Professeur,
        on_delete=models.CASCADE,
        related_name='demandes_profil',
        verbose_name=_("Formateur"),
    )
    donnees = models.JSONField(default=dict, verbose_name=_("Modifications demandées"))
    donnees_avant = models.JSONField(default=dict, verbose_name=_("Valeurs avant demande"))
    statut = models.CharField(max_length=20, choices=STATUT_CHOICES, default=STATUT_EN_ATTENTE, verbose_name=_("Statut"))
    commentaire_formateur = models.TextField(blank=True, default='', verbose_name=_("Commentaire du formateur"))
    commentaire_admin = models.TextField(blank=True, default='', verbose_name=_("Commentaire de l'administration"))
    date_demande = models.DateTimeField(auto_now_add=True, verbose_name=_("Date de la demande"))
    date_traitement = models.DateTimeField(null=True, blank=True, verbose_name=_("Date de traitement"))
    traite_par = models.ForeignKey(
        Utilisateur,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='demandes_profil_traitees',
        verbose_name=_("Traitée par"),
    )

    class Meta:
        verbose_name = _("Demande de modification de profil")
        verbose_name_plural = _("Demandes de modification de profil")
        ordering = ['-date_demande']

    def __str__(self):
        return f"{self.professeur.nom_complet} — {self.get_statut_display()}"


# ─── 8 ter. Demandes d'Abonnement Établissements (SaaS) ──────────────────────
class DemandeAbonnement(models.Model):
    """
    Demande d'adhésion / abonnement soumise par un établissement depuis la page d'accueil.
    Revue, approuvée ou refusée par le Super Administrateur.
    """
    STATUT_EN_ATTENTE = 'en_attente'
    STATUT_APPROUVEE = 'approuvee'
    STATUT_REFUSEE = 'refusee'

    STATUT_CHOICES = [
        (STATUT_EN_ATTENTE, 'En attente'),
        (STATUT_APPROUVEE, 'Approuvée'),
        (STATUT_REFUSEE, 'Refusée'),
    ]

    nom_etablissement = models.CharField(max_length=150, verbose_name=_("Nom de l'établissement"))
    ville = models.CharField(max_length=100, verbose_name=_("Ville"))
    nom_contact = models.CharField(max_length=100, verbose_name=_("Nom du responsable / contact"))
    role_contact = models.CharField(max_length=100, blank=True, default='', verbose_name=_("Fonction / Rôle"))
    email = models.EmailField(verbose_name=_("Email"))
    telephone = models.CharField(max_length=30, blank=True, default='', verbose_name=_("Téléphone"))
    message = models.TextField(blank=True, default='', verbose_name=_("Message / Besoins spécifiques"))
    statut = models.CharField(max_length=20, choices=STATUT_CHOICES, default=STATUT_EN_ATTENTE, verbose_name=_("Statut"))
    date_demande = models.DateTimeField(auto_now_add=True, verbose_name=_("Date de la demande"))
    date_traitement = models.DateTimeField(null=True, blank=True, verbose_name=_("Date de traitement"))
    etablissement_cree = models.ForeignKey(
        'Etablissement',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='demandes_abonnement',
        verbose_name=_("Établissement rattaché / créé"),
    )
    notes_admin = models.TextField(blank=True, default='', verbose_name=_("Notes internes super admin"))

    class Meta:
        verbose_name = _("Demande d'abonnement")
        verbose_name_plural = _("Demandes d'abonnement")
        ordering = ['-date_demande']

    def __str__(self):
        return f"{self.nom_etablissement} ({self.ville}) — {self.get_statut_display()}"


# ─── 9. Unités d'Enseignement & Volumes Horaires ──────────────────────────────
class UniteEnseignement(models.Model):
    """
    Unité d'enseignement liant un Module, une Année Scolaire, des Groupes et Formateurs.
    Peut comporter un code_fusion (ex: 2 groupes fusionnés pour 1 séance commune).
    """
    module = models.ForeignKey(Module, on_delete=models.CASCADE, related_name='unites')
    annee_scolaire = models.ForeignKey(AnneeScolaire, on_delete=models.CASCADE, related_name='unites')
    semestre = models.ForeignKey(Semestre, on_delete=models.SET_NULL, null=True, blank=True, related_name='unites')
    code_fusion = models.CharField(max_length=60, null=True, blank=True, db_index=True, verbose_name=_("Code Fusion (Groupes)"))

    class Meta:
        verbose_name = _("Unité d'Enseignement")
        verbose_name_plural = _("Unités d'Enseignement")

    def __str__(self):
        fusion_tag = f" [Fusion: {self.code_fusion}]" if self.code_fusion else ""
        return f"UE: {self.module.code} - {self.annee_scolaire.libelle}{fusion_tag}"


class UniteGroupe(models.Model):
    """Liaison entre une Unité d'Enseignement et un Groupe."""
    unite = models.ForeignKey(UniteEnseignement, on_delete=models.CASCADE, related_name='unite_groupes')
    groupe = models.ForeignKey(Groupe, on_delete=models.CASCADE, related_name='groupe_unites')

    class Meta:
        verbose_name = _("Liaison Unité-Groupe")
        verbose_name_plural = _("Liaisons Unité-Groupe")
        constraints = [
            models.UniqueConstraint(fields=['unite', 'groupe'], name='unique_unite_groupe')
        ]

    def __str__(self):
        return f"{self.unite} <-> {self.groupe.code}"


class VolumeHoraire(models.Model):
    """Volume horaire prescrit et réalisé pour une unité d'enseignement."""
    unite = models.OneToOneField(UniteEnseignement, on_delete=models.CASCADE, related_name='volume_horaire')
    h_total = models.FloatField(default=0.0, verbose_name=_("Total heures prescrites"))
    h_presentiel = models.FloatField(default=0.0, verbose_name=_("Heures en présentiel"))
    h_synchrone = models.FloatField(default=0.0, verbose_name=_("Heures synchrones à distance (TEAM)"))
    h_asynchrone = models.FloatField(default=0.0, verbose_name=_("Heures asynchrones"))
    heures_effectuees = models.FloatField(default=0.0, verbose_name=_("Heures déjà effectuées"))

    class Meta:
        verbose_name = _("Volume Horaire")
        verbose_name_plural = _("Volumes Horaires")

    def __str__(self):
        return f"{self.unite}: {self.heures_effectuees}/{self.h_presentiel}h présentiel"

    @property
    def heures_restantes(self) -> float:
        return max(0.0, float(self.h_presentiel) - float(self.heures_effectuees))


class UniteProfesseur(models.Model):
    """Affectation des formateurs à l'unité d'enseignement."""
    MODE_CHOICES = [
        ('presentiel', 'Présentiel'),
        ('distance', 'À distance'),
    ]

    unite = models.ForeignKey(UniteEnseignement, on_delete=models.CASCADE, related_name='unite_professeurs')
    professeur = models.ForeignKey(Professeur, on_delete=models.CASCADE, related_name='professeur_unites')
    mode = models.CharField(max_length=20, choices=MODE_CHOICES, default='presentiel')

    class Meta:
        verbose_name = _("Affectation Formateur UE")
        verbose_name_plural = _("Affectations Formateur UE")
        constraints = [
            models.UniqueConstraint(fields=['unite', 'professeur', 'mode'], name='unique_unite_professeur_mode')
        ]

    def __str__(self):
        return f"{self.professeur.nom_complet} -> {self.unite} ({self.mode})"


class AffectationEnseignement(models.Model):
    """Besoin d'enseignement pour un couple (module, groupe).

    Un besoin existe même lorsqu'aucun formateur n'est encore désigné : il peut
    être « à pourvoir » ou correspondre à un vacataire resté à recruter. Dès
    qu'un formateur est nommé, le besoin devient « affecté ». Le solveur utilise
    ces lignes pour savoir qui peut assurer le module auprès du groupe ; sans
    formateur, les séances sont tout de même planifiées.

    Plusieurs formateurs peuvent co-enseigner un même couple, mais un seul
    besoin ouvert (sans formateur) est autorisé par couple.
    """
    STATUT_AFFECTE = 'affecte'
    STATUT_A_POURVOIR = 'a_pourvoir'
    STATUT_VACATAIRE = 'vacataire_a_recruter'

    STATUT_CHOICES = [
        (STATUT_AFFECTE, 'Formateur affecté'),
        (STATUT_A_POURVOIR, 'Poste à pourvoir'),
        (STATUT_VACATAIRE, 'Vacataire à recruter'),
    ]

    STATUTS_SANS_FORMATEUR = (STATUT_A_POURVOIR, STATUT_VACATAIRE)

    professeur = models.ForeignKey(
        Professeur,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='affectations_enseignement',
        verbose_name=_("Formateur"),
    )
    module = models.ForeignKey(
        Module,
        on_delete=models.CASCADE,
        related_name='affectations_enseignement',
        verbose_name=_("Module"),
    )
    groupe = models.ForeignKey(
        Groupe,
        on_delete=models.CASCADE,
        related_name='affectations_enseignement',
        verbose_name=_("Groupe"),
    )
    statut = models.CharField(
        max_length=30,
        choices=STATUT_CHOICES,
        default=STATUT_A_POURVOIR,
        verbose_name=_("Statut du besoin"),
    )
    notes = models.CharField(
        max_length=255,
        blank=True,
        default='',
        verbose_name=_("Notes / commentaire"),
    )
    date_modification = models.DateTimeField(auto_now=True, verbose_name=_("Dernière modification"))

    class Meta:
        verbose_name = _("Besoin d'enseignement (module / groupe)")
        verbose_name_plural = _("Besoins d'enseignement (module / groupe)")
        ordering = ['groupe__code', 'module__code']
        constraints = [
            models.UniqueConstraint(
                fields=['professeur', 'module', 'groupe'],
                condition=models.Q(professeur__isnull=False),
                name='unique_professeur_module_groupe',
            ),
            models.UniqueConstraint(
                fields=['module', 'groupe'],
                condition=models.Q(professeur__isnull=True),
                name='unique_besoin_ouvert_module_groupe',
            ),
        ]

    def __str__(self):
        if self.professeur_id:
            return f"{self.professeur.nom_complet} -> {self.module.code} / {self.groupe.code}"
        return f"À pourvoir : {self.module.code} / {self.groupe.code} ({self.get_statut_display()})"

    @property
    def est_pourvu(self) -> bool:
        return self.professeur_id is not None

    def save(self, *args, **kwargs):
        # Le statut découle de la présence effective d'un formateur.
        if self.professeur_id:
            self.statut = self.STATUT_AFFECTE
        elif self.statut not in self.STATUTS_SANS_FORMATEUR:
            self.statut = self.STATUT_A_POURVOIR
        super().save(*args, **kwargs)


class Indisponibilite(models.Model):
    """Jour / semaine / periode libre pour un groupe ou un formateur."""

    TYPE_CIBLE_GROUPE = 'groupe'
    TYPE_CIBLE_PROFESSEUR = 'professeur'
    TYPE_CIBLE_TOUS = 'tous'

    TYPE_CIBLE_CHOICES = [
        (TYPE_CIBLE_GROUPE, 'Groupe'),
        (TYPE_CIBLE_PROFESSEUR, 'Formateur'),
        (TYPE_CIBLE_TOUS, 'Tous les groupes'),
    ]

    TYPE_PERIODE_JOUR = 'jour'
    TYPE_PERIODE_SEMAINE = 'semaine'
    TYPE_PERIODE_PERIODE = 'periode'

    TYPE_PERIODE_CHOICES = [
        (TYPE_PERIODE_JOUR, 'Jour'),
        (TYPE_PERIODE_SEMAINE, 'Semaine'),
        (TYPE_PERIODE_PERIODE, 'Periode'),
    ]

    type_cible = models.CharField(
        max_length=20, choices=TYPE_CIBLE_CHOICES, default=TYPE_CIBLE_GROUPE,
        verbose_name=_("Cible"),
    )
    groupe = models.ForeignKey(
        Groupe, on_delete=models.CASCADE, null=True, blank=True,
        related_name='indisponibilites', verbose_name=_("Groupe"),
    )
    professeur = models.ForeignKey(
        Professeur, on_delete=models.CASCADE, null=True, blank=True,
        related_name='indisponibilites', verbose_name=_("Formateur"),
    )
    type_periode = models.CharField(
        max_length=20, choices=TYPE_PERIODE_CHOICES, default=TYPE_PERIODE_JOUR,
        verbose_name=_("Type de periode"),
    )
    semaine = models.ForeignKey(
        Semaine, on_delete=models.CASCADE, null=True, blank=True,
        related_name='indisponibilites', verbose_name=_("Semaine"),
    )
    jour = models.PositiveSmallIntegerField(
        null=True, blank=True, verbose_name=_("Jour (1=Lundi a 6=Samedi)"),
    )
    date_debut = models.DateField(null=True, blank=True, verbose_name=_("Date de debut"))
    date_fin = models.DateField(null=True, blank=True, verbose_name=_("Date de fin"))
    motif = models.CharField(max_length=200, blank=True, default='', verbose_name=_("Motif"))
    actif = models.BooleanField(default=True, verbose_name=_("Actif"))
    date_creation = models.DateTimeField(auto_now_add=True, verbose_name=_("Date de creation"))

    class Meta:
        verbose_name = _("Indisponibilite")
        verbose_name_plural = _("Indisponibilites")
        ordering = ['-date_creation']

    def __str__(self):
        cible = self.groupe.code if self.groupe else (self.professeur.nom_complet if self.professeur else 'Tous')
        return f"{cible} - {self.get_type_periode_display()} ({self.motif or 'sans motif'})"

    def clean(self):
        super().clean()
        if self.type_cible == self.TYPE_CIBLE_GROUPE and not self.groupe:
            raise ValidationError("Un groupe est requis pour une indisponibilite de groupe.")
        if self.type_cible == self.TYPE_CIBLE_PROFESSEUR and not self.professeur:
            raise ValidationError("Un formateur est requis pour une indisponibilite de formateur.")
        if self.type_cible == self.TYPE_CIBLE_TOUS:
            self.groupe = None
            self.professeur = None
        if self.type_periode == self.TYPE_PERIODE_JOUR:
            if not self.semaine or not self.jour:
                raise ValidationError("Semaine et jour requis pour un jour libre.")
        elif self.type_periode == self.TYPE_PERIODE_SEMAINE:
            if not self.semaine:
                raise ValidationError("Semaine requise pour une semaine libre.")
        elif self.type_periode == self.TYPE_PERIODE_PERIODE:
            if not self.date_debut or not self.date_fin:
                raise ValidationError("Dates de debut et de fin requises pour une periode.")
            if self.date_fin < self.date_debut:
                raise ValidationError("La date de fin doit etre apres la date de debut.")


# ─── 10. Passages (Modules Généraux Intensifs) ─────────────────────────────────
class Passage(models.Model):
    """
    Suivi des modules généraux en passage continu (ex: cours intensif de 5h/semaine
    de la semaine X à la semaine Y).
    """
    unite = models.ForeignKey(UniteEnseignement, on_delete=models.CASCADE, related_name='passages')
    semaine_debut = models.PositiveIntegerField(verbose_name=_("Semaine Début"))
    semaine_fin = models.PositiveIntegerField(verbose_name=_("Semaine Fin"))
    intensite_h = models.FloatField(default=5.0, verbose_name=_("Intensité horaire par semaine (h)"))
    actif = models.BooleanField(default=True, verbose_name=_("Passage Actif"))

    class Meta:
        verbose_name = _("Passage Module Général")
        verbose_name_plural = _("Passages Modules Généraux")
        ordering = ['semaine_debut', 'semaine_fin']

    def __str__(self):
        return f"Passage {self.unite}: S{self.semaine_debut}->S{self.semaine_fin} ({self.intensite_h}h/sem)"


# ─── 11. Tâche de Génération & Journal ─────────────────────────────────────────
class TacheGeneration(models.Model):
    """Enregistre le statut et le diagnostic de l'exécution du solver CP-SAT."""
    STATUT_EN_ATTENTE = 'en_attente'
    STATUT_EN_COURS = 'en_cours'
    STATUT_TERMINEE = 'terminee'
    STATUT_ECHEC = 'echec'

    STATUT_CHOICES = [
        (STATUT_EN_ATTENTE, 'En attente'),
        (STATUT_EN_COURS, 'En cours d\'optimisation'),
        (STATUT_TERMINEE, 'Génération Terminée avec Succès'),
        (STATUT_ECHEC, 'Échec / Infaisable'),
    ]

    semaine = models.ForeignKey(Semaine, on_delete=models.CASCADE, related_name='taches_generation')
    semestre = models.ForeignKey(Semestre, on_delete=models.SET_NULL, null=True, blank=True)
    statut = models.CharField(max_length=20, choices=STATUT_CHOICES, default=STATUT_EN_ATTENTE)
    message = models.TextField(blank=True, verbose_name=_("Message / Diagnostic"))
    temps_resolution_ms = models.IntegerField(default=0, verbose_name=_("Temps de résolution (ms)"))
    score_penalite = models.IntegerField(default=0, verbose_name=_("Pénalité Objectif"))
    resume = models.JSONField(default=dict, blank=True, verbose_name=_("Résumé de génération"))
    cree_par = models.ForeignKey(Utilisateur, on_delete=models.SET_NULL, null=True, blank=True)
    date_debut = models.DateTimeField(auto_now_add=True)
    date_fin = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = _("Tâche de Génération")
        verbose_name_plural = _("Tâches de Génération")
        ordering = ['-date_debut']

    def __str__(self):
        return f"Tâche #{self.id} - Semaine {self.semaine.numero} [{self.get_statut_display()}]"


class Journal(models.Model):
    """Logs détaillés pour l'audit et le débogage de la génération."""
    NIVEAU_INFO = 'INFO'
    NIVEAU_WARNING = 'WARNING'
    NIVEAU_ERROR = 'ERROR'

    NIVEAU_CHOICES = [
        (NIVEAU_INFO, 'Information'),
        (NIVEAU_WARNING, 'Avertissement'),
        (NIVEAU_ERROR, 'Erreur'),
    ]

    tache = models.ForeignKey(TacheGeneration, on_delete=models.CASCADE, null=True, blank=True, related_name='journaux')
    niveau = models.CharField(max_length=10, choices=NIVEAU_CHOICES, default=NIVEAU_INFO)
    message = models.TextField()
    horodatage = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _("Journal de Génération")
        verbose_name_plural = _("Journaux de Génération")
        ordering = ['horodatage']

    def __str__(self):
        return f"[{self.niveau}] {self.horodatage.strftime('%H:%M:%S')} - {self.message[:60]}"


# ─── 12. Séances & Tables de Liaison ──────────────────────────────────────────
class Seance(models.Model):
    """
    Séance d'enseignement placée sur un créneau et une salle dans la semaine.
    Peut appartenir à un bloc de 5h (2 créneaux consécutifs).
    """
    MODE_PRESENTIEL = 'presentiel'
    MODE_DISTANCE = 'distance'

    MODE_CHOICES = [
        (MODE_PRESENTIEL, 'Présentiel'),
        (MODE_DISTANCE, 'À distance (TEAM)'),
    ]

    NATURE_BLOC = 'bloc'
    NATURE_SIMPLE = 'simple'
    NATURE_EXAMEN = 'examen'

    NATURE_CHOICES = [
        (NATURE_BLOC, 'Bloc de 5h'),
        (NATURE_SIMPLE, 'Séance Simple de 2.5h'),
        (NATURE_EXAMEN, 'Examen / EFM'),
    ]

    STATUT_BROUILLON = 'brouillon'
    STATUT_VALIDE = 'valide'

    STATUT_CHOICES = [
        (STATUT_BROUILLON, 'Brouillon'),
        (STATUT_VALIDE, 'Validé'),
    ]

    ORIGINE_AUTO = 'auto'
    ORIGINE_MANUELLE = 'manuelle'

    ORIGINE_CHOICES = [
        (ORIGINE_AUTO, 'Générée automatiquement'),
        (ORIGINE_MANUELLE, 'Placée manuellement'),
    ]

    unite = models.ForeignKey(UniteEnseignement, on_delete=models.CASCADE, related_name='seances')
    semaine = models.ForeignKey(Semaine, on_delete=models.CASCADE, related_name='seances')
    creneau = models.ForeignKey(Creneau, on_delete=models.PROTECT, related_name='seances')
    salle = models.ForeignKey(Salle, on_delete=models.SET_NULL, null=True, blank=True, related_name='seances')
    professeur = models.ForeignKey(Professeur, on_delete=models.SET_NULL, null=True, blank=True, related_name='seances_directes')
    mode = models.CharField(max_length=20, choices=MODE_CHOICES, default=MODE_PRESENTIEL)
    nature = models.CharField(max_length=20, choices=NATURE_CHOICES, default=NATURE_BLOC)
    bloc_no = models.PositiveIntegerField(null=True, blank=True, verbose_name=_("Identifiant du Bloc"))
    statut = models.CharField(max_length=20, choices=STATUT_CHOICES, default=STATUT_BROUILLON)
    origine = models.CharField(
        max_length=20,
        choices=ORIGINE_CHOICES,
        default=ORIGINE_AUTO,
        verbose_name=_("Origine"),
    )
    verrouillee = models.BooleanField(default=False, verbose_name=_("Verrouillée (non écrasable par régénération)"))
    tache = models.ForeignKey(TacheGeneration, on_delete=models.SET_NULL, null=True, blank=True, related_name='seances')
    date_creation = models.DateTimeField(auto_now_add=True)
    date_modification = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Séance")
        verbose_name_plural = _("Séances")
        ordering = ['semaine', 'creneau__jour', 'creneau__numero_seance']

    def save(self, *args, **kwargs):
        # Toute séance d'origine manuelle est obligatoirement verrouillée.
        if self.origine == self.ORIGINE_MANUELLE:
            self.verrouillee = True
        super().save(*args, **kwargs)

    def __str__(self):
        salle_str = self.salle.nom if self.salle else "Distanciel"
        return f"Séance #{self.id}: {self.unite.module.code} - {self.creneau} ({salle_str}) [{self.get_statut_display()}]"


class SeanceGroupe(models.Model):
    """
    Table de liaison Séance <-> Groupe recopiant semaine_id et creneau_id
    avec contrainte d'unicité stricte au niveau base de données.
    """
    seance = models.ForeignKey(Seance, on_delete=models.CASCADE, related_name='seance_groupes')
    groupe = models.ForeignKey(Groupe, on_delete=models.CASCADE, related_name='groupe_seances')
    semaine = models.ForeignKey(Semaine, on_delete=models.CASCADE)
    creneau = models.ForeignKey(Creneau, on_delete=models.CASCADE)

    class Meta:
        verbose_name = _("Liaison Séance-Groupe")
        verbose_name_plural = _("Liaisons Séance-Groupe")
        constraints = [
            models.UniqueConstraint(
                fields=['groupe', 'semaine', 'creneau'],
                name='unique_groupe_semaine_creneau',
            )
        ]

    def __str__(self):
        return f"G:{self.groupe.code} - S{self.semaine.numero} - {self.creneau}"


class SeanceProfesseur(models.Model):
    """
    Table de liaison Séance <-> Professeur recopiant semaine_id et creneau_id
    avec contrainte d'unicité stricte au niveau base de données.
    """
    seance = models.ForeignKey(Seance, on_delete=models.CASCADE, related_name='seance_professeurs')
    professeur = models.ForeignKey(Professeur, on_delete=models.CASCADE, related_name='professeur_seances')
    semaine = models.ForeignKey(Semaine, on_delete=models.CASCADE)
    creneau = models.ForeignKey(Creneau, on_delete=models.CASCADE)

    class Meta:
        verbose_name = _("Liaison Séance-Formateur")
        verbose_name_plural = _("Liaisons Séance-Formateur")
        constraints = [
            models.UniqueConstraint(
                fields=['professeur', 'semaine', 'creneau'],
                name='unique_professeur_semaine_creneau',
            )
        ]

    def __str__(self):
        return f"P:{self.professeur.nom_complet} - S{self.semaine.numero} - {self.creneau}"


# ─── 14. Sécurité, Journalisation & Support (SaaS Multi-Tenant) ───────────────
class AnnonceGlobale(models.Model):
    """Annonce ou alerte globale diffusée sur les tableaux de bord."""
    TYPE_INFO = 'info'
    TYPE_MAINTENANCE = 'maintenance'
    TYPE_MISE_A_JOUR = 'mise_a_jour'
    TYPE_URGENTE = 'urgente'

    TYPE_CHOICES = [
        (TYPE_INFO, 'Information'),
        (TYPE_MAINTENANCE, 'Maintenance programmée'),
        (TYPE_MISE_A_JOUR, 'Mise à jour disponible'),
        (TYPE_URGENTE, 'Alerte importante'),
    ]

    titre = models.CharField(max_length=200, verbose_name=_("Titre de l'annonce"))
    contenu = models.TextField(verbose_name=_("Contenu du message"))
    type_annonce = models.CharField(
        max_length=20, choices=TYPE_CHOICES, default=TYPE_INFO, verbose_name=_("Type d'annonce")
    )
    active = models.BooleanField(default=True, verbose_name=_("Diffuser l'annonce"))
    date_debut = models.DateTimeField(auto_now_add=True, verbose_name=_("Date de publication"))
    date_expiration = models.DateTimeField(null=True, blank=True, verbose_name=_("Date d'expiration"))
    auteur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, verbose_name=_("Auteur")
    )

    class Meta:
        verbose_name = _("Annonce globale")
        verbose_name_plural = _("Annonces globales")
        ordering = ['-date_debut']

    def __str__(self):
        return f"[{self.get_type_annonce_display()}] {self.titre}"


class HistoriqueConnexion(models.Model):
    """Historique et audit des tentatives de connexion avec détection d'intrusions."""
    identifiant = models.CharField(max_length=150, verbose_name=_("Identifiant tenté"))
    adresse_ip = models.CharField(max_length=45, default='127.0.0.1', verbose_name=_("Adresse IP"))
    user_agent = models.TextField(blank=True, default='', verbose_name=_("Navigateur / Appareil"))
    succes = models.BooleanField(default=True, verbose_name=_("Connexion réussie"))
    est_suspect = models.BooleanField(default=False, verbose_name=_("Tentative suspecte"))
    motif_suspect = models.CharField(max_length=200, blank=True, default='', verbose_name=_("Motif suspicion"))
    date_connexion = models.DateTimeField(auto_now_add=True, verbose_name=_("Date de tentative"))
    etablissement = models.ForeignKey(
        Etablissement, on_delete=models.SET_NULL, null=True, blank=True, related_name='connexions'
    )
    utilisateur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='connexions'
    )

    class Meta:
        verbose_name = _("Historique de connexion")
        verbose_name_plural = _("Historique des connexions")
        ordering = ['-date_connexion']

    def __str__(self):
        statut = "Succès" if self.succes else "Échec"
        return f"{self.identifiant} - {statut} ({self.date_connexion.strftime('%Y-%m-%d %H:%M')})"


class JournalActivite(models.Model):
    """Piste d'audit (Audit Trail) traçant toutes les opérations sensibles."""
    ACTION_CHOICES = [
        ('CONNEXION', 'Connexion'),
        ('DECONNEXION', 'Déconnexion'),
        ('CREATION', 'Création'),
        ('MODIFICATION', 'Modification'),
        ('SUPPRESSION', 'Suppression'),
        ('GENERATION', 'Génération Emploi du Temps'),
        ('VALIDATION', 'Validation Emploi'),
        ('MOT_DE_PASSE', 'Changement Mot de Passe'),
    ]

    action = models.CharField(max_length=30, choices=ACTION_CHOICES, verbose_name=_("Action"))
    entite = models.CharField(max_length=50, blank=True, default='', verbose_name=_("Entité concernée"))
    description = models.TextField(verbose_name=_("Description de l'activité"))
    adresse_ip = models.CharField(max_length=45, blank=True, default='127.0.0.1', verbose_name=_("Adresse IP"))
    date_action = models.DateTimeField(auto_now_add=True, verbose_name=_("Horodatage"))
    etablissement = models.ForeignKey(
        Etablissement, on_delete=models.SET_NULL, null=True, blank=True, related_name='activites'
    )
    utilisateur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='activites'
    )

    class Meta:
        verbose_name = _("Journal d'activité")
        verbose_name_plural = _("Journaux d'activités")
        ordering = ['-date_action']

    def __str__(self):
        return f"[{self.action}] {self.entite} par {self.utilisateur or 'Système'}"


class ActivityLog(models.Model):
    """
    Journal d'audit système (Audit Logs) conforme au cahier des charges de sécurité :
    user, action, description, ip_address, created_at, etablissement
    Exemple : ajout d'un professeur, suppression d'un groupe, modification d'un emploi du temps.
    """
    ACTION_CHOICES = [
        ('CONNEXION', 'Connexion'),
        ('DECONNEXION', 'Déconnexion'),
        ('CREATION', 'Création'),
        ('MODIFICATION', 'Modification'),
        ('SUPPRESSION', 'Suppression'),
        ('GENERATION', 'Génération Emploi du Temps'),
        ('VALIDATION', 'Validation Emploi'),
        ('MOT_DE_PASSE', 'Changement Mot de Passe'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='activity_logs', verbose_name=_("Utilisateur")
    )
    action = models.CharField(max_length=30, choices=ACTION_CHOICES, verbose_name=_("Action"))
    description = models.TextField(verbose_name=_("Description de l'opération"))
    ip_address = models.CharField(max_length=45, default='127.0.0.1', verbose_name=_("Adresse IP"))
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("Date et heure"))
    etablissement = models.ForeignKey(
        Etablissement, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='activity_logs', verbose_name=_("Établissement")
    )
    entite = models.CharField(max_length=50, blank=True, default='', verbose_name=_("Entité concernée"))

    class Meta:
        verbose_name = _("Journal d'Audit (ActivityLog)")
        verbose_name_plural = _("Journaux d'Audit (ActivityLogs)")
        ordering = ['-created_at']

    def __str__(self):
        user_name = self.user.username if self.user else "Système"
        return f"[{self.created_at.strftime('%Y-%m-%d %H:%M')}] {user_name} - {self.action} : {self.description[:40]}"


class TicketSupport(models.Model):
    """Demande d'assistance / réclamation émise par un établissement."""
    TYPE_DEMANDE_CHOICES = [
        ('technique', 'Problème technique / Bug'),
        ('reclamation', 'Réclamation'),
        ('pedagogique', 'Question pédagogique / Contraintes'),
        ('autre', 'Autre demande'),
    ]
    PRIORITE_CHOICES = [
        ('basse', 'Basse'),
        ('normale', 'Normale'),
        ('haute', 'Haute'),
        ('urgente', 'Urgente'),
    ]
    STATUT_CHOICES = [
        ('ouvert', 'Ouvert'),
        ('en_cours', 'En cours de traitement'),
        ('resolu', 'Résolu'),
        ('ferme', 'Fermé'),
    ]

    sujet = models.CharField(max_length=200, verbose_name=_("Sujet de la demande"))
    type_demande = models.CharField(
        max_length=20, choices=TYPE_DEMANDE_CHOICES, default='technique', verbose_name=_("Type de demande")
    )
    priorite = models.CharField(
        max_length=20, choices=PRIORITE_CHOICES, default='normale', verbose_name=_("Priorité")
    )
    statut = models.CharField(
        max_length=20, choices=STATUT_CHOICES, default='ouvert', verbose_name=_("Statut")
    )
    description = models.TextField(verbose_name=_("Description détaillée"))
    date_creation = models.DateTimeField(auto_now_add=True, verbose_name=_("Date de création"))
    date_mise_a_jour = models.DateTimeField(auto_now=True, verbose_name=_("Dernière mise à jour"))
    auteur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='tickets_crees', verbose_name=_("Auteur")
    )
    etablissement = models.ForeignKey(
        Etablissement, on_delete=models.CASCADE, related_name='tickets_support', verbose_name=_("Établissement")
    )

    class Meta:
        verbose_name = _("Ticket de support")
        verbose_name_plural = _("Tickets de support")
        ordering = ['-date_creation']

    def __str__(self):
        return f"[{self.get_priorite_display()}] {self.sujet} ({self.etablissement.nom_court or self.etablissement.code})"


class MessageTicketSupport(models.Model):
    """Fil de discussion bilatérale pour un ticket de support."""
    ticket = models.ForeignKey(
        TicketSupport, on_delete=models.CASCADE, related_name='messages', verbose_name=_("Ticket")
    )
    auteur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, verbose_name=_("Auteur")
    )
    est_super_admin = models.BooleanField(default=False, verbose_name=_("Réponse du Super Admin"))
    contenu = models.TextField(verbose_name=_("Message"))
    date_envoi = models.DateTimeField(auto_now_add=True, verbose_name=_("Date d'envoi"))

    class Meta:
        verbose_name = _("Message de support")
        verbose_name_plural = _("Messages de support")
        ordering = ['date_envoi']

    def __str__(self):
        auteur_str = "Super Admin" if self.est_super_admin else (self.auteur.get_full_name() if self.auteur else "Utilisateur")
        return f"Msg #{self.id} de {auteur_str} sur Ticket #{self.ticket_id}"

