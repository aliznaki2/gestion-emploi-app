import React, { useCallback, useEffect, useMemo, useState } from 'react'

const API = 'http://localhost:3001/api'

const JOURS = [
  { id: 1, nom: 'Lundi' },
  { id: 2, nom: 'Mardi' },
  { id: 3, nom: 'Mercredi' },
  { id: 4, nom: 'Jeudi' },
  { id: 5, nom: 'Vendredi' },
  { id: 6, nom: 'Samedi' },
]

const SEANCES_NUMS = [1, 2, 3, 4]

const TYPE_STYLES = {
  disponible: {
    label: 'Disponible',
    bg: '#f0fdf4',
    border: '#86efac',
    color: '#15803d',
  },
  cours: {
    label: 'Cours fixe',
    bg: '#eff6ff',
    border: '#93c5fd',
    color: '#1d4ed8',
  },
  indisponible: {
    label: 'Indisponible',
    bg: '#fef2f2',
    border: '#fca5a5',
    color: '#b91c1c',
  },
  non_configure: {
    label: 'Non configuré',
    bg: '#f8fafc',
    border: '#cbd5e1',
    color: '#64748b',
  },
}

const CYCLE_TYPE = {
  non_configure: 'disponible',
  disponible: 'cours',
  cours: 'indisponible',
  indisponible: 'disponible',
}

const STATUT_CONTRAT_BADGE = {
  actif: { label: 'Actif', bg: '#dcfce7', color: '#15803d', border: '#86efac' },
  expire: { label: 'Expiré', bg: '#fef2f2', color: '#b91c1c', border: '#fca5a5' },
  suspendu: { label: 'Suspendu', bg: '#fef3c7', color: '#92400e', border: '#fde68a' },
}

const horaire = (c) => {
  if (!c || !c.heure_debut || !c.heure_fin) return ''
  return `${String(c.heure_debut).slice(0, 5)}–${String(c.heure_fin).slice(0, 5)}`
}

export default function EmploisFormateursAdmin({
  professeurs = [],
  creneaux = [],
  semaines = [],
  selectedSemaine = null,
  apiFetch,
  addToast,
}) {
  const [profId, setProfId] = useState(() => (professeurs[0]?.id ? String(professeurs[0].id) : ''))
  const [modePeriode, setModePeriode] = useState('semaine') // 'semaine' | 'periode'
  const [semaineId, setSemaineId] = useState(() => (selectedSemaine?.id ? String(selectedSemaine.id) : (semaines[0]?.id ? String(semaines[0].id) : '')))
  const [customDebut, setCustomDebut] = useState('')
  const [customFin, setCustomFin] = useState('')

  const [contrats, setContrats] = useState([])
  const [contratId, setContratId] = useState('')
  const [grid, setGrid] = useState({}) // creneauId -> { type, libelle }
  const [dirty, setDirty] = useState(false)
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)

  const [pinceau, setPinceau] = useState('cycle') // 'cycle' | 'disponible' | 'cours' | 'indisponible'
  const [copySourceSemId, setCopySourceSemId] = useState('')
  const [dupModalOpen, setDupModalOpen] = useState(false)
  const [dupTargetSemIds, setDupTargetSemIds] = useState([])
  const [duplicating, setDuplicating] = useState(false)

  const [contratModalOpen, setContratModalOpen] = useState(false)
  const [editingContrat, setEditingContrat] = useState(null)
  const [contratForm, setContratForm] = useState({
    reference: '',
    date_debut: '',
    date_fin: '',
    volume_horaire_hebdo: 30,
    statut: 'actif',
    notes: '',
  })
  const [savingContrat, setSavingContrat] = useState(false)

  const [diagnosticsSemaine, setDiagnosticsSemaine] = useState([])

  // Fallback si professeurs / semaines arrivent après le premier rendu
  const effectiveProfId = profId || (professeurs[0]?.id ? String(professeurs[0].id) : '')
  const effectiveSemaineId = semaineId || (selectedSemaine?.id ? String(selectedSemaine.id) : (semaines[0]?.id ? String(semaines[0].id) : ''))

  const profSelectionne = useMemo(
    () => professeurs.find((p) => String(p.id) === String(effectiveProfId)) || null,
    [professeurs, effectiveProfId],
  )

  const semaineObj = useMemo(
    () => semaines.find((s) => String(s.id) === String(effectiveSemaineId)) || null,
    [semaines, effectiveSemaineId],
  )

  const dateDebut = modePeriode === 'semaine' ? (semaineObj?.date_debut || '') : customDebut
  const dateFin = modePeriode === 'semaine' ? (semaineObj?.date_fin || semaineObj?.date_debut || '') : customFin

  const creneauxParCellule = useMemo(() => {
    const map = {}
    creneaux.forEach((c) => {
      map[`${c.jour}-${c.numero_seance}`] = c
    })
    return map
  }, [creneaux])

  const loadDiagnostics = useCallback(async () => {
    if (!effectiveSemaineId) return
    try {
      const res = await apiFetch(`${API}/emplois-formateurs/diagnostics/?semaine=${effectiveSemaineId}`)
      setDiagnosticsSemaine(Array.isArray(res?.formateurs) ? res.formateurs : [])
    } catch {
      setDiagnosticsSemaine([])
    }
  }, [apiFetch, effectiveSemaineId])

  const loadProfData = useCallback(async () => {
    if (!effectiveProfId) return
    setLoading(true)
    try {
      const periodeQuery = modePeriode === 'semaine' && effectiveSemaineId
        ? `&semaine=${effectiveSemaineId}`
        : (customDebut && customFin ? `&date_debut=${customDebut}&date_fin=${customFin}` : '')

      const [contratsRes, emploisRes] = await Promise.all([
        apiFetch(`${API}/contrats-formateurs/?professeur=${effectiveProfId}`),
        apiFetch(`${API}/emplois-formateurs/?professeur=${effectiveProfId}${periodeQuery}`),
      ])

      const contratsListe = Array.isArray(contratsRes) ? contratsRes : []
      setContrats(contratsListe)

      const map = {}
        ; (Array.isArray(emploisRes) ? emploisRes : []).forEach((e) => {
          map[e.creneau] = { type: e.type, libelle: e.libelle || '' }
        })
      setGrid(map)
      setDirty(false)

      const actifCouvrant = contratsListe.find(
        (c) => c.statut === 'actif' && (!dateDebut || (c.date_debut <= dateDebut && c.date_fin >= dateFin)),
      )
      const premierActif = actifCouvrant || contratsListe.find((c) => c.statut === 'actif') || contratsListe[0]
      setContratId(premierActif ? String(premierActif.id) : '')
    } catch (err) {
      addToast(err.message || "Impossible de charger l'emploi du formateur", 'error')
    } finally {
      setLoading(false)
    }
  }, [apiFetch, effectiveProfId, effectiveSemaineId, modePeriode, customDebut, customFin, dateDebut, dateFin, addToast])

  useEffect(() => {
    let active = true
    Promise.resolve().then(() => {
      if (active) loadProfData()
    })
    return () => {
      active = false
    }
  }, [loadProfData])

  useEffect(() => {
    let active = true
    Promise.resolve().then(() => {
      if (active) loadDiagnostics()
    })
    return () => {
      active = false
    }
  }, [loadDiagnostics])

  const contratSelectionne = useMemo(
    () => contrats.find((c) => String(c.id) === String(contratId)) || null,
    [contrats, contratId],
  )

  const diagProf = useMemo(
    () => diagnosticsSemaine.find((d) => String(d.professeur_id) === String(effectiveProfId)) || null,
    [diagnosticsSemaine, effectiveProfId],
  )

  // Statistiques et validations locales en temps réel
  const statsGrille = useMemo(() => {
    let disp = 0
    let cours = 0
    let indisp = 0
    let nonConf = 0
    creneaux.forEach((c) => {
      const entry = grid[c.id]
      if (!entry || !entry.type || entry.type === 'non_configure') nonConf += 1
      else if (entry.type === 'disponible') disp += 1
      else if (entry.type === 'cours') cours += 1
      else if (entry.type === 'indisponible') indisp += 1
    })
    return {
      disp,
      cours,
      indisp,
      nonConf,
      heuresDisp: disp * 2.5,
      heuresCours: cours * 2.5,
    }
  }, [creneaux, grid])

  const conflitsValidation = useMemo(() => {
    const erreurs = []
    const avertissements = []

    if (!effectiveProfId) erreurs.push('Aucun formateur sélectionné.')
    if (!dateDebut || !dateFin) erreurs.push('Période (date de début / fin) incomplète.')
    else if (dateFin < dateDebut) erreurs.push('La date de fin est antérieure à la date de début.')

    if (!contratSelectionne) {
      erreurs.push('Formateur sans contrat actif : veuillez créer ou sélectionner un contrat.')
    } else {
      if (contratSelectionne.statut !== 'actif') {
        erreurs.push(`Le contrat ${contratSelectionne.reference} est ${contratSelectionne.statut} (impossible d'enregistrer un emploi actif).`)
      }
      if (dateDebut && dateFin && (dateDebut < contratSelectionne.date_debut || dateFin > contratSelectionne.date_fin)) {
        erreurs.push(`Contrat expiré ou hors période : la plage (${dateDebut} → ${dateFin}) dépasse le contrat ${contratSelectionne.reference} (${contratSelectionne.date_debut} → ${contratSelectionne.date_fin}).`)
      }
    }

    if (statsGrille.nonConf > 0) {
      avertissements.push(`${statsGrille.nonConf} créneau(x) non configuré(s) : ils seront bloqués par le solveur si vous ne les définissez pas.`)
    }

    const plafondProf = Number(profSelectionne?.heures_max_semaine) || 30
    const plafondContrat = contratSelectionne?.volume_horaire_hebdo ? Number(contratSelectionne.volume_horaire_hebdo) : plafondProf
    const plafondEffectif = Math.min(plafondProf, plafondContrat)

    if (statsGrille.heuresCours > plafondEffectif + 1e-6) {
      avertissements.push(`Volume horaire dépassé par les cours fixes (${statsGrille.heuresCours}h > plafond ${plafondEffectif}h).`)
    }
    if (diagProf && diagProf.heures_affectations_h > plafondEffectif + 1e-6) {
      avertissements.push(`Volume horaire des affectations (${diagProf.heures_affectations_h}h) dépasse le plafond contractuel (${plafondEffectif}h).`)
    }
    if (diagProf && diagProf.heures_affectations_h > statsGrille.heuresDisp + 1e-6) {
      avertissements.push(`Heures disponibles (${statsGrille.heuresDisp}h) inférieures aux affectations prévues (${diagProf.heures_affectations_h}h).`)
    }

    return { erreurs, avertissements, plafondEffectif }
  }, [effectiveProfId, dateDebut, dateFin, contratSelectionne, statsGrille, profSelectionne, diagProf])

  const handleCellClick = (creneauId) => {
    setGrid((prev) => {
      const courant = prev[creneauId] || { type: 'non_configure', libelle: '' }
      const nextType = pinceau === 'cycle' ? (CYCLE_TYPE[courant.type] || 'disponible') : pinceau
      return {
        ...prev,
        [creneauId]: { type: nextType, libelle: courant.libelle || '' },
      }
    })
    setDirty(true)
  }

  const handleLibelleChange = (creneauId, value) => {
    setGrid((prev) => {
      const courant = prev[creneauId] || { type: 'disponible', libelle: '' }
      return {
        ...prev,
        [creneauId]: {
          type: courant.type === 'non_configure' ? 'disponible' : courant.type,
          libelle: value,
        },
      }
    })
    setDirty(true)
  }

  const appliquerModele = (mode) => {
    const next = {}
    creneaux.forEach((c) => {
      if (mode === 'tout_dispo') {
        next[c.id] = { type: 'disponible', libelle: '' }
      } else if (mode === 'tout_indispo') {
        next[c.id] = { type: 'indisponible', libelle: 'Indisponible' }
      } else if (mode === 'semaine_type') {
        next[c.id] = c.jour === 6
          ? { type: 'indisponible', libelle: 'Samedi non travaillé' }
          : { type: 'disponible', libelle: '' }
      }
    })
    setGrid(next)
    setDirty(true)
  }

  const copierDepuisSemaine = async () => {
    if (!copySourceSemId || !effectiveProfId) return
    try {
      const liste = await apiFetch(
        `${API}/emplois-formateurs/?professeur=${effectiveProfId}&semaine=${copySourceSemId}`,
      )
      if (!Array.isArray(liste) || liste.length === 0) {
        addToast('Aucun créneau configuré sur la semaine source choisie', 'warning')
        return
      }
      const next = {}
      liste.forEach((e) => {
        next[e.creneau] = { type: e.type, libelle: e.libelle || '' }
      })
      setGrid(next)
      setDirty(true)
      addToast('Grille copiée — vérifiez et cliquez sur Enregistrer', 'info')
    } catch (err) {
      addToast(err.message || 'Erreur lors de la copie', 'error')
    }
  }

  const handleSaveGrid = async () => {
    if (conflitsValidation.erreurs.length > 0) {
      addToast(conflitsValidation.erreurs[0], 'error')
      return
    }
    const items = creneaux
      .map((c) => {
        const entry = grid[c.id]
        if (!entry || entry.type === 'non_configure') return null
        return {
          creneau_id: c.id,
          type: entry.type,
          libelle: entry.libelle || '',
        }
      })
      .filter(Boolean)

    if (items.length === 0) {
      addToast('Veuillez configurer au moins un créneau avant d’enregistrer.', 'error')
      return
    }

    setSaving(true)
    try {
      await apiFetch(`${API}/emplois-formateurs/grille/`, {
        method: 'POST',
        body: JSON.stringify({
          professeur_id: Number(effectiveProfId),
          contrat_id: contratSelectionne ? contratSelectionne.id : null,
          date_debut: dateDebut,
          date_fin: dateFin,
          creneaux: items,
        }),
      })
      setDirty(false)
      addToast('Emploi du formateur enregistré avec succès', 'success')
      await Promise.all([loadProfData(), loadDiagnostics()])
    } catch (err) {
      addToast(err.message || "Erreur lors de l'enregistrement", 'error')
    } finally {
      setSaving(false)
    }
  }

  const handleDupliquer = async () => {
    if (!effectiveProfId || !effectiveSemaineId || dupTargetSemIds.length === 0) return
    setDuplicating(true)
    try {
      const res = await apiFetch(`${API}/emplois-formateurs/dupliquer/`, {
        method: 'POST',
        body: JSON.stringify({
          professeur_id: Number(effectiveProfId),
          source_semaine_id: Number(effectiveSemaineId),
          target_semaines_ids: dupTargetSemIds.map(Number),
          contrat_id: contratSelectionne ? contratSelectionne.id : null,
        }),
      })
      addToast(res?.message || 'Emploi dupliqué avec succès', 'success')
      setDupModalOpen(false)
      setDupTargetSemIds([])
      loadDiagnostics()
    } catch (err) {
      addToast(err.message || 'Échec de la duplication', 'error')
    } finally {
      setDuplicating(false)
    }
  }

  const ouvrirModalContrat = (contrat = null) => {
    setEditingContrat(contrat)
    if (contrat) {
      setContratForm({
        reference: contrat.reference || '',
        date_debut: contrat.date_debut || '',
        date_fin: contrat.date_fin || '',
        volume_horaire_hebdo: contrat.volume_horaire_hebdo ?? 30,
        statut: contrat.statut || 'actif',
        notes: contrat.notes || '',
      })
    } else {
      const mat = profSelectionne?.matricule || `P${effectiveProfId}`
      const anneeDeb = semaines[0]?.date_debut || '2025-09-08'
      const anneeFin = semaines[semaines.length - 1]?.date_fin || '2026-06-30'
      setContratForm({
        reference: `CTR-${mat}-${new Date().getFullYear()}`,
        date_debut: anneeDeb,
        date_fin: anneeFin,
        volume_horaire_hebdo: profSelectionne?.heures_max_semaine || 30,
        statut: 'actif',
        notes: '',
      })
    }
    setContratModalOpen(true)
  }

  const handleSaveContrat = async (e) => {
    e.preventDefault()
    if (!effectiveProfId) return
    setSavingContrat(true)
    try {
      const payload = {
        professeur: Number(effectiveProfId),
        reference: contratForm.reference.trim(),
        date_debut: contratForm.date_debut,
        date_fin: contratForm.date_fin,
        volume_horaire_hebdo: Number(contratForm.volume_horaire_hebdo),
        statut: contratForm.statut,
        notes: contratForm.notes.trim(),
      }
      if (editingContrat?.id) {
        await apiFetch(`${API}/contrats-formateurs/${editingContrat.id}/`, {
          method: 'PUT',
          body: JSON.stringify(payload),
        })
        addToast('Contrat mis à jour', 'success')
      } else {
        await apiFetch(`${API}/contrats-formateurs/`, {
          method: 'POST',
          body: JSON.stringify(payload),
        })
        addToast('Contrat créé avec succès', 'success')
      }
      setContratModalOpen(false)
      await Promise.all([loadProfData(), loadDiagnostics()])
    } catch (err) {
      addToast(err.message || 'Impossible de sauvegarder le contrat', 'error')
    } finally {
      setSavingContrat(false)
    }
  }

  const handleDeleteContrat = async (c) => {
    if (!window.confirm(`Supprimer le contrat ${c.reference} ?`)) return
    try {
      await apiFetch(`${API}/contrats-formateurs/${c.id}/`, { method: 'DELETE' })
      addToast('Contrat supprimé', 'warning')
      await Promise.all([loadProfData(), loadDiagnostics()])
    } catch (err) {
      addToast(err.message || 'Impossible de supprimer le contrat', 'error')
    }
  }

  const profsAvecAlertes = useMemo(
    () => diagnosticsSemaine.filter((d) => d.alertes && d.alertes.length > 0),
    [diagnosticsSemaine],
  )

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      {/* En-tête & Sélecteurs */}
      <div style={{
        background: '#fff', borderRadius: 12, padding: '18px 22px',
        border: '1px solid #e2e8f0', boxShadow: '0 1px 4px rgba(0,0,0,0.05)',
        display: 'flex', flexWrap: 'wrap', gap: 16, alignItems: 'flex-end', justifyContent: 'space-between',
      }}>
        <div>
          <h2 style={{ margin: 0, fontSize: 19, color: '#0f2d5e', fontWeight: 700 }}>
            Emplois fixes &amp; Contrats des formateurs
          </h2>
          <p style={{ margin: '4px 0 0', fontSize: 13, color: '#64748b' }}>
            Source de vérité dure pour la génération : définissez créneau par créneau la disponibilité réelle de chaque formateur selon son contrat.
          </p>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'flex-end' }}>
          <div>
            <label style={{ display: 'block', fontSize: 11, fontWeight: 700, color: '#475569', marginBottom: 4 }}>
              Formateur
            </label>
            <select
              value={effectiveProfId}
              onChange={(e) => setProfId(e.target.value)}
              style={{ height: 38, padding: '0 12px', borderRadius: 8, border: '1.5px solid #cbd5e1', minWidth: 230, fontWeight: 600 }}
            >
              {professeurs.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.nom_complet} ({p.matricule})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label style={{ display: 'block', fontSize: 11, fontWeight: 700, color: '#475569', marginBottom: 4 }}>
              Ciblage
            </label>
            <select
              value={modePeriode}
              onChange={(e) => setModePeriode(e.target.value)}
              style={{ height: 38, padding: '0 10px', borderRadius: 8, border: '1.5px solid #cbd5e1' }}
            >
              <option value="semaine">Par semaine</option>
              <option value="periode">Période personnalisée</option>
            </select>
          </div>

          {modePeriode === 'semaine' ? (
            <div>
              <label style={{ display: 'block', fontSize: 11, fontWeight: 700, color: '#475569', marginBottom: 4 }}>
                Semaine
              </label>
              <select
                value={effectiveSemaineId}
                onChange={(e) => setSemaineId(e.target.value)}
                style={{ height: 38, padding: '0 12px', borderRadius: 8, border: '1.5px solid #cbd5e1', minWidth: 220 }}
              >
                {semaines.map((s) => (
                  <option key={s.id} value={s.id}>
                    Semaine {s.numero} {s.date_debut ? `(${s.date_debut} → ${s.date_fin})` : ''}
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <div style={{ display: 'flex', gap: 8 }}>
              <div>
                <label style={{ display: 'block', fontSize: 11, fontWeight: 700, color: '#475569', marginBottom: 4 }}>
                  Début
                </label>
                <input
                  type="date"
                  value={customDebut}
                  onChange={(e) => setCustomDebut(e.target.value)}
                  style={{ height: 38, padding: '0 10px', borderRadius: 8, border: '1.5px solid #cbd5e1' }}
                />
              </div>
              <div>
                <label style={{ display: 'block', fontSize: 11, fontWeight: 700, color: '#475569', marginBottom: 4 }}>
                  Fin
                </label>
                <input
                  type="date"
                  value={customFin}
                  onChange={(e) => setCustomFin(e.target.value)}
                  style={{ height: 38, padding: '0 10px', borderRadius: 8, border: '1.5px solid #cbd5e1' }}
                />
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Synthèse des anomalies sur la semaine */}
      {profsAvecAlertes.length > 0 && (
        <div style={{
          background: '#fffbeb', border: '1px solid #fde68a', borderRadius: 12,
          padding: '12px 18px', fontSize: 12.5, color: '#92400e',
        }}>
          <div style={{ fontWeight: 700, marginBottom: 6 }}>
            Alertes de configuration sur la Semaine {semaineObj?.numero || ''} ({profsAvecAlertes.length} formateur(s)) :
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            {profsAvecAlertes.slice(0, 10).map((d) => (
              <button
                key={d.professeur_id}
                type="button"
                onClick={() => setProfId(String(d.professeur_id))}
                title={d.alertes.join(' | ')}
                style={{
                  background: String(d.professeur_id) === String(effectiveProfId) ? '#fef3c7' : '#fff',
                  border: '1px solid #f59e0b',
                  borderRadius: 16,
                  padding: '3px 10px',
                  fontSize: 11.5,
                  fontWeight: 600,
                  color: '#92400e',
                  cursor: 'pointer',
                }}
              >
                {d.nom_complet} : {d.alertes[0]}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Gestion du contrat du formateur */}
      <div style={{
        background: '#fff', borderRadius: 12, padding: '16px 22px',
        border: '1px solid #e2e8f0', boxShadow: '0 1px 4px rgba(0,0,0,0.05)',
      }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12, marginBottom: 12 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <h3 style={{ margin: 0, fontSize: 15, color: '#0f2d5e' }}>
              Contrats signés — {profSelectionne?.nom_complet || 'Formateur'}
            </h3>
            <span style={{ fontSize: 12, color: '#64748b' }}>
              Plafond fiche : <strong>{profSelectionne?.heures_max_semaine ?? 30} h</strong> · Plafond effectif : <strong>{conflitsValidation.plafondEffectif} h</strong>
            </span>
          </div>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => ouvrirModalContrat(null)}
            style={{ height: 34, padding: '0 14px', fontSize: 12.5 }}
          >
            + Nouveau contrat
          </button>
        </div>

        {contrats.length === 0 ? (
          <div style={{ padding: '12px 14px', borderRadius: 8, background: '#fef2f2', border: '1px solid #fecaca', color: '#b91c1c', fontSize: 13 }}>
            Aucun contrat enregistré pour ce formateur. Créez un contrat actif avant de valider son emploi du temps.
          </div>
        ) : (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
            {contrats.map((c) => {
              const selected = String(c.id) === String(contratId)
              const badge = STATUT_CONTRAT_BADGE[c.statut] || STATUT_CONTRAT_BADGE.actif
              return (
                <div
                  key={c.id}
                  onClick={() => setContratId(String(c.id))}
                  style={{
                    flex: '1 1 280px',
                    maxWidth: 420,
                    padding: '10px 14px',
                    borderRadius: 10,
                    border: selected ? '2px solid #1a5fa8' : '1px solid #e2e8f0',
                    background: selected ? '#f0f7ff' : '#f8fafc',
                    cursor: 'pointer',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: 10,
                  }}
                >
                  <div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <strong style={{ fontSize: 13, color: '#0f172a' }}>{c.reference}</strong>
                      <span style={{
                        fontSize: 11, fontWeight: 700, padding: '2px 8px', borderRadius: 12,
                        background: badge.bg, color: badge.color, border: `1px solid ${badge.border}`,
                      }}>
                        {badge.label}
                      </span>
                    </div>
                    <div style={{ fontSize: 12, color: '#475569', marginTop: 3 }}>
                      {c.date_debut} → {c.date_fin} · <strong>{c.volume_horaire_hebdo} h / sem.</strong>
                    </div>
                  </div>
                  <div style={{ display: 'flex', gap: 6 }} onClick={(e) => e.stopPropagation()}>
                    <button
                      type="button"
                      className="btn btn-ghost"
                      onClick={() => ouvrirModalContrat(c)}
                      style={{ height: 28, padding: '0 8px', fontSize: 11.5 }}
                    >
                      Modifier
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost"
                      onClick={() => handleDeleteContrat(c)}
                      style={{ height: 28, padding: '0 8px', fontSize: 11.5, color: '#dc2626' }}
                    >
                      Suppr.
                    </button>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* Alertes de conflit avant enregistrement */}
      {(conflitsValidation.erreurs.length > 0 || conflitsValidation.avertissements.length > 0) && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {conflitsValidation.erreurs.map((msg) => (
            <div key={msg} style={{ padding: '10px 14px', borderRadius: 8, background: '#fef2f2', border: '1px solid #fecaca', color: '#b91c1c', fontSize: 13, fontWeight: 600 }}>
              Bloquant : {msg}
            </div>
          ))}
          {conflitsValidation.avertissements.map((msg) => (
            <div key={msg} style={{ padding: '10px 14px', borderRadius: 8, background: '#fffbeb', border: '1px solid #fde68a', color: '#92400e', fontSize: 12.5 }}>
              Attention : {msg}
            </div>
          ))}
        </div>
      )}

      {/* Grille 6x4 éditable */}
      <div style={{
        background: '#fff', borderRadius: 12, padding: '18px 22px',
        border: '1px solid #e2e8f0', boxShadow: '0 1px 4px rgba(0,0,0,0.05)',
      }}>
        {/* Barre d'outils grille */}
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center', justifyContent: 'space-between', marginBottom: 14 }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
            <span style={{ fontSize: 12, fontWeight: 700, color: '#475569', marginRight: 4 }}>Mode clic :</span>
            {[
              ['cycle', 'Alterner'],
              ['disponible', 'Disponible'],
              ['cours', 'Cours fixe'],
              ['indisponible', 'Indisponible'],
            ].map(([val, lbl]) => (
              <button
                key={val}
                type="button"
                className={`btn ${pinceau === val ? 'btn-primary' : 'btn-ghost'}`}
                onClick={() => setPinceau(val)}
                style={{ height: 32, padding: '0 10px', fontSize: 12 }}
              >
                {lbl}
              </button>
            ))}
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
            <button type="button" className="btn btn-ghost" onClick={() => appliquerModele('semaine_type')} style={{ height: 32, padding: '0 10px', fontSize: 12 }}>
              Semaine type (Lun–Ven)
            </button>
            <button type="button" className="btn btn-ghost" onClick={() => appliquerModele('tout_dispo')} style={{ height: 32, padding: '0 10px', fontSize: 12 }}>
              Tout disponible
            </button>
            <button type="button" className="btn btn-ghost" onClick={() => appliquerModele('tout_indispo')} style={{ height: 32, padding: '0 10px', fontSize: 12 }}>
              Tout indisponible
            </button>
          </div>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 16, fontSize: 12.5, color: '#475569', marginBottom: 12, padding: '8px 12px', background: '#f8fafc', borderRadius: 8 }}>
          <span><strong>{statsGrille.disp}</strong> disponible(s) ({statsGrille.heuresDisp} h)</span>
          <span><strong>{statsGrille.cours}</strong> cours fixe(s) ({statsGrille.heuresCours} h)</span>
          <span><strong>{statsGrille.indisp}</strong> indisponible(s)</span>
          <span><strong>{statsGrille.nonConf}</strong> non configuré(s)</span>
          {diagProf && <span>Affectations actuelles : <strong>{diagProf.heures_affectations_h} h</strong></span>}
        </div>

        {loading ? (
          <div style={{ padding: 40, textAlign: 'center', color: '#64748b' }}>Chargement de la grille…</div>
        ) : (
          <div style={{ overflowX: 'auto', border: '1px solid #e2e8f0', borderRadius: 10 }}>
            <table style={{ width: '100%', minWidth: 820, borderCollapse: 'collapse', fontSize: 12 }}>
              <thead>
                <tr style={{ background: '#f8fafc', borderBottom: '1px solid #e2e8f0', color: '#334155' }}>
                  <th style={{ padding: '10px 12px', textAlign: 'left', width: 110 }}>Séance</th>
                  {JOURS.map((j) => (
                    <th key={j.id} style={{ padding: '10px 8px', textAlign: 'center' }}>{j.nom}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {SEANCES_NUMS.map((num) => (
                  <tr key={num} style={{ borderBottom: '1px solid #f1f5f9' }}>
                    <th style={{ padding: '10px 12px', textAlign: 'left', background: '#f8fafc', color: '#334155', verticalAlign: 'middle' }}>
                      <div>Séance {num}</div>
                      <small style={{ color: '#94a3b8', fontWeight: 500 }}>
                        {horaire(creneauxParCellule[`1-${num}`])}
                      </small>
                    </th>
                    {JOURS.map((j) => {
                      const c = creneauxParCellule[`${j.id}-${num}`]
                      if (!c) return <td key={j.id} style={{ padding: 6, textAlign: 'center', color: '#cbd5e1' }}>—</td>
                      const entry = grid[c.id] || { type: 'non_configure', libelle: '' }
                      const styleCfg = TYPE_STYLES[entry.type] || TYPE_STYLES.non_configure
                      return (
                        <td key={j.id} style={{ padding: 6, verticalAlign: 'top', borderLeft: '1px solid #f1f5f9' }}>
                          <div style={{
                            borderRadius: 8,
                            border: `1px solid ${styleCfg.border}`,
                            background: styleCfg.bg,
                            padding: 6,
                            display: 'flex',
                            flexDirection: 'column',
                            gap: 5,
                          }}>
                            <button
                              type="button"
                              onClick={() => handleCellClick(c.id)}
                              style={{
                                border: 'none',
                                background: 'transparent',
                                color: styleCfg.color,
                                fontWeight: 700,
                                fontSize: 12,
                                cursor: 'pointer',
                                textAlign: 'center',
                                padding: '2px 0',
                              }}
                              title="Cliquer pour changer le statut"
                            >
                              {styleCfg.label}
                            </button>
                            <input
                              type="text"
                              value={entry.libelle || ''}
                              onChange={(e) => handleLibelleChange(c.id, e.target.value)}
                              placeholder="Motif / cours..."
                              maxLength={120}
                              style={{
                                width: '100%',
                                fontSize: 11,
                                padding: '3px 6px',
                                borderRadius: 5,
                                border: '1px solid rgba(148,163,184,0.45)',
                                background: 'rgba(255,255,255,0.8)',
                                color: '#334155',
                              }}
                            />
                          </div>
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* Copie, duplication et enregistrement */}
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'center', justifyContent: 'space-between', marginTop: 16 }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
            <select
              value={copySourceSemId}
              onChange={(e) => setCopySourceSemId(e.target.value)}
              style={{ height: 36, padding: '0 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 12.5 }}
            >
              <option value="">Copier depuis une semaine…</option>
              {semaines.map((s) => (
                <option key={s.id} value={s.id}>Semaine {s.numero}</option>
              ))}
            </select>
            <button
              type="button"
              className="btn btn-ghost"
              onClick={copierDepuisSemaine}
              disabled={!copySourceSemId}
              style={{ height: 36, fontSize: 12.5 }}
            >
              Copier la grille
            </button>
            {modePeriode === 'semaine' && (
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => setDupModalOpen(true)}
                disabled={!effectiveSemaineId}
                style={{ height: 36, fontSize: 12.5 }}
              >
                Dupliquer vers d'autres semaines…
              </button>
            )}
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            {dirty && (
              <span style={{ fontSize: 12, fontWeight: 600, color: '#b45309' }}>
                Modifications non enregistrées
              </span>
            )}
            <button
              type="button"
              className="btn btn-primary"
              onClick={handleSaveGrid}
              disabled={saving || loading || conflitsValidation.erreurs.length > 0}
              style={{ height: 38, padding: '0 20px', fontSize: 13 }}
            >
              {saving ? 'Enregistrement…' : "Enregistrer l'emploi du formateur"}
            </button>
          </div>
        </div>
      </div>

      {/* Modal Contrat */}
      {contratModalOpen && (
        <div className="modal-overlay" onClick={() => setContratModalOpen(false)}>
          <div className="modal-box" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 480 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
              <h3 style={{ margin: 0, fontSize: 17, color: '#0f2d5e' }}>
                {editingContrat ? 'Modifier le contrat' : 'Nouveau contrat formateur'}
              </h3>
              <button type="button" onClick={() => setContratModalOpen(false)} style={{ border: 'none', background: 'none', fontSize: 20, cursor: 'pointer', color: '#94a3b8' }}>×</button>
            </div>
            <form onSubmit={handleSaveContrat}>
              <div className="modal-field">
                <label>Référence du contrat *</label>
                <input
                  type="text"
                  value={contratForm.reference}
                  onChange={(e) => setContratForm((p) => ({ ...p, reference: e.target.value }))}
                  required
                />
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                <div className="modal-field">
                  <label>Date de début *</label>
                  <input
                    type="date"
                    value={contratForm.date_debut}
                    onChange={(e) => setContratForm((p) => ({ ...p, date_debut: e.target.value }))}
                    required
                  />
                </div>
                <div className="modal-field">
                  <label>Date de fin *</label>
                  <input
                    type="date"
                    value={contratForm.date_fin}
                    onChange={(e) => setContratForm((p) => ({ ...p, date_fin: e.target.value }))}
                    required
                  />
                </div>
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                <div className="modal-field">
                  <label>Volume horaire / sem. (h) *</label>
                  <input
                    type="number"
                    min="2.5"
                    max="60"
                    step="0.5"
                    value={contratForm.volume_horaire_hebdo}
                    onChange={(e) => setContratForm((p) => ({ ...p, volume_horaire_hebdo: e.target.value }))}
                    required
                  />
                </div>
                <div className="modal-field">
                  <label>Statut *</label>
                  <select
                    value={contratForm.statut}
                    onChange={(e) => setContratForm((p) => ({ ...p, statut: e.target.value }))}
                  >
                    <option value="actif">Actif</option>
                    <option value="expire">Expiré</option>
                    <option value="suspendu">Suspendu</option>
                  </select>
                </div>
              </div>
              <div className="modal-field">
                <label>Notes</label>
                <textarea
                  rows={2}
                  value={contratForm.notes}
                  onChange={(e) => setContratForm((p) => ({ ...p, notes: e.target.value }))}
                />
              </div>
              <div className="modal-actions" style={{ marginTop: 18 }}>
                <button type="button" className="btn btn-ghost" onClick={() => setContratModalOpen(false)}>Annuler</button>
                <button type="submit" className="btn btn-primary" disabled={savingContrat}>
                  {savingContrat ? 'Enregistrement…' : 'Enregistrer'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Modal Duplication */}
      {dupModalOpen && (
        <div className="modal-overlay" onClick={() => setDupModalOpen(false)}>
          <div className="modal-box" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 480 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14 }}>
              <h3 style={{ margin: 0, fontSize: 17, color: '#0f2d5e' }}>
                Dupliquer la Semaine {semaineObj?.numero}
              </h3>
              <button type="button" onClick={() => setDupModalOpen(false)} style={{ border: 'none', background: 'none', fontSize: 20, cursor: 'pointer', color: '#94a3b8' }}>×</button>
            </div>
            <p style={{ fontSize: 12.5, color: '#475569', marginTop: 0 }}>
              Sélectionnez les semaines cibles qui recevront une copie de la grille enregistrée de {profSelectionne?.nom_complet} :
            </p>
            <div style={{ maxHeight: 240, overflowY: 'auto', border: '1px solid #e2e8f0', borderRadius: 8, padding: 8, display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
              {semaines
                .filter((s) => String(s.id) !== String(effectiveSemaineId))
                .map((s) => {
                  const sid = String(s.id)
                  const checked = dupTargetSemIds.includes(sid)
                  return (
                    <label key={s.id} style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12.5, cursor: 'pointer' }}>
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() =>
                          setDupTargetSemIds((prev) =>
                            checked ? prev.filter((id) => id !== sid) : [...prev, sid],
                          )
                        }
                      />
                      <span>Semaine {s.numero}</span>
                    </label>
                  )
                })}
            </div>
            <div className="modal-actions" style={{ marginTop: 18 }}>
              <button type="button" className="btn btn-ghost" onClick={() => setDupModalOpen(false)}>Annuler</button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={handleDupliquer}
                disabled={duplicating || dupTargetSemIds.length === 0}
              >
                {duplicating ? 'Duplication…' : `Dupliquer (${dupTargetSemIds.length})`}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
