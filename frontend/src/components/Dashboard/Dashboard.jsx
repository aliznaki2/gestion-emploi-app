import React, { useState, useEffect, useCallback, useMemo, useRef, Fragment } from 'react'
import InstituteSwitcher from '../InstituteSwitcher/InstituteSwitcher'
import { APP_NAME, NETWORK_NAME, useInstitute } from '../../config/branding'
import './Dashboard.css'

import { EmploiParRessource, PipelineGeneration } from './EmploiRessources'
import EmploisFormateursAdmin from './EmploisFormateursAdmin'
import { computeGroupSummaries, formatHeures } from './groupSummary'

const API = 'http://localhost:3001/api'

// ─── Constants ────────────────────────────────────────────────────────────────
const JOURS = [
  { id: 1, nom: 'Lundi' },
  { id: 2, nom: 'Mardi' },
  { id: 3, nom: 'Mercredi' },
  { id: 4, nom: 'Jeudi' },
  { id: 5, nom: 'Vendredi' },
  { id: 6, nom: 'Samedi' },
]

const CHAMPS_PROFIL_LABELS = {
  email: 'Email',
  telephone: 'Téléphone',
  statut: 'Statut',
  heures_max_semaine: 'Heures max / semaine',
  salle_preferee_id: 'Salle préférée',
  salle_preferee_matin_id: 'Salle préférée (matin)',
  salle_preferee_apm_id: 'Salle préférée (après-midi)',
}

const STATUTS_DEMANDE_PROFIL = {
  en_attente: 'En attente',
  approuvee: 'Approuvée',
  refusee: 'Refusée',
}

// Slot horaires: Lundi-Jeudi & Samedi: 08h00-10h30, 10h30-13h00, 13h30-16h00, 16h00-18h30
// Vendredi: 08h00-10h30, 10h30-12h30, 14h30-16h30, 16h30-18h30
const getSlotHoraire = (jourId, seanceNum) => {
  if (jourId === 5) {
    if (seanceNum === 1) return '08h00-10h30'
    if (seanceNum === 2) return '10h30-12h30'
    if (seanceNum === 3) return '14h30-16h30'
    return '16h30-18h30'
  }
  if (seanceNum === 1) return '08h00-10h30'
  if (seanceNum === 2) return '10h30-13h00'
  if (seanceNum === 3) return '13h30-16h00'
  return '16h00-18h30'
}

// 24 slots sequence: (Jour 1 S1..S4, Jour 2 S1..S4, ..., Jour 6 S1..S4)
const ALL_24_SLOTS = []
for (const j of JOURS) {
  for (let s = 1; s <= 4; s++) {
    ALL_24_SLOTS.push({
      jour: j.id,
      jourNom: j.nom,
      seance: s,
      horaire: getSlotHoraire(j.id, s)
    })
  }
}

// ─── Section Definition & Ordering ────────────────────────────────────────────
// 1. DEV 1ère année
// 2. DEV 2ème année (Full Stack)
// 3. ID 1ère année
// 4. ID 2ème année (Systèmes & Réseaux)
// 5. GE 1ère année
// 6. GE 2ème année
// 7. GE 3ème année
// 8. TSM
const SECTIONS = [
  { id: 'dev_1', order: 1, title: 'DÉVELOPPEMENT DIGITAL — 1ÈRE ANNÉE', short: 'DEV 1ère Année' },
  { id: 'dev_2', order: 2, title: 'DÉVELOPPEMENT DIGITAL — 2ÈME ANNÉE (OPTION WEB FULL STACK)', short: 'DEV 2ème Année' },
  { id: 'id_1', order: 3, title: 'INFRASTRUCTURE DIGITALE — 1ÈRE ANNÉE', short: 'ID 1ère Année' },
  { id: 'id_2', order: 4, title: 'INFRASTRUCTURE DIGITALE — 2ÈME ANNÉE (SYSTÈMES & RÉSEAUX)', short: 'ID 2ème Année' },
  { id: 'ge_1', order: 5, title: 'GESTION DES ENTREPRISES — 1ÈRE ANNÉE', short: 'GE 1ère Année' },
  { id: 'ge_2', order: 6, title: 'GESTION DES ENTREPRISES — 2ÈME ANNÉE', short: 'GE 2ème Année' },
  { id: 'ge_3', order: 7, title: 'GESTION DES ENTREPRISES — 3ÈME ANNÉE', short: 'GE 3ème Année' },
  { id: 'tsm', order: 8, title: 'Technicien Spécialisé en Météorologie', short: 'TSM Météorologie' },
  { id: 'autre', order: 9, title: 'AUTRES SECTIONS', short: 'Autres' },
]

const getSectionForGroupe = (g) => {
  const code = (g.code || '').trim()
  const annee = g.annee_etude || (code.includes('1') ? 1 : 2)

  if (code.startsWith('DEVOW') || (code.startsWith('DEV') && annee === 2)) {
    return 'dev_2'
  }
  if (code.startsWith('DEV')) {
    return 'dev_1'
  }
  if (code.startsWith('IDOSR') || (code.startsWith('ID') && annee === 2)) {
    return 'id_2'
  }
  if (code.startsWith('ID')) {
    return 'id_1'
  }
  if (code.startsWith('GE1') || (code.startsWith('GE') && annee === 1)) {
    return 'ge_1'
  }
  if (code.startsWith('GEOCF2') || code.startsWith('GEOCM2') || (code.startsWith('GEO') && annee === 2)) {
    return 'ge_2'
  }
  if (code.startsWith('GEOCF3') || code.startsWith('GEOCM3') || (code.startsWith('GEO') && annee === 3)) {
    return 'ge_3'
  }
  if (code.startsWith('TSM')) {
    return 'tsm'
  }
  return 'autre'
}

// ─── Helpers ──────────────────────────────────────────────────────────────────
const formatDate = d => d ? new Date(d).toLocaleDateString('fr-MA', { day: '2-digit', month: '2-digit', year: 'numeric' }) : ''

const apiFetch = async (url, opts = {}) => {
  let token = ''
  try {
    token = window.localStorage.getItem('gestemploi_token') || ''
  } catch {
    token = ''
  }
  const headers = {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(opts.headers || {}),
  }
  const r = await fetch(url, { ...opts, headers })
  if (!r.ok) {
    let errMsg = 'Erreur serveur'
    let diagnostics = null
    try {
      const e = await r.json()
      const details = Array.isArray(e.details) ? e.details.join(' ') : e.details
      diagnostics = Array.isArray(e.diagnostics) ? e.diagnostics : (e.resume?.phase3?.diagnostics || null)
      errMsg = e.error || e.message || e.detail || details || errMsg
      if (details && !String(errMsg).includes(details)) errMsg = `${errMsg} ${details}`
    } catch { }
    const err = new Error(errMsg)
    if (diagnostics) err.diagnostics = diagnostics
    throw err
  }
  return r.json()
}

// ─── Recherche clavier dans un select ────────────────────────────────────────
function SearchableSelect({
  value,
  onChange,
  options = [],
  placeholder = '— Sélectionner —',
  required = false,
  style,
}) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [highlight, setHighlight] = useState(0)
  const boxRef = useRef(null)
  const listRef = useRef(null)

  const selected = options.find(o => String(o.value) === String(value))
  const filtered = useMemo(() => {
    const q = (query || '').trim().toLowerCase()
    if (!q) return options
    return options.filter(o => (o.label || '').toLowerCase().includes(q))
  }, [options, query])

  useEffect(() => {
    const onDocMouseDown = (e) => {
      if (boxRef.current && !boxRef.current.contains(e.target)) {
        setOpen(false)
        setQuery('')
      }
    }
    document.addEventListener('mousedown', onDocMouseDown)
    return () => document.removeEventListener('mousedown', onDocMouseDown)
  }, [])

  useEffect(() => {
    if (highlight > filtered.length - 1) setHighlight(Math.max(0, filtered.length - 1))
  }, [filtered, highlight])

  const choisir = (opt) => {
    onChange(opt.value)
    setQuery('')
    setOpen(false)
    setHighlight(0)
  }

  const onKeyDown = (e) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setOpen(true)
      setHighlight(h => Math.min(h + 1, Math.max(0, filtered.length - 1)))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setOpen(true)
      setHighlight(h => Math.max(h - 1, 0))
    } else if (e.key === 'Enter') {
      if (open && filtered[highlight]) {
        e.preventDefault()
        choisir(filtered[highlight])
      }
    } else if (e.key === 'Escape') {
      setOpen(false)
      setQuery('')
    }
  }

  return (
    <div ref={boxRef} style={{ position: 'relative', ...style }}>
      <input
        type="text"
        value={open ? query : (selected?.label || '')}
        placeholder={selected ? selected.label : placeholder}
        onChange={e => { setQuery(e.target.value); setOpen(true); setHighlight(0) }}
        onFocus={() => { setOpen(true); setQuery('') }}
        onKeyDown={onKeyDown}
        autoComplete="off"
        style={{
          width: '100%',
          height: 38,
          padding: '0 30px 0 12px',
          border: '1.5px solid #e2e8f0',
          borderRadius: 8,
          fontSize: 13,
          outline: 'none',
          background: '#fff',
          color: '#0f172a',
        }}
      />
      <span
        style={{
          position: 'absolute', right: 10, top: '50%', transform: 'translateY(-50%)',
          color: '#94a3b8', fontSize: 11, pointerEvents: 'none'
        }}
      >
        ▼
      </span>
      {open && (
        <div
          ref={listRef}
          style={{
            position: 'absolute', zIndex: 60, left: 0, right: 0, marginTop: 4,
            background: '#fff', border: '1px solid #e2e8f0', borderRadius: 8,
            boxShadow: '0 8px 24px rgba(15,23,42,0.12)', maxHeight: 240, overflowY: 'auto'
          }}
        >
          {filtered.length === 0 ? (
            <div style={{ padding: '10px 12px', fontSize: 12, color: '#94a3b8' }}>
              Aucun résultat
            </div>
          ) : filtered.map((opt, idx) => (
            <div
              key={opt.value}
              onMouseDown={e => { e.preventDefault(); choisir(opt) }}
              onMouseEnter={() => setHighlight(idx)}
              style={{
                padding: '9px 12px',
                fontSize: 13,
                cursor: 'pointer',
                background: idx === highlight ? '#eff6ff' : (String(opt.value) === String(value) ? '#f8fafc' : '#fff'),
                color: idx === highlight ? '#1d4ed8' : '#0f172a',
                borderBottom: idx < filtered.length - 1 ? '1px solid #f1f5f9' : 'none',
              }}
            >
              {opt.label}
            </div>
          ))}
        </div>
      )}
      {required && !value && (
        <input
          tabIndex={-1}
          required
          value=""
          onChange={() => { }}
          style={{ position: 'absolute', opacity: 0, height: 0, width: 0, pointerEvents: 'none' }}
        />
      )}
    </div>
  )
}

// Format Group display: DEVOWFS201 -> NTIC2-FS201, DEV101 -> NTIC2-DEV101, etc.
const formatGroupeDisplay = (code) => {
  if (!code) return ''
  if (code.startsWith('NTIC2-')) return code
  if (code.startsWith('DEVOW')) return `NTIC2-${code.replace('DEVOW', '')}`
  if (code.startsWith('GEO')) return `NTIC2-${code.replace('GEO', '')}`
  if (code.startsWith('IDO')) return `NTIC2-${code.replace('IDO', '')}`
  return `NTIC2-${code}`
}

// Format Prof name for table cell: extract last name or compound name (e.g., EL HAKIKI, DAOUDI, TITOUICH)
const formatProfDisplay = (profs) => {
  if (!profs || profs.length === 0) return ''
  return profs.map(p => {
    const raw = (p.prof_nom || '').trim()
    if (!raw) return ''
    const parts = raw.split(/\s+/)
    if (parts.length <= 1) return raw.toUpperCase()
    const upperParts = parts.map(x => x.toUpperCase())
    const elIdx = upperParts.findIndex(x => ['EL', 'AL', 'BEN', 'AIT'].includes(x))
    if (elIdx !== -1 && upperParts[elIdx + 1]) {
      return `${upperParts[elIdx]} ${upperParts[elIdx + 1]}`
    }
    return upperParts[upperParts.length - 1]
  }).join(' / ')
}

// ─── Toast Container ──────────────────────────────────────────────────────────
function ToastContainer({ toasts }) {
  return (
    <div className="toast-container">
      {toasts.map(t => (
        <div key={t.id} className={`toast ${t.type}`}>
          {t.message}
        </div>
      ))}
    </div>
  )
}

// ─── Edit Modal ───────────────────────────────────────────────────────────────
function EditModal({ seance, role, unites, salles, creneaux, professeurs, onClose, onSave, onDelete }) {
  const [uniteId, setUniteId] = useState(seance.unite_id || '')
  const [creneauId, setCreneauId] = useState(seance.creneau_id)
  const [salleId, setSalleId] = useState(seance.salle_id || '')
  const [profId, setProfId] = useState(seance.professeurs?.[0]?.prof_id || '')
  const [mode, setMode] = useState(seance.mode || 'presentiel')
  const [nature, setNature] = useState(seance.nature || 'bloc')
  const [statut, setStatut] = useState(seance.statut || 'brouillon')
  const [loading, setLoading] = useState(false)

  // Groupes de la séance et formateurs affectés à ces groupes.
  const groupeIdsSeance = useMemo(
    () => new Set((seance.groupes || []).map(g => g.groupe_id)),
    [seance]
  )

  const profsPourGroupe = useMemo(() => {
    const actifs = (professeurs || []).filter(p => p.actif !== false)
    if (groupeIdsSeance.size === 0) return actifs
    return actifs.filter(p =>
      (p.affectations || []).some(a => groupeIdsSeance.has(a.groupe_id)) ||
      (seance.professeurs || []).some(x => x.prof_id === p.id)
    )
  }, [professeurs, groupeIdsSeance, seance])

  // Modules que le formateur choisi enseigne à ces groupes.
  // Un formateur sans affectation (données historiques) n'impose pas de filtre.
  const modulesDuProf = useMemo(() => {
    if (!profId) return null
    const prof = (professeurs || []).find(p => p.id === +profId)
    if (!prof) return null
    const modules = new Set(
      (prof.affectations || [])
        .filter(a => groupeIdsSeance.has(a.groupe_id))
        .map(a => a.module_id)
    )
    return modules.size > 0 ? modules : null
  }, [profId, professeurs, groupeIdsSeance])

  // Filter modules relevant to this group/filiere, then to the chosen formateur.
  const relevantUnites = useMemo(() => {
    if (!unites || unites.length === 0) return []
    const gCode = seance.groupes?.[0]?.groupe_code
    let match = unites
    if (gCode) {
      const filtered = unites.filter(u => {
        const codes = Array.isArray(u.groupes) ? u.groupes.map(g => g.code) : []
        return codes.includes(gCode) || u.filiere_code === seance.filiere_code
      })
      if (filtered.length > 0) match = filtered
    }
    if (modulesDuProf) {
      match = match.filter(u => modulesDuProf.has(u.module_id))
    }
    return match
  }, [unites, seance, modulesDuProf])

  // Le module sélectionné doit rester dans la liste filtrée par le formateur.
  useEffect(() => {
    if (relevantUnites.length === 0) return
    const stillValid = relevantUnites.some(u => String(u.id) === String(uniteId))
    if (!stillValid) setUniteId(relevantUnites[0].id)
  }, [relevantUnites, uniteId])

  const estManuelle = seance.origine === 'manuelle'
  const estVerrouillee = Boolean(seance.verrouillee)

  const handleSave = async () => {
    setLoading(true)
    try {
      await apiFetch(`${API}/seances/${seance.id}`, {
        method: 'PUT',
        body: JSON.stringify({
          unite_id: uniteId ? +uniteId : seance.unite_id,
          creneau_id: +creneauId,
          salle_id: (mode === 'presentiel' && salleId) ? +salleId : null,
          professeur_id: profId ? +profId : null,
          mode,
          nature,
          statut,
        })
      })
      onSave('Séance modifiée et verrouillée comme contrainte manuelle')
    } catch (e) {
      alert(e.message)
    } finally {
      setLoading(false)
    }
  }

  const handleUnlock = async () => {
    if (!window.confirm(
      'Rendre cette séance régénérable ?\n\nElle passera en mode automatique non verrouillé et pourra être replacée lors de la prochaine génération.'
    )) return
    setLoading(true)
    try {
      await apiFetch(`${API}/seances/${seance.id}/deverrouiller`, { method: 'POST' })
      onSave('Séance déverrouillée — elle pourra être recalculée lors de la prochaine génération')
    } catch (e) {
      alert(e.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, marginBottom: 12 }}>
          <h3 style={{ margin: 0 }}>Modifier la séance</h3>
          {estManuelle ? (
            <span className="manual-badge">Manuelle · Verrouillée</span>
          ) : estVerrouillee ? (
            <span className="lock-badge">Verrouillée</span>
          ) : (
            <span style={{ fontSize: 11, fontWeight: 600, color: '#64748b', background: '#f1f5f9', padding: '2px 7px', borderRadius: 4 }}>
              Automatique
            </span>
          )}
        </div>
        <div style={{ background: '#f8fafc', borderRadius: 8, padding: '12px 16px', marginBottom: 16, fontSize: 13, border: '1px solid #cbd5e1' }}>
          <div>Groupe : <strong>{seance.groupes?.map(g => formatGroupeDisplay(g.groupe_code)).join(', ') || '—'}</strong></div>
          <div style={{ color: '#475569', fontSize: 12, marginTop: 4 }}>
            Filière : <strong>{seance.filiere_nom || seance.filiere_code}</strong>
          </div>
          <div style={{ color: estManuelle || estVerrouillee ? '#3730a3' : '#64748b', fontSize: 11.5, marginTop: 6 }}>
            {estManuelle || estVerrouillee
              ? 'Cette séance est figée : elle sera conservée à l\'identique lors de la génération automatique.'
              : 'Enregistrer une modification sur cette séance la figera comme contrainte manuelle.'}
          </div>
        </div>

        <div className="modal-field">
          <label>Module / Matière</label>
          <select value={uniteId} onChange={e => setUniteId(e.target.value)}>
            {relevantUnites.map(u => (
              <option key={u.id} value={u.id}>
                {u.module_intitule || u.module_nom} ({u.module_code})
              </option>
            ))}
          </select>
          {relevantUnites.length === 0 && (
            <div style={{ fontSize: 11, color: '#b45309', marginTop: 6 }}>
              Aucun module affecté à ce formateur pour ce groupe.
            </div>
          )}
        </div>

        <div className="modal-field">
          <label>Jour et Créneau horaire</label>
          <select value={creneauId} onChange={e => setCreneauId(e.target.value)}>
            {creneaux.map(c => {
              const jourLabel = JOURS.find(j => j.id === c.jour)?.nom || `Jour ${c.jour}`
              const horaire = getSlotHoraire(c.jour, c.numero_seance)
              return (
                <option key={c.id} value={c.id}>
                  {jourLabel} — Séance {c.numero_seance} ({horaire})
                </option>
              )
            })}
          </select>
        </div>

        <div className="modal-field">
          <label>Formateur</label>
          <SearchableSelect
            value={profId}
            onChange={setProfId}
            options={[
              { value: '', label: '— Aucun / Garder actuel —' },
              ...profsPourGroupe.map(p => ({ value: p.id, label: p.nom_complet })),
            ]}
            placeholder={
              profsPourGroupe.length === 0
                ? 'Aucun formateur affecté à ce groupe'
                : 'Rechercher un formateur…'
            }
          />
          {profsPourGroupe.length === 0 && (
            <div style={{ fontSize: 11, color: '#b45309', marginTop: 6, lineHeight: 1.5 }}>
              Aucun formateur n'est affecté à ce groupe. Ajoutez une affectation
              dans l'onglet <strong>Affectations</strong>.
            </div>
          )}
        </div>

        <div className="modal-field">
          <label>Mode de formation</label>
          <select value={mode} onChange={e => setMode(e.target.value)}>
            <option value="presentiel">Présentiel</option>
            <option value="distance">À distance (TEAM)</option>
          </select>
        </div>

        {mode === 'presentiel' && (
          <div className="modal-field">
            <label>Salle</label>
            <select value={salleId} onChange={e => setSalleId(e.target.value)}>
              <option value="">— Sélectionner une salle —</option>
              {salles.map(s => (
                <option key={s.id} value={s.id}>{s.nom} ({s.type_code})</option>
              ))}
            </select>
          </div>
        )}

        <div className="modal-field">
          <label>Type de séance</label>
          <select value={nature} onChange={e => setNature(e.target.value)}>
            <option value="bloc">Cours (bloc de 5 h)</option>
            <option value="simple">Cours (séance de 2,5 h)</option>
            <option value="examen">EFM — Examen de fin de module</option>
          </select>
        </div>

        <div className="modal-field">
          <label>Statut</label>
          <select value={statut} onChange={e => setStatut(e.target.value)}>
            <option value="brouillon">Brouillon</option>
            <option value="valide">Validé</option>
          </select>
        </div>

        <div className="modal-actions" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn btn-danger"
              onClick={() => onDelete(seance)}
              disabled={loading}
            >
              Supprimer la séance
            </button>
            {role === 'admin' && (estManuelle || estVerrouillee) && (
              <button
                type="button"
                className="btn btn-warning"
                onClick={handleUnlock}
                disabled={loading}
                title="Retirer le verrouillage manuel pour permettre à la génération automatique de replacer cette séance"
              >
                Rendre régénérable
              </button>
            )}
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="btn btn-ghost" onClick={onClose}>Annuler</button>
            <button type="button" className="btn btn-primary" onClick={handleSave} disabled={loading}>
              {loading ? 'Enregistrement…' : 'Enregistrer les modifications'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

// ─── Add Session Modal ────────────────────────────────────────────────────────
function AddModal({ prefill, semaine, unites, salles, creneaux, professeurs, groupes, onClose, onSave }) {
  const [groupeId, setGroupeId] = useState(prefill?.groupe?.id || (groupes?.[0]?.id || ''))
  const [uniteId, setUniteId] = useState('')
  const [creneauId, setCreneauId] = useState(prefill?.creneauId || (creneaux?.[0]?.id || ''))
  const [salleId, setSalleId] = useState('')
  const [profId, setProfId] = useState('')
  const [mode, setMode] = useState('presentiel')
  const [loading, setLoading] = useState(false)

  const selectedGroupe = useMemo(() => {
    return groupes.find(g => g.id === +groupeId) || prefill?.groupe
  }, [groupes, groupeId, prefill])

  // Seuls les formateurs affectés à ce groupe sont proposés.
  const profsPourGroupe = useMemo(() => {
    const actifs = (professeurs || []).filter(p => p.actif !== false)
    if (!selectedGroupe?.id) return actifs
    return actifs.filter(p =>
      (p.affectations || []).some(a => a.groupe_id === selectedGroupe.id)
    )
  }, [professeurs, selectedGroupe])

  // Modules que ce formateur enseigne à ce groupe (via les affectations).
  const modulesDuProf = useMemo(() => {
    if (!profId || !selectedGroupe?.id) return null
    const prof = (professeurs || []).find(p => p.id === +profId)
    if (!prof) return new Set()
    return new Set(
      (prof.affectations || [])
        .filter(a => a.groupe_id === selectedGroupe.id)
        .map(a => a.module_id)
    )
  }, [profId, professeurs, selectedGroupe])

  // Filter unites for the chosen group, then for the chosen formateur.
  const filteredUnites = useMemo(() => {
    if (!selectedGroupe?.code) return unites
    const gCode = selectedGroupe.code
    const relevant = unites.filter(u => {
      const codes = Array.isArray(u.groupes) ? u.groupes.map(g => g.code) : []
      const correspondGroupe = codes.includes(gCode) ||
        u.filiere_code === selectedGroupe.filiere_code
      if (!correspondGroupe) return false
      if (modulesDuProf) return modulesDuProf.has(u.module_id)
      return true
    })
    if (modulesDuProf) return relevant
    return relevant.length > 0 ? relevant : unites
  }, [unites, selectedGroupe, modulesDuProf])

  // Changement de groupe : on repart d'un formateur et d'un module vierges.
  useEffect(() => {
    setProfId('')
  }, [selectedGroupe?.id])

  useEffect(() => {
    if (filteredUnites.length > 0) {
      setUniteId(filteredUnites[0].id)
    } else {
      setUniteId('')
    }
  }, [filteredUnites])

  const handleCreate = async () => {
    if (!uniteId || !creneauId || !groupeId) {
      alert('Veuillez sélectionner un groupe, un module et un créneau')
      return
    }
    setLoading(true)
    try {
      await apiFetch(`${API}/seances`, {
        method: 'POST',
        body: JSON.stringify({
          unite_id: +uniteId,
          semaine_id: semaine.id,
          creneau_id: +creneauId,
          salle_id: (mode === 'presentiel' && salleId) ? +salleId : null,
          mode,
          nature: 'simple',
          groupe_ids: [+groupeId],
          professeur_ids: profId ? [+profId] : [],
        })
      })
      onSave()
    } catch (e) {
      alert(e.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()}>
        <h3>Ajouter une séance</h3>

        <div className="modal-field">
          <label>Groupe</label>
          <select value={groupeId} onChange={e => setGroupeId(e.target.value)}>
            {groupes.map(g => (
              <option key={g.id} value={g.id}>
                {formatGroupeDisplay(g.code)} — {g.filiere_nom || g.filiere_code}
              </option>
            ))}
          </select>
        </div>

        <div className="modal-field">
          <label>Jour et Créneau horaire</label>
          <select value={creneauId} onChange={e => setCreneauId(e.target.value)}>
            {creneaux.map(c => {
              const jourLabel = JOURS.find(j => j.id === c.jour)?.nom || `Jour ${c.jour}`
              const horaire = getSlotHoraire(c.jour, c.numero_seance)
              return (
                <option key={c.id} value={c.id}>
                  {jourLabel} — Séance {c.numero_seance} ({horaire})
                </option>
              )
            })}
          </select>
        </div>

        <div className="modal-field">
          <label>Formateur</label>
          <SearchableSelect
            value={profId}
            onChange={setProfId}
            options={[
              { value: '', label: '— Sélectionner un formateur —' },
              ...profsPourGroupe.map(p => ({ value: p.id, label: p.nom_complet })),
            ]}
            placeholder={
              profsPourGroupe.length === 0
                ? 'Aucun formateur affecté à ce groupe'
                : 'Rechercher un formateur…'
            }
          />
          {profsPourGroupe.length === 0 && (
            <div style={{ fontSize: 11, color: '#b45309', marginTop: 6, lineHeight: 1.5 }}>
              Aucun formateur n'est affecté à ce groupe. Ajoutez une affectation
              dans l'onglet <strong>Affectations</strong>, ou créez la séance sans formateur.
            </div>
          )}
        </div>

        <div className="modal-field">
          <label>Module / Matière</label>
          <select
            value={uniteId}
            onChange={e => setUniteId(e.target.value)}
            disabled={filteredUnites.length === 0}
          >
            {filteredUnites.map(u => (
              <option key={u.id} value={u.id}>
                {u.module_intitule || u.module_nom} ({u.module_code})
              </option>
            ))}
          </select>
          {filteredUnites.length === 0 && (
            <div style={{ fontSize: 11, color: '#b45309', marginTop: 6, lineHeight: 1.5 }}>
              Aucun module affecté à ce formateur pour ce groupe.
              Vérifiez l'onglet <strong>Affectations</strong>.
            </div>
          )}
        </div>

        <div className="modal-field">
          <label>Mode de formation</label>
          <select value={mode} onChange={e => setMode(e.target.value)}>
            <option value="presentiel">Présentiel</option>
            <option value="distance">À distance (TEAM)</option>
          </select>
        </div>

        {mode === 'presentiel' && (
          <div className="modal-field">
            <label>Salle</label>
            <select value={salleId} onChange={e => setSalleId(e.target.value)}>
              <option value="">— Sélectionner une salle —</option>
              {salles.map(s => (
                <option key={s.id} value={s.id}>{s.nom} ({s.type_code})</option>
              ))}
            </select>
          </div>
        )}

        <div className="modal-actions">
          <button type="button" className="btn btn-ghost" onClick={onClose}>Annuler</button>
          <button type="button" className="btn btn-primary" onClick={handleCreate} disabled={loading}>
            {loading ? 'Création…' : 'Créer la séance'}
          </button>
        </div>
      </div>
    </div>
  )
}

// ─── Select Session to Modify Modal ──────────────────────────────────────────
function SelectModifyModal({ seances, groupes, onClose, onSelectSeance }) {
  const [filterGId, setFilterGId] = useState('all')
  const [selectedSeanceId, setSelectedSeanceId] = useState('')

  const availableSeances = useMemo(() => {
    return seances.filter(s => {
      if (filterGId !== 'all' && !s.groupes?.some(g => String(g.groupe_id) === String(filterGId))) {
        return false
      }
      return true
    })
  }, [seances, filterGId])

  useEffect(() => {
    if (availableSeances.length > 0) {
      setSelectedSeanceId(availableSeances[0].id)
    } else {
      setSelectedSeanceId('')
    }
  }, [availableSeances])

  const handleConfirm = () => {
    const s = seances.find(x => x.id === +selectedSeanceId)
    if (s) {
      onSelectSeance(s)
      onClose()
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()}>
        <h3>Sélectionner la séance à modifier</h3>
        <p style={{ fontSize: 13, color: '#64748b', marginTop: -6, marginBottom: 16 }}>
          Choisissez la séance à modifier dans la liste ou cliquez directement dessus dans le tableau :
        </p>

        <div className="modal-field">
          <label>Filtrer par Groupe</label>
          <select value={filterGId} onChange={e => setFilterGId(e.target.value)}>
            <option value="all">Tous les groupes ({seances.length} séances)</option>
            {groupes.map(g => (
              <option key={g.id} value={g.id}>
                {formatGroupeDisplay(g.code)} — {g.filiere_nom || g.filiere_code}
              </option>
            ))}
          </select>
        </div>

        <div className="modal-field">
          <label>Séance ({availableSeances.length} trouvée(s))</label>
          <select
            value={selectedSeanceId}
            onChange={e => setSelectedSeanceId(e.target.value)}
            style={{ height: 42 }}
          >
            {availableSeances.length === 0 ? (
              <option value="">Aucune séance trouvée</option>
            ) : (
              availableSeances.map(s => {
                const jourNom = JOURS.find(j => j.id === s.jour)?.nom || `Jour ${s.jour}`
                const horaire = getSlotHoraire(s.jour, s.numero_seance)
                const gLabel = s.groupes?.map(g => formatGroupeDisplay(g.groupe_code)).join(', ') || ''
                const pLabel = s.professeurs?.map(p => p.prof_nom).join(', ') || 'Sans formateur'
                return (
                  <option key={s.id} value={s.id}>
                    {gLabel} | {jourNom} S{s.numero_seance} ({horaire}) : {s.module_intitule || s.module_code} ({pLabel})
                  </option>
                )
              })
            )}
          </select>
        </div>

        <div className="modal-actions">
          <button type="button" className="btn btn-ghost" onClick={onClose}>Annuler</button>
          <button
            type="button"
            className="btn btn-primary"
            onClick={handleConfirm}
            disabled={!selectedSeanceId}
          >
            Ouvrir la modification
          </button>
        </div>
      </div>
    </div>
  )
}

// ─── Modal Créer / Modifier Groupe ───────────────────────────────────────────
function GroupeModal({ groupe, filieres, onClose, onSave }) {
  const isEdit = Boolean(groupe?.id)
  const [code, setCode] = useState(groupe?.code || '')
  const [filiereId, setFiliereId] = useState(groupe?.filiere_id || (filieres?.[0]?.id || ''))
  const [anneeEtude, setAnneeEtude] = useState(groupe?.annee_etude || 1)
  const [effectif, setEffectif] = useState(groupe?.effectif ?? 25)
  const [regime, setRegime] = useState(groupe?.regime || 'CDJ')
  const [modeFormation, setModeFormation] = useState(groupe?.mode_formation || 'presentiel')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!filiereId && filieres.length > 0) {
      setFiliereId(filieres[0].id)
    }
  }, [filieres, filiereId])

  const handleSubmit = async (e) => {
    e?.preventDefault()
    if (!code.trim()) {
      setError('Veuillez saisir le code du groupe (ex: DEV105, ID201)')
      return
    }
    if (!filiereId) {
      setError('Veuillez sélectionner une filière')
      return
    }

    setLoading(true)
    setError('')
    try {
      const payload = {
        code: code.trim().toUpperCase(),
        filiere_id: +filiereId,
        annee_etude: +anneeEtude,
        effectif: +effectif,
        regime,
        mode_formation: modeFormation,
      }

      let res
      if (isEdit) {
        res = await apiFetch(`${API}/groupes/${groupe.id}`, {
          method: 'PUT',
          body: JSON.stringify(payload)
        })
      } else {
        res = await apiFetch(`${API}/groupes`, {
          method: 'POST',
          body: JSON.stringify(payload)
        })
      }
      onSave(res, isEdit)
    } catch (err) {
      setError(err.message || 'Une erreur est survenue')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()} style={{ maxWidth: 520 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 20 }}>
          <h3 style={{ margin: 0, fontSize: 18, color: '#0f2d5e' }}>
            {isEdit ? `Modifier le groupe ${groupe.code}` : 'Ajouter un Nouveau Groupe'}
          </h3>
          <button
            onClick={onClose}
            type="button"
            style={{ fontSize: 20, color: '#94a3b8', background: 'none', border: 'none', cursor: 'pointer', lineHeight: 1 }}
          >

          </button>
        </div>

        {error && (
          <div className="alert-banner error" style={{ marginBottom: 16 }}>
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="modal-field">
            <label>Code du Groupe * (ex: DEV101, ID201, TSM101)</label>
            <input
              type="text"
              placeholder="Ex: DEV105"
              value={code}
              onChange={e => setCode(e.target.value.toUpperCase())}
              required
              autoFocus
            />
          </div>

          <div className="modal-field">
            <label>Filière *</label>
            <select value={filiereId} onChange={e => setFiliereId(e.target.value)} required>
              {filieres.map(f => (
                <option key={f.id} value={f.id}>
                  {f.intitule} ({f.code})
                </option>
              ))}
            </select>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14 }}>
            <div className="modal-field">
              <label>Année d'étude</label>
              <select value={anneeEtude} onChange={e => setAnneeEtude(e.target.value)}>
                <option value={1}>1ère Année</option>
                <option value={2}>2ème Année</option>
                <option value={3}>3ème Année</option>
              </select>
            </div>

            <div className="modal-field">
              <label>Effectif (stagiaires)</label>
              <input
                type="number"
                min="1"
                max="100"
                value={effectif}
                onChange={e => setEffectif(e.target.value)}
              />
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14 }}>
            <div className="modal-field">
              <label>Régime</label>
              <select value={regime} onChange={e => setRegime(e.target.value)}>
                <option value="CDJ">CDJ (Cours de Jour)</option>
                <option value="CDS">CDS (Cours du Soir)</option>
              </select>
            </div>

            <div className="modal-field">
              <label>Mode de formation</label>
              <select value={modeFormation} onChange={e => setModeFormation(e.target.value)}>
                <option value="presentiel">Présentiel</option>
                <option value="alternance">Alternance</option>
                <option value="hybride">Hybride</option>
              </select>
            </div>
          </div>

          <div className="modal-actions" style={{ marginTop: 24 }}>
            <button type="button" className="btn btn-ghost" onClick={onClose} disabled={loading}>
              Annuler
            </button>
            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading ? 'Enregistrement…' : (isEdit ? 'Enregistrer les modifications' : 'Créer le groupe')}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

// ─── Modal Confirmation Suppression Groupe ──────────────────────────────────
function DeleteGroupeModal({ groupe, onClose, onConfirm, loading }) {
  if (!groupe) return null
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()} style={{ maxWidth: 440 }}>
        <h3 style={{ margin: 0, fontSize: 18, color: '#dc2626', display: 'flex', alignItems: 'center', gap: 8 }}>
          Confirmer la suppression
        </h3>
        <p style={{ margin: '16px 0 8px', fontSize: 14, color: '#334155', lineHeight: 1.5 }}>
          Êtes-vous sûr de vouloir supprimer le groupe <strong>{formatGroupeDisplay(groupe.code)}</strong> ({groupe.filiere_nom || groupe.filiere_code}) ?
        </p>
        <p style={{ margin: '0 0 20px', fontSize: 12, color: '#64748b', background: '#f8fafc', padding: 10, borderRadius: 6, border: '1px solid #e2e8f0', lineHeight: 1.4 }}>
          S'il existe des séances enregistrées pour ce groupe, il sera archivé en toute sécurité sans altérer l'historique de l'emploi du temps.
        </p>
        <div className="modal-actions">
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={loading}>
            Annuler
          </button>
          <button type="button" className="btn btn-danger" onClick={onConfirm} disabled={loading}>
            {loading ? 'Suppression…' : 'Oui, supprimer'}
          </button>
        </div>
      </div>
    </div>
  )
}

// ─── Modal Créer / Modifier Formateur ─────────────────────────────────────────
function ProfesseurModal({ prof, salles = [], onClose, onSave }) {
  const isEdit = Boolean(prof?.id)
  const [nomComplet, setNomComplet] = useState(prof?.nom_complet || '')
  const [matricule, setMatricule] = useState(prof?.matricule || '')
  const [email, setEmail] = useState(prof?.email || '')
  const [statut, setStatut] = useState(prof?.statut || 'permanent')
  const [tauxPresence, setTauxPresence] = useState(prof?.taux_presence ?? 100)
  const [heuresMax, setHeuresMax] = useState(prof?.heures_max_semaine || '')
  const [sallePrefereeMatin, setSallePrefereeMatin] = useState(prof?.salle_preferee_matin_id || '')
  const [sallePrefereeApm, setSallePrefereeApm] = useState(prof?.salle_preferee_apm_id || '')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const handleSubmit = async (e) => {
    e?.preventDefault()
    if (!nomComplet.trim()) {
      setError('Veuillez saisir le nom complet du formateur')
      return
    }

    setLoading(true)
    setError('')
    try {
      const payload = {
        nom_complet: nomComplet.trim().toUpperCase(),
        matricule: matricule.trim(),
        email: email.trim(),
        statut,
        taux_presence: +tauxPresence,
        heures_max_semaine: heuresMax ? +heuresMax : null,
        salle_preferee_matin_id: sallePrefereeMatin ? +sallePrefereeMatin : null,
        salle_preferee_apm_id: sallePrefereeApm ? +sallePrefereeApm : null,
      }

      let res
      if (isEdit) {
        res = await apiFetch(`${API}/professeurs/${prof.id}`, {
          method: 'PUT',
          body: JSON.stringify(payload)
        })
      } else {
        res = await apiFetch(`${API}/professeurs`, {
          method: 'POST',
          body: JSON.stringify(payload)
        })
      }
      onSave(res, isEdit)
    } catch (err) {
      setError(err.message || 'Une erreur est survenue')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()} style={{ maxWidth: 560 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 20 }}>
          <h3 style={{ margin: 0, fontSize: 18, color: '#0f2d5e' }}>
            {isEdit ? `Modifier le Formateur` : 'Ajouter un Formateur'}
          </h3>
          <button
            onClick={onClose}
            type="button"
            style={{ fontSize: 20, color: '#94a3b8', background: 'none', border: 'none', cursor: 'pointer', lineHeight: 1 }}
          >

          </button>
        </div>

        {error && (
          <div className="alert-banner error" style={{ marginBottom: 16 }}>
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="modal-field">
            <label>Nom Complet du Formateur *</label>
            <input
              type="text"
              placeholder="Ex: MOHAMMED BENALI"
              value={nomComplet}
              onChange={e => setNomComplet(e.target.value.toUpperCase())}
              required
              autoFocus
            />
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14 }}>
            <div className="modal-field">
              <label>Matricule (optionnel, auto si vide)</label>
              <input
                type="text"
                placeholder="Ex: 10452"
                value={matricule}
                onChange={e => setMatricule(e.target.value)}
              />
            </div>

            <div className="modal-field">
              <label>Statut</label>
              <select value={statut} onChange={e => setStatut(e.target.value)}>
                <option value="permanent">Permanent</option>
                <option value="vacataire">Vacataire</option>
              </select>
            </div>
          </div>

          <div className="modal-field">
            <label>Email professionnel</label>
            <input
              type="email"
              placeholder="Ex: m.benali@ofppt.ma"
              value={email}
              onChange={e => setEmail(e.target.value)}
            />
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14 }}>
            <div className="modal-field">
              <label>Taux de Présence (%)</label>
              <input
                type="number"
                min="0"
                max="100"
                value={tauxPresence}
                onChange={e => setTauxPresence(e.target.value)}
              />
            </div>

            <div className="modal-field">
              <label>Heures max / semaine</label>
              <input
                type="number"
                placeholder="Ex: 20 (optionnel)"
                value={heuresMax}
                onChange={e => setHeuresMax(e.target.value)}
              />
            </div>
          </div>

          <div style={{
            marginTop: 4,
            marginBottom: 16,
            padding: '10px 12px',
            background: '#f8fafc',
            border: '1px solid #e2e8f0',
            borderRadius: 8,
            fontSize: 12,
            color: '#475569'
          }}>
            Salles préférées : le planificateur privilégie la salle du matin (AM) pour les créneaux 1 et 2,
            et la salle de l'après-midi (PM) pour les créneaux 3 et 4.
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14 }}>
            <div className="modal-field">
              <label>Salle préférée — Matin (AM)</label>
              <select value={sallePrefereeMatin} onChange={e => setSallePrefereeMatin(e.target.value)}>
                <option value="">— Aucune préférence —</option>
                {salles.map(s => (
                  <option key={s.id} value={s.id}>{s.nom} ({s.type_code})</option>
                ))}
              </select>
            </div>

            <div className="modal-field">
              <label>Salle préférée — Après-midi (PM)</label>
              <select value={sallePrefereeApm} onChange={e => setSallePrefereeApm(e.target.value)}>
                <option value="">— Aucune préférence —</option>
                {salles.map(s => (
                  <option key={s.id} value={s.id}>{s.nom} ({s.type_code})</option>
                ))}
              </select>
            </div>
          </div>

          <div style={{
            marginTop: 4,
            padding: '12px 14px',
            background: '#eff6ff',
            border: '1px solid #bfdbfe',
            borderRadius: 8,
            fontSize: 12,
            color: '#1e3a8a',
            lineHeight: 1.55
          }}>
            <strong>Modules et groupes</strong><br />
            Les modules enseignés et les groupes associés se gèrent désormais dans
            l'onglet <strong>Affectations</strong> (Groupe + Module → Formateur).
            La génération de l'emploi du temps s'appuie sur ces affectations.
          </div>

          <div className="modal-actions" style={{ marginTop: 24 }}>
            <button type="button" className="btn btn-ghost" onClick={onClose} disabled={loading}>
              Annuler
            </button>
            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading ? 'Enregistrement…' : (isEdit ? 'Enregistrer les modifications' : 'Créer le formateur')}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

// ─── Modal Confirmation Suppression Formateur ────────────────────────────────
function DeleteProfesseurModal({ prof, onClose, onConfirm, loading }) {
  if (!prof) return null
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()} style={{ maxWidth: 440 }}>
        <h3 style={{ margin: 0, fontSize: 18, color: '#dc2626', display: 'flex', alignItems: 'center', gap: 8 }}>
          Confirmer la suppression
        </h3>
        <p style={{ margin: '16px 0 8px', fontSize: 14, color: '#334155', lineHeight: 1.5 }}>
          Êtes-vous sûr de vouloir supprimer le formateur <strong>{prof.nom_complet}</strong> (Mle: {prof.matricule || '—'}) ?
        </p>
        <p style={{ margin: '0 0 20px', fontSize: 12, color: '#64748b', background: '#f8fafc', padding: 10, borderRadius: 6, border: '1px solid #e2e8f0', lineHeight: 1.4 }}>
          S'il a déjà des séances planifiées dans les emplois du temps, il sera désactivé en toute sécurité pour préserver l'historique pédagogique.
        </p>
        <div className="modal-actions">
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={loading}>
            Annuler
          </button>
          <button type="button" className="btn btn-danger" onClick={onConfirm} disabled={loading}>
            {loading ? 'Suppression…' : 'Oui, supprimer'}
          </button>
        </div>
      </div>
    </div>
  )
}

// ─── Modal Affecter un formateur / définir un besoin ─────────────────────────
function AffectationModal({ row, professeurs = [], onClose, onSave }) {
  const [mode, setMode] = useState(
    row?.besoinOuvert || (row?.affectations || []).length > 0 ? 'assign' : 'open'
  )
  const [profId, setProfId] = useState('')
  const [statut, setStatut] = useState(row?.besoinOuvert?.statut || 'a_pourvoir')
  const [notes, setNotes] = useState(row?.besoinOuvert?.notes || '')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  if (!row) return null

  const dejaAffectes = new Set((row.affectations || []).map(a => a.professeur_id))
  const candidats = professeurs.filter(p => p.actif !== false && !dejaAffectes.has(p.id))

  const handleSubmit = async (e) => {
    e?.preventDefault()
    if (mode === 'assign' && !profId) {
      setError('Veuillez sélectionner un formateur.')
      return
    }
    setLoading(true)
    setError('')
    try {
      let res
      if (mode === 'assign') {
        if (row.besoinOuvert) {
          res = await apiFetch(`${API}/affectations/${row.besoinOuvert.id}`, {
            method: 'PATCH',
            body: JSON.stringify({ professeur_id: +profId }),
          })
        } else {
          res = await apiFetch(`${API}/affectations`, {
            method: 'POST',
            body: JSON.stringify({
              professeur_id: +profId,
              module_id: row.module.id,
              groupe_id: row.groupe.id,
            }),
          })
        }
      } else if (row.besoinOuvert) {
        res = await apiFetch(`${API}/affectations/${row.besoinOuvert.id}`, {
          method: 'PATCH',
          body: JSON.stringify({ statut, notes }),
        })
      } else {
        res = await apiFetch(`${API}/affectations`, {
          method: 'POST',
          body: JSON.stringify({
            module_id: row.module.id,
            groupe_id: row.groupe.id,
            statut,
            notes,
          }),
        })
      }
      onSave(res)
    } catch (err) {
      setError(err.message || 'Une erreur est survenue')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()} style={{ maxWidth: 540 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 20 }}>
          <h3 style={{ margin: 0, fontSize: 18, color: '#0f2d5e' }}>
            {row.besoinOuvert
              ? 'Compléter le besoin'
              : (row.affectations || []).length > 0
                ? 'Affecter un formateur'
                : 'Définir le besoin'}
          </h3>
          <button
            onClick={onClose}
            type="button"
            style={{ fontSize: 20, color: '#94a3b8', background: 'none', border: 'none', cursor: 'pointer', lineHeight: 1 }}
          >
            ×
          </button>
        </div>

        {error && (
          <div className="alert-banner error" style={{ marginBottom: 16 }}>
            <span>{error}</span>
          </div>
        )}

        <div style={{
          display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10,
          background: '#f8fafc', border: '1px solid #e2e8f0',
          borderRadius: 8, padding: '12px 14px', marginBottom: 18
        }}>
          <div>
            <div style={{ fontSize: 11, color: '#64748b', fontWeight: 600, textTransform: 'uppercase' }}>Groupe</div>
            <div style={{ fontSize: 14, color: '#0f2d5e', fontWeight: 700 }}>{row.groupe.code}</div>
            <div style={{ fontSize: 11, color: '#64748b' }}>{row.filiere?.code || '—'}</div>
          </div>
          <div>
            <div style={{ fontSize: 11, color: '#64748b', fontWeight: 600, textTransform: 'uppercase' }}>Module</div>
            <div style={{ fontSize: 14, color: '#0f2d5e', fontWeight: 700 }}>{row.module.code}</div>
            <div style={{ fontSize: 11, color: '#64748b' }}>{row.module.intitule}</div>
          </div>
          <div>
            <div style={{ fontSize: 11, color: '#64748b', fontWeight: 600, textTransform: 'uppercase' }}>Heures / sem.</div>
            <div style={{ fontSize: 14, color: '#1d4ed8', fontWeight: 700 }}>
              {row.module.heures_hebdomadaires != null ? `${row.module.heures_hebdomadaires} h` : '—'}
            </div>
          </div>
          {row.besoinOuvert && (
            <div style={{ alignSelf: 'center' }}>
              <span style={{
                background: '#fffbeb', color: '#b45309', border: '1px solid #fde68a',
                borderRadius: 20, padding: '3px 10px', fontSize: 11, fontWeight: 700
              }}>
                {row.besoinOuvert.statut === 'vacataire_a_recruter' ? 'Vacataire à recruter' : 'Poste à pourvoir'}
              </span>
            </div>
          )}
          {row.horsFiliere && (
            <div style={{ fontSize: 11, color: '#b45309', fontWeight: 600, alignSelf: 'center' }}>
              Module hors filière
            </div>
          )}
        </div>

        <form onSubmit={handleSubmit}>
          <div className="modal-field">
            <label>Décision</label>
            <select value={mode} onChange={e => setMode(e.target.value)}>
              <option value="assign">Nommer un formateur</option>
              <option value="open">Laisser le poste à pourvoir</option>
            </select>
          </div>

          {mode === 'assign' ? (
            <div className="modal-field">
              <label>Formateur *</label>
              <select
                value={profId}
                onChange={e => setProfId(e.target.value)}
                required
                autoFocus
              >
                <option value="">— Sélectionner un formateur —</option>
                {candidats.map(p => (
                  <option key={p.id} value={p.id}>
                    {p.nom_complet}{p.matricule ? ` (${p.matricule})` : ''}
                  </option>
                ))}
              </select>
              {candidats.length === 0 && (
                <div style={{ fontSize: 11, color: '#b45309', marginTop: 6 }}>
                  Tous les formateurs actifs sont déjà affectés à ce couple groupe + module.
                </div>
              )}
              <div style={{ fontSize: 11, color: '#64748b', marginTop: 6, lineHeight: 1.5 }}>
                Le formateur enseignera ce module à ce groupe. Les séances sont
                planifiées même si aucun formateur n'est encore nommé.
              </div>
            </div>
          ) : (
            <>
              <div className="modal-field">
                <label>Statut du besoin</label>
                <select value={statut} onChange={e => setStatut(e.target.value)}>
                  <option value="a_pourvoir">Poste à pourvoir</option>
                  <option value="vacataire_a_recruter">Vacataire à recruter</option>
                </select>
              </div>
              <div className="modal-field">
                <label>Notes / commentaire</label>
                <input
                  type="text"
                  placeholder="Ex: recrutement en cours, profil recherché…"
                  value={notes}
                  onChange={e => setNotes(e.target.value)}
                  maxLength={255}
                />
              </div>
              <div style={{
                fontSize: 11, color: '#1e3a8a', background: '#eff6ff',
                border: '1px solid #bfdbfe', borderRadius: 8,
                padding: '10px 12px', lineHeight: 1.5
              }}>
                Le besoin est enregistré sans formateur : la génération continuera
                à planifier les séances de ce module pour le groupe. Vous pourrez
                nommer un formateur plus tard.
              </div>
            </>
          )}

          <div className="modal-actions" style={{ marginTop: 24 }}>
            <button type="button" className="btn btn-ghost" onClick={onClose} disabled={loading}>
              Annuler
            </button>
            <button
              type="submit"
              className="btn btn-primary"
              disabled={loading || (mode === 'assign' && candidats.length === 0)}
            >
              {loading ? 'Enregistrement…' : (mode === 'assign' ? 'Affecter' : 'Enregistrer le besoin')}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

// ─── Modal Nouveau couple Groupe + Module ────────────────────────────────────
function NouvelleAffectationModal({ groupes = [], modules = [], professeurs = [], onClose, onSave }) {
  const [groupeId, setGroupeId] = useState('')
  const [moduleId, setModuleId] = useState('')
  const [mode, setMode] = useState('assign')
  const [profId, setProfId] = useState('')
  const [statut, setStatut] = useState('a_pourvoir')
  const [notes, setNotes] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const groupesActifs = [...groupes]
    .filter(g => g.actif !== false)
    .sort((a, b) => (a.code || '').localeCompare(b.code || '', undefined, { numeric: true }))
  const modulesTries = [...modules]
    .sort((a, b) => (a.code || '').localeCompare(b.code || '', undefined, { numeric: true }))
  const candidats = professeurs.filter(p => p.actif !== false)

  const groupe = groupesActifs.find(g => String(g.id) === String(groupeId))
  const module = modulesTries.find(m => String(m.id) === String(moduleId))

  const handleSubmit = async (e) => {
    e?.preventDefault()
    if (!groupeId) {
      setError('Veuillez sélectionner un groupe.')
      return
    }
    if (!moduleId) {
      setError('Veuillez sélectionner un module.')
      return
    }
    if (mode === 'assign' && !profId) {
      setError('Veuillez sélectionner un formateur.')
      return
    }
    setLoading(true)
    setError('')
    try {
      const payload = {
        groupe_id: +groupeId,
        module_id: +moduleId,
      }
      if (mode === 'assign') {
        payload.professeur_id = +profId
      } else {
        payload.statut = statut
        payload.notes = notes
      }
      const res = await apiFetch(`${API}/affectations`, {
        method: 'POST',
        body: JSON.stringify(payload),
      })
      onSave(res)
    } catch (err) {
      setError(err.message || 'Une erreur est survenue')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()} style={{ maxWidth: 560 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 20 }}>
          <h3 style={{ margin: 0, fontSize: 18, color: '#0f2d5e' }}>
            Nouveau couple Groupe + Module
          </h3>
          <button
            onClick={onClose}
            type="button"
            style={{ fontSize: 20, color: '#94a3b8', background: 'none', border: 'none', cursor: 'pointer', lineHeight: 1 }}
          >
            ×
          </button>
        </div>

        {error && (
          <div className="alert-banner error" style={{ marginBottom: 16 }}>
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="modal-field">
            <label>Groupe *</label>
            <select value={groupeId} onChange={e => setGroupeId(e.target.value)} required autoFocus>
              <option value="">— Sélectionner un groupe —</option>
              {groupesActifs.map(g => (
                <option key={g.id} value={g.id}>
                  {g.code}{g.filiere_code ? ` — ${g.filiere_code}` : ''}
                </option>
              ))}
            </select>
          </div>

          <div className="modal-field">
            <label>Module *</label>
            <select value={moduleId} onChange={e => setModuleId(e.target.value)} required>
              <option value="">— Sélectionner un module —</option>
              {modulesTries.map(m => (
                <option key={m.id} value={m.id}>
                  {m.code} — {m.intitule}
                  {m.heures_hebdomadaires != null ? ` (${m.heures_hebdomadaires} h/sem.)` : ''}
                </option>
              ))}
            </select>
          </div>

          {groupe && module && (
            <div style={{
              fontSize: 12, color: '#475569', background: '#f8fafc',
              border: '1px solid #e2e8f0', borderRadius: 8,
              padding: '10px 12px', marginBottom: 16, lineHeight: 1.5
            }}>
              <strong style={{ color: '#0f2d5e' }}>{module.code}</strong> sera enseigné au groupe{' '}
              <strong style={{ color: '#0f2d5e' }}>{groupe.code}</strong>.
              {module.heures_hebdomadaires != null && (
                <> Volume : <strong>{module.heures_hebdomadaires} h / semaine</strong>.</>
              )}
            </div>
          )}

          <div className="modal-field">
            <label>Décision</label>
            <select value={mode} onChange={e => setMode(e.target.value)}>
              <option value="assign">Nommer un formateur</option>
              <option value="open">Laisser le poste à pourvoir</option>
            </select>
          </div>

          {mode === 'assign' ? (
            <div className="modal-field">
              <label>Formateur *</label>
              <select value={profId} onChange={e => setProfId(e.target.value)} required>
                <option value="">— Sélectionner un formateur —</option>
                {candidats.map(p => (
                  <option key={p.id} value={p.id}>
                    {p.nom_complet}{p.matricule ? ` (${p.matricule})` : ''}
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <>
              <div className="modal-field">
                <label>Statut du besoin</label>
                <select value={statut} onChange={e => setStatut(e.target.value)}>
                  <option value="a_pourvoir">Poste à pourvoir</option>
                  <option value="vacataire_a_recruter">Vacataire à recruter</option>
                </select>
              </div>
              <div className="modal-field">
                <label>Notes / commentaire</label>
                <input
                  type="text"
                  placeholder="Ex: recrutement en cours, profil recherché…"
                  value={notes}
                  onChange={e => setNotes(e.target.value)}
                  maxLength={255}
                />
              </div>
            </>
          )}

          <div style={{
            fontSize: 11, color: '#1e3a8a', background: '#eff6ff',
            border: '1px solid #bfdbfe', borderRadius: 8,
            padding: '10px 12px', lineHeight: 1.5
          }}>
            Le couple peut ne pas encore exister dans la filière : il sera créé ici.
            Les séances restent planifiables même sans formateur nommé.
          </div>

          <div className="modal-actions" style={{ marginTop: 24 }}>
            <button type="button" className="btn btn-ghost" onClick={onClose} disabled={loading}>
              Annuler
            </button>
            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading ? 'Enregistrement…' : (mode === 'assign' ? 'Affecter' : 'Enregistrer le besoin')}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

// ─── Modal Confirmation Suppression Affectation ──────────────────────────────
function DeleteAffectationModal({ affectation, onClose, onConfirm, loading }) {
  if (!affectation) return null
  const estBesoinOuvert = !affectation.professeur_id
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()} style={{ maxWidth: 440 }}>
        <h3 style={{ margin: 0, fontSize: 18, color: '#dc2626' }}>
          {estBesoinOuvert ? 'Supprimer le besoin' : 'Retirer le formateur'}
        </h3>
        <p style={{ margin: '16px 0 8px', fontSize: 14, color: '#334155', lineHeight: 1.5 }}>
          {estBesoinOuvert ? (
            <>
              Supprimer le besoin{' '}
              <strong>{affectation.statut_label || 'à pourvoir'}</strong> pour le module{' '}
              <strong>{affectation.module_code}</strong> et le groupe{' '}
              <strong>{affectation.groupe_code}</strong> ?
            </>
          ) : (
            <>
              Retirer <strong>{affectation.professeur_nom}</strong> du module{' '}
              <strong>{affectation.module_code}</strong> pour le groupe{' '}
              <strong>{affectation.groupe_code}</strong> ?
            </>
          )}
        </p>
        <p style={{ margin: '0 0 20px', fontSize: 12, color: '#64748b', background: '#f8fafc', padding: 10, borderRadius: 6, border: '1px solid #e2e8f0', lineHeight: 1.4 }}>
          {estBesoinOuvert
            ? "Le couple module / groupe restera visible et pourra être pourvu plus tard depuis cette page."
            : "Le besoin restera enregistré comme « poste à pourvoir » : les séances seront générées sans formateur tant qu'aucun autre formateur n'est nommé."}
        </p>
        <div className="modal-actions">
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={loading}>
            Annuler
          </button>
          <button type="button" className="btn btn-danger" onClick={onConfirm} disabled={loading}>
            {loading ? 'Suppression…' : (estBesoinOuvert ? 'Oui, supprimer' : 'Oui, retirer')}
          </button>
        </div>
      </div>
    </div>
  )
}

// ─── Modal Créer / Modifier Salle ─────────────────────────────────────────────
function SalleModal({ salle, typesSalles, onClose, onSave }) {
  const isEdit = Boolean(salle?.id)
  const [nom, setNom] = useState(salle?.nom || '')
  const [typeSalleId, setTypeSalleId] = useState(salle?.type_salle_id || (typesSalles?.[0]?.id || ''))
  const [capacite, setCapacite] = useState(salle?.capacite ?? 30)
  const [actif, setActif] = useState(salle?.actif ?? true)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!typeSalleId && typesSalles?.length > 0) {
      setTypeSalleId(typesSalles[0].id)
    }
  }, [typesSalles, typeSalleId])

  const handleSubmit = async (e) => {
    e?.preventDefault()
    if (!nom.trim()) {
      setError('Veuillez renseigner le nom de la salle (ex: SC12, SP5, LABO1)')
      return
    }
    if (!typeSalleId) {
      setError('Veuillez sélectionner un type de salle')
      return
    }

    setLoading(true)
    setError('')
    try {
      const payload = {
        nom: nom.trim().toUpperCase(),
        type_salle_id: +typeSalleId,
        capacite: +capacite,
        actif,
      }

      let res
      if (isEdit) {
        res = await apiFetch(`${API}/salles/${salle.id}`, {
          method: 'PUT',
          body: JSON.stringify(payload)
        })
      } else {
        res = await apiFetch(`${API}/salles`, {
          method: 'POST',
          body: JSON.stringify(payload)
        })
      }
      onSave(res, isEdit)
    } catch (err) {
      setError(err.message || 'Une erreur est survenue')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()} style={{ maxWidth: 460 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 20 }}>
          <h3 style={{ margin: 0, fontSize: 18, color: '#0f2d5e' }}>
            {isEdit ? `Modifier la Salle ${salle.nom}` : 'Ajouter une Salle'}
          </h3>
          <button
            onClick={onClose}
            type="button"
            style={{ fontSize: 20, color: '#94a3b8', background: 'none', border: 'none', cursor: 'pointer', lineHeight: 1 }}
          >

          </button>
        </div>

        {error && (
          <div className="alert-banner error" style={{ marginBottom: 16 }}>
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="modal-field">
            <label>Nom ou Numéro de la Salle * (ex: SC1, SP3, LABO2)</label>
            <input
              type="text"
              placeholder="Ex: SC12"
              value={nom}
              onChange={e => setNom(e.target.value.toUpperCase())}
              required
              autoFocus
            />
          </div>

          <div className="modal-field">
            <label>Type de Salle *</label>
            <select value={typeSalleId} onChange={e => setTypeSalleId(e.target.value)} required>
              {typesSalles?.map(t => (
                <option key={t.id} value={t.id}>
                  {t.libelle} ({t.code})
                </option>
              ))}
            </select>
          </div>

          <div className="modal-field">
            <label>Capacité (nombre de places)</label>
            <input
              type="number"
              min="1"
              max="200"
              value={capacite}
              onChange={e => setCapacite(e.target.value)}
            />
          </div>

          <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: '#334155', marginBottom: 8 }}>
            <input
              type="checkbox"
              checked={actif}
              onChange={e => setActif(e.target.checked)}
              style={{ width: 16, height: 16, cursor: 'pointer' }}
            />
            Salle active (disponible pour la planification)
          </label>

          <div className="modal-actions" style={{ marginTop: 24 }}>
            <button type="button" className="btn btn-ghost" onClick={onClose} disabled={loading}>
              Annuler
            </button>
            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading ? 'Enregistrement…' : (isEdit ? 'Enregistrer les modifications' : 'Créer la salle')}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

// ─── Modal Confirmation Suppression Salle ────────────────────────────────────
function DeleteSalleModal({ salle, onClose, onConfirm, loading }) {
  if (!salle) return null
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()} style={{ maxWidth: 440 }}>
        <h3 style={{ margin: 0, fontSize: 18, color: '#dc2626', display: 'flex', alignItems: 'center', gap: 8 }}>
          Confirmer la suppression
        </h3>
        <p style={{ margin: '16px 0 8px', fontSize: 14, color: '#334155', lineHeight: 1.5 }}>
          Êtes-vous sûr de vouloir supprimer la salle <strong>{salle.nom}</strong> ({salle.type_libelle || salle.type_code}) ?
        </p>
        <p style={{ margin: '0 0 20px', fontSize: 12, color: '#64748b', background: '#f8fafc', padding: 10, borderRadius: 6, border: '1px solid #e2e8f0', lineHeight: 1.4 }}>
          Si des séances passées ou planifiées utilisent cette salle, elle sera archivée en toute sécurité.
        </p>
        <div className="modal-actions">
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={loading}>
            Annuler
          </button>
          <button type="button" className="btn btn-danger" onClick={onConfirm} disabled={loading}>
            {loading ? 'Suppression…' : 'Oui, supprimer'}
          </button>
        </div>
      </div>
    </div>
  )
}

// ─── Modal Créer / Modifier Module ───────────────────────────────────────────
function ModuleModal({ module, modules = [], typesSalles = [], onClose, onSave }) {
  const isEdit = Boolean(module?.id)
  const [code, setCode] = useState(module?.code || '')
  const [intitule, setIntitule] = useState(module?.intitule || '')
  const [typeModule, setTypeModule] = useState(module?.type_module || 'technique')
  const [regional, setRegional] = useState(module?.regional ?? false)
  const [efmFinModule, setEfmFinModule] = useState(module?.efm_fin_module ?? true)
  const [dateEfm, setDateEfm] = useState(module?.date_efm || '')
  const [seances25, setSeances25] = useState(module?.seances_2_5_autorisees ?? true)
  const [heuresHebdo, setHeuresHebdo] = useState(
    module?.heures_hebdomadaires != null ? String(module.heures_hebdomadaires) : '5'
  )
  const [typesCompatibles, setTypesCompatibles] = useState(
    module?.types_salles_ids || module?.types_salles_compatibles || []
  )
  const [prerequisIds, setPrerequisIds] = useState(
    Array.isArray(module?.prerequis_ids)
      ? module.prerequis_ids.map(Number)
      : (module?.prerequis || []).map(p => p.id)
  )
  const [prerequisSearch, setPrerequisSearch] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const toggleType = (id) => {
    setTypesCompatibles(prev =>
      prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id]
    )
  }

  const togglePrerequis = (id) => {
    setPrerequisIds(prev =>
      prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id]
    )
  }

  const modulesPrerequis = modules
    .filter(m => String(m.id) !== String(module?.id))
    .filter(m => {
      const q = prerequisSearch.trim().toLowerCase()
      if (!q) return true
      return (m.code || '').toLowerCase().includes(q)
        || (m.intitule || '').toLowerCase().includes(q)
    })

  const handleSubmit = async (e) => {
    e?.preventDefault()
    if (!code.trim()) {
      setError('Veuillez saisir le code du module (ex: M101, EGTS101)')
      return
    }
    if (!intitule.trim()) {
      setError("Veuillez saisir l'intitulé du module")
      return
    }
    setLoading(true)
    setError('')
    try {
      const payload = {
        code: code.trim().toUpperCase(),
        intitule: intitule.trim(),
        type_module: typeModule,
        regional,
        efm_fin_module: efmFinModule,
        date_efm: dateEfm || null,
        seances_2_5_autorisees: seances25,
        heures_hebdomadaires: heuresHebdo === '' ? 0 : +heuresHebdo,
        types_salles_compatibles: typesCompatibles.map(Number),
        prerequis_ids: prerequisIds.map(Number),
      }
      const res = isEdit
        ? await apiFetch(`${API}/modules/${module.id}`, { method: 'PUT', body: JSON.stringify(payload) })
        : await apiFetch(`${API}/modules`, { method: 'POST', body: JSON.stringify(payload) })
      onSave(res, isEdit)
    } catch (err) {
      setError(err.message || 'Une erreur est survenue')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()} style={{ maxWidth: 520 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 20 }}>
          <h3 style={{ margin: 0, fontSize: 18, color: '#0f2d5e' }}>
            {isEdit ? `Modifier le module ${module.code}` : 'Ajouter un Module'}
          </h3>
          <button onClick={onClose} type="button"
            style={{ fontSize: 20, color: '#94a3b8', background: 'none', border: 'none', cursor: 'pointer', lineHeight: 1 }}>
            ×
          </button>
        </div>

        {error && <div className="alert-banner error" style={{ marginBottom: 16 }}><span>{error}</span></div>}

        <form onSubmit={handleSubmit}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14 }}>
            <div className="modal-field">
              <label>Code Module *</label>
              <input type="text" placeholder="Ex: M101" value={code}
                onChange={e => setCode(e.target.value.toUpperCase())} required autoFocus />
            </div>
            <div className="modal-field">
              <label>Type de module</label>
              <select value={typeModule} onChange={e => setTypeModule(e.target.value)}>
                <option value="technique">Technique (Métier)</option>
                <option value="general">Général (Soft Skills / Langues)</option>
              </select>
            </div>
          </div>

          <div className="modal-field">
            <label>Intitulé du module *</label>
            <input type="text" placeholder="Ex: Développement web" value={intitule}
              onChange={e => setIntitule(e.target.value)} required />
          </div>

          <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: '#334155', marginBottom: 4 }}>
            <input type="checkbox" checked={regional} onChange={e => setRegional(e.target.checked)}
              style={{ width: 16, height: 16, cursor: 'pointer' }} />
            Épreuve régionale (EFM)
          </label>

          <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: '#334155', marginBottom: 4 }}>
            <input type="checkbox" checked={efmFinModule} onChange={e => setEfmFinModule(e.target.checked)}
              style={{ width: 16, height: 16, cursor: 'pointer' }} />
            Marquer la dernière séance comme EFM
          </label>
          <div style={{ fontSize: 11, color: '#64748b', marginBottom: 12, lineHeight: 1.5 }}>
            La dernière séance du module sera affichée « EFM » dans l'emploi du temps
            pour que les stagiaires la repèrent.
          </div>

          <div className="modal-field">
            <label>Date de l'EFM (optionnel)</label>
            <input
              type="date"
              value={dateEfm}
              disabled={!efmFinModule}
              onChange={e => setDateEfm(e.target.value)}
            />
          </div>
          <div style={{ fontSize: 11, color: '#64748b', marginBottom: 12, lineHeight: 1.5 }}>
            Si une date est fixée, le moteur répartit les heures restantes pour
            terminer le module dans cette semaine et place l'EFM ce jour-là.
          </div>

          <label style={{
            display: 'flex', alignItems: 'center', gap: 8, fontSize: 13,
            color: '#334155', marginBottom: 4, cursor: 'pointer'
          }}>
            <input
              type="checkbox"
              checked={seances25}
              onChange={e => setSeances25(e.target.checked)}
              style={{ width: 16, height: 16, cursor: 'pointer' }}
            />
            Autoriser les séances de 2,5 h
          </label>
          <div style={{ fontSize: 11, color: '#64748b', marginBottom: 12, lineHeight: 1.5 }}>
            Activé par défaut : le moteur peut générer des séances isolées de 2,5 h.
            Décochez cette case pour planifier ce module uniquement en blocs de 5 h.
          </div>

          <div className="modal-field">
            <label>Heures par semaine (par groupe) *</label>
            <input
              type="number"
              min="0"
              step="2.5"
              placeholder="Ex: 5"
              value={heuresHebdo}
              onChange={e => setHeuresHebdo(e.target.value)}
              required
            />
            <div style={{ fontSize: 11, color: '#64748b', marginTop: 4, lineHeight: 1.5 }}>
              Volume horaire planifié chaque semaine pour ce module, pour chaque groupe
              qui l'étudie. Les séances sont arrondies à 2,5 h (ou à 5 h si les séances
              de 2,5 h sont désactivées).
            </div>
          </div>

          <div className="modal-field">
            <label>Modules prérequis</label>
            <input
              type="text"
              placeholder="Rechercher un module (code ou intitulé)…"
              value={prerequisSearch}
              onChange={e => setPrerequisSearch(e.target.value)}
              style={{ marginBottom: 8 }}
            />
            <div style={{
              maxHeight: 150, overflowY: 'auto', border: '1px solid #e2e8f0',
              borderRadius: 8, padding: '8px 10px', background: '#f8fafc'
            }}>
              {modulesPrerequis.length === 0 ? (
                <div style={{ fontSize: 12, color: '#94a3b8' }}>Aucun module disponible.</div>
              ) : modulesPrerequis.map(m => (
                <label key={m.id} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: '#334155', padding: '3px 0' }}>
                  <input
                    type="checkbox"
                    checked={prerequisIds.includes(m.id)}
                    onChange={() => togglePrerequis(m.id)}
                    style={{ width: 15, height: 15, cursor: 'pointer' }}
                  />
                  <strong>{m.code}</strong> — {m.intitule}
                </label>
              ))}
            </div>
            <div style={{ fontSize: 11, color: '#64748b', marginTop: 4, lineHeight: 1.5 }}>
              Le moteur planifie ce module après la fin de chacun de ses prérequis.
              Laissez vide pour ne poser aucune contrainte.
            </div>
          </div>

          <div className="modal-field">
            <label>Types de salles compatibles</label>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, padding: '8px 0' }}>
              {typesSalles.map(t => (
                <label key={t.id} style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, color: '#334155' }}>
                  <input type="checkbox" checked={typesCompatibles.includes(t.id)}
                    onChange={() => toggleType(t.id)} style={{ width: 15, height: 15, cursor: 'pointer' }} />
                  {t.libelle} ({t.code})
                </label>
              ))}
            </div>
            <div style={{ fontSize: 11, color: '#64748b' }}>
              Aucune sélection = toutes les salles physiques sont autorisées.
            </div>
          </div>

          <div className="modal-actions" style={{ marginTop: 24 }}>
            <button type="button" className="btn btn-ghost" onClick={onClose} disabled={loading}>Annuler</button>
            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading ? 'Enregistrement…' : (isEdit ? 'Enregistrer les modifications' : 'Créer le module')}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

// ─── Modal Confirmation Suppression Module ──────────────────────────────────
function DeleteModuleModal({ module, onClose, onConfirm, loading }) {
  if (!module) return null
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()} style={{ maxWidth: 440 }}>
        <h3 style={{ margin: 0, fontSize: 18, color: '#dc2626' }}>Confirmer la suppression</h3>
        <p style={{ margin: '16px 0 8px', fontSize: 14, color: '#334155', lineHeight: 1.5 }}>
          Êtes-vous sûr de vouloir supprimer le module <strong>{module.code}</strong> — {module.intitule} ?
        </p>
        <p style={{ margin: '0 0 20px', fontSize: 12, color: '#64748b', background: '#f8fafc', padding: 10, borderRadius: 6, border: '1px solid #e2e8f0', lineHeight: 1.4 }}>
          Un module utilisé par des unités d'enseignement ne peut pas être supprimé.
        </p>
        <div className="modal-actions">
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={loading}>Annuler</button>
          <button type="button" className="btn btn-danger" onClick={onConfirm} disabled={loading}>
            {loading ? 'Suppression…' : 'Oui, supprimer'}
          </button>
        </div>
      </div>
    </div>
  )
}

// ─── Modal Créer / Modifier Filière ──────────────────────────────────────────
function FiliereModal({ filiere, secteurs = [], modules = [], onClose, onSave }) {
  const isEdit = Boolean(filiere?.id)
  const [code, setCode] = useState(filiere?.code || '')
  const [intitule, setIntitule] = useState(filiere?.intitule || '')
  const [secteurId, setSecteurId] = useState(
    filiere?.secteur_id != null
      ? String(filiere.secteur_id)
      : (secteurs?.[0]?.id ? String(secteurs[0].id) : '')
  )
  const [nouveauSecteur, setNouveauSecteur] = useState('')
  const [niveau, setNiveau] = useState(filiere?.niveau || 'TS')
  const [moduleIds, setModuleIds] = useState(
    Array.isArray(filiere?.module_ids)
      ? filiere.module_ids
      : (filiere?.modules || []).map(m => m.id)
  )
  const [moduleSearch, setModuleSearch] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!secteurId && !nouveauSecteur.trim() && secteurs.length > 0) {
      setSecteurId(String(secteurs[0].id))
    }
  }, [secteurs, secteurId, nouveauSecteur])

  const secteurManquant = filiere?.secteur_id != null &&
    !secteurs.some(s => String(s.id) === String(filiere.secteur_id))

  const modulesFiltres = modules.filter(m => {
    const q = moduleSearch.trim().toLowerCase()
    if (!q) return true
    return (m.code || '').toLowerCase().includes(q) ||
      (m.intitule || '').toLowerCase().includes(q)
  })

  const toggleModule = (id) => {
    setModuleIds(prev => prev.includes(id)
      ? prev.filter(x => x !== id)
      : [...prev, id])
  }

  const handleSecteurChange = (value) => {
    setSecteurId(value)
    setNouveauSecteur('')
  }

  const handleNouveauSecteurChange = (value) => {
    setNouveauSecteur(value)
    if (value.trim()) setSecteurId('')
  }

  const handleSubmit = async (e) => {
    e?.preventDefault()
    if (!code.trim() || !intitule.trim()) {
      setError('Le code et l\'intitulé de la filière sont obligatoires')
      return
    }
    if (!secteurId && !nouveauSecteur.trim()) {
      setError('Veuillez sélectionner un secteur ou saisir un nouveau secteur')
      return
    }
    setLoading(true)
    setError('')
    try {
      const payload = {
        code: code.trim().toUpperCase(),
        intitule: intitule.trim(),
        niveau: niveau.trim(),
        module_ids: moduleIds,
      }
      if (nouveauSecteur.trim()) {
        payload.secteur_intitule = nouveauSecteur.trim()
      } else {
        payload.secteur_id = +secteurId
      }
      const res = isEdit
        ? await apiFetch(`${API}/filieres/${filiere.id}`, { method: 'PUT', body: JSON.stringify(payload) })
        : await apiFetch(`${API}/filieres`, { method: 'POST', body: JSON.stringify(payload) })
      onSave(res, isEdit)
    } catch (err) {
      setError(err.message || 'Une erreur est survenue')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()} style={{ maxWidth: 560 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 20 }}>
          <h3 style={{ margin: 0, fontSize: 18, color: '#0f2d5e' }}>
            {isEdit ? `Modifier la filière ${filiere.code}` : 'Ajouter une Filière'}
          </h3>
          <button onClick={onClose} type="button"
            style={{ fontSize: 20, color: '#94a3b8', background: 'none', border: 'none', cursor: 'pointer', lineHeight: 1 }}>
            ×
          </button>
        </div>

        {error && <div className="alert-banner error" style={{ marginBottom: 16 }}><span>{error}</span></div>}

        <form onSubmit={handleSubmit}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14 }}>
            <div className="modal-field">
              <label>Code Filière *</label>
              <input type="text" placeholder="Ex: DIA_DEV_TS" value={code}
                onChange={e => setCode(e.target.value.toUpperCase())} required autoFocus />
            </div>
            <div className="modal-field">
              <label>Niveau</label>
              <input type="text" placeholder="Ex: TS" value={niveau}
                onChange={e => setNiveau(e.target.value)} />
            </div>
          </div>

          <div className="modal-field">
            <label>Intitulé *</label>
            <input type="text" placeholder="Ex: Développement Digital" value={intitule}
              onChange={e => setIntitule(e.target.value)} required />
          </div>

          <div className="modal-field">
            <label>Secteur *</label>
            <select value={secteurId} onChange={e => handleSecteurChange(e.target.value)}>
              <option value="">— Sélectionner un secteur —</option>
              {secteurs.map(s => (
                <option key={s.id} value={s.id}>{s.intitule} ({s.code})</option>
              ))}
              {secteurManquant && (
                <option value={String(filiere.secteur_id)}>
                  {filiere.secteur_nom} ({filiere.secteur_code})
                </option>
              )}
            </select>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, margin: '10px 0 6px' }}>
              <span style={{ fontSize: 12, color: '#64748b' }}>ou créer un nouveau secteur :</span>
            </div>
            <input
              type="text"
              placeholder="Ex: NTIC, Génie Mécanique…"
              value={nouveauSecteur}
              onChange={e => handleNouveauSecteurChange(e.target.value)}
            />
            <div style={{ fontSize: 11, color: '#64748b', marginTop: 4, lineHeight: 1.4 }}>
              Si ce champ est rempli, un nouveau secteur sera créé avec un code généré automatiquement.
            </div>
          </div>

          <div className="modal-field">
            <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <span>Modules enseignés</span>
              <span style={{ fontSize: 11, fontWeight: 600, color: '#1d4ed8' }}>
                {moduleIds.length} sélectionné{moduleIds.length > 1 ? 's' : ''}
              </span>
            </label>
            <input
              type="text"
              placeholder="Rechercher un module (code ou intitulé)…"
              value={moduleSearch}
              onChange={e => setModuleSearch(e.target.value)}
              style={{ marginBottom: 8 }}
            />
            <div style={{
              maxHeight: 200, overflowY: 'auto', border: '1px solid #e2e8f0',
              borderRadius: 8, background: '#f8fafc', padding: '6px 8px'
            }}>
              {modulesFiltres.length === 0 ? (
                <div style={{ padding: 12, fontSize: 12, color: '#94a3b8', textAlign: 'center' }}>
                  Aucun module trouvé
                </div>
              ) : modulesFiltres.map(m => (
                <label key={m.id} style={{
                  display: 'flex', alignItems: 'center', gap: 8, fontSize: 13,
                  color: '#334155', padding: '5px 4px', cursor: 'pointer',
                  borderBottom: '1px solid #eef2f7'
                }}>
                  <input
                    type="checkbox"
                    checked={moduleIds.includes(m.id)}
                    onChange={() => toggleModule(m.id)}
                    style={{ width: 15, height: 15, cursor: 'pointer' }}
                  />
                  <span>
                    <strong style={{ color: '#0f2d5e' }}>{m.code}</strong> — {m.intitule}
                  </span>
                </label>
              ))}
            </div>
            <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
              <button
                type="button"
                className="btn btn-ghost"
                style={{ padding: '4px 10px', fontSize: 11 }}
                onClick={() => setModuleIds(modulesFiltres.map(m => m.id))}
              >
                Tout cocher
              </button>
              <button
                type="button"
                className="btn btn-ghost"
                style={{ padding: '4px 10px', fontSize: 11 }}
                onClick={() => setModuleIds([])}
              >
                Tout décocher
              </button>
            </div>
            <div style={{ fontSize: 11, color: '#64748b', marginTop: 4 }}>
              Cochez les modules dispensés dans cette filière.
            </div>
          </div>

          <div className="modal-actions" style={{ marginTop: 24 }}>
            <button type="button" className="btn btn-ghost" onClick={onClose} disabled={loading}>Annuler</button>
            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading ? 'Enregistrement…' : (isEdit ? 'Enregistrer les modifications' : 'Créer la filière')}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

// ─── Modal Confirmation Suppression Filière ─────────────────────────────────
function DeleteFiliereModal({ filiere, onClose, onConfirm, loading }) {
  if (!filiere) return null
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()} style={{ maxWidth: 440 }}>
        <h3 style={{ margin: 0, fontSize: 18, color: '#dc2626' }}>Confirmer la suppression</h3>
        <p style={{ margin: '16px 0 8px', fontSize: 14, color: '#334155', lineHeight: 1.5 }}>
          Êtes-vous sûr de vouloir supprimer la filière <strong>{filiere.code}</strong> — {filiere.intitule} ?
        </p>
        <p style={{ margin: '0 0 20px', fontSize: 12, color: '#64748b', background: '#f8fafc', padding: 10, borderRadius: 6, border: '1px solid #e2e8f0', lineHeight: 1.4 }}>
          Une filière contenant des groupes ne peut pas être supprimée.
        </p>
        <div className="modal-actions">
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={loading}>Annuler</button>
          <button type="button" className="btn btn-danger" onClick={onConfirm} disabled={loading}>
            {loading ? 'Suppression…' : 'Oui, supprimer'}
          </button>
        </div>
      </div>
    </div>
  )
}

// ─── Modal Créer / Modifier Indisponibilité ──────────────────────────────────
function IndisponibiliteModal({ indispo, groupes, professeurs, semaines, onClose, onSave }) {
  const isEdit = Boolean(indispo?.id)
  const [typeCible, setTypeCible] = useState(indispo?.type_cible || 'groupe')
  const [groupeId, setGroupeId] = useState(indispo?.groupe_id || '')
  const [profId, setProfId] = useState(indispo?.professeur_id || '')
  const [typePeriode, setTypePeriode] = useState(indispo?.type_periode || 'jour')
  const [semaineId, setSemaineId] = useState(indispo?.semaine_id || (semaines?.[0]?.id || ''))
  const [jour, setJour] = useState(indispo?.jour || 1)
  const [dateDebut, setDateDebut] = useState(indispo?.date_debut || '')
  const [dateFin, setDateFin] = useState(indispo?.date_fin || '')
  const [motif, setMotif] = useState(indispo?.motif || '')
  const [actif, setActif] = useState(indispo?.actif ?? true)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!semaineId && semaines && semaines.length > 0) setSemaineId(semaines[0].id)
  }, [semaines, semaineId])

  const handleSubmit = async (e) => {
    e?.preventDefault()
    if (typeCible === 'groupe' && !groupeId) {
      setError('Veuillez sélectionner un groupe.')
      return
    }
    if (typeCible === 'professeur' && !profId) {
      setError('Veuillez sélectionner un formateur.')
      return
    }
    setLoading(true)
    setError('')
    try {
      const payload = {
        type_cible: typeCible,
        type_periode: typePeriode,
        motif: motif.trim(),
        actif,
      }
      if (typeCible === 'groupe') payload.groupe_id = groupeId ? +groupeId : null
      if (typeCible === 'professeur') payload.professeur_id = profId ? +profId : null
      if (typePeriode === 'jour' || typePeriode === 'semaine') payload.semaine_id = semaineId ? +semaineId : null
      if (typePeriode === 'jour') payload.jour = +jour
      if (typePeriode === 'periode') {
        payload.date_debut = dateDebut || null
        payload.date_fin = dateFin || null
      }
      const res = isEdit
        ? await apiFetch(`${API}/indisponibilites/${indispo.id}`, { method: 'PUT', body: JSON.stringify(payload) })
        : await apiFetch(`${API}/indisponibilites`, { method: 'POST', body: JSON.stringify(payload) })
      onSave(res, isEdit)
    } catch (err) {
      setError(err.message || 'Une erreur est survenue')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()} style={{ maxWidth: 560 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 20 }}>
          <h3 style={{ margin: 0, fontSize: 18, color: '#0f2d5e' }}>
            {isEdit ? "Modifier l'indisponibilité" : 'Ajouter une indisponibilité'}
          </h3>
          <button onClick={onClose} type="button"
            style={{ fontSize: 20, color: '#94a3b8', background: 'none', border: 'none', cursor: 'pointer', lineHeight: 1 }}>
            ×
          </button>
        </div>

        {error && <div className="alert-banner error" style={{ marginBottom: 16 }}><span>{error}</span></div>}

        <form onSubmit={handleSubmit}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14 }}>
            <div className="modal-field">
              <label>Cible</label>
              <select value={typeCible} onChange={e => setTypeCible(e.target.value)}>
                <option value="groupe">Groupe</option>
                <option value="professeur">Formateur</option>
                <option value="tous">Tous les groupes</option>
              </select>
            </div>
            <div className="modal-field">
              <label>Type de période</label>
              <select value={typePeriode} onChange={e => setTypePeriode(e.target.value)}>
                <option value="jour">Jour</option>
                <option value="semaine">Semaine</option>
                <option value="periode">Période</option>
              </select>
            </div>
          </div>

          {typeCible === 'groupe' && (
            <div className="modal-field">
              <label>Groupe *</label>
              <select value={groupeId} onChange={e => setGroupeId(e.target.value)} required>
                <option value="">— Sélectionner —</option>
                {groupes.map(g => (
                  <option key={g.id} value={g.id}>{g.code}</option>
                ))}
              </select>
            </div>
          )}

          {typeCible === 'professeur' && (
            <div className="modal-field">
              <label>Formateur *</label>
              <SearchableSelect
                value={profId}
                onChange={setProfId}
                options={professeurs.map(p => ({ value: p.id, label: p.nom_complet }))}
                placeholder="Rechercher un formateur…"
              />
            </div>
          )}

          {(typePeriode === 'jour' || typePeriode === 'semaine') && (
            <div className="modal-field">
              <label>Semaine *</label>
              <select value={semaineId} onChange={e => setSemaineId(e.target.value)} required>
                {semaines.map(s => (
                  <option key={s.id} value={s.id}>Semaine {s.numero}</option>
                ))}
              </select>
            </div>
          )}

          {typePeriode === 'jour' && (
            <div className="modal-field">
              <label>Jour *</label>
              <select value={jour} onChange={e => setJour(e.target.value)}>
                <option value={1}>Lundi</option>
                <option value={2}>Mardi</option>
                <option value={3}>Mercredi</option>
                <option value={4}>Jeudi</option>
                <option value={5}>Vendredi</option>
                <option value={6}>Samedi</option>
              </select>
            </div>
          )}

          {typePeriode === 'periode' && (
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14 }}>
              <div className="modal-field">
                <label>Date de début *</label>
                <input type="date" value={dateDebut} onChange={e => setDateDebut(e.target.value)} required />
              </div>
              <div className="modal-field">
                <label>Date de fin *</label>
                <input type="date" value={dateFin} onChange={e => setDateFin(e.target.value)} required />
              </div>
            </div>
          )}

          <div className="modal-field">
            <label>Motif</label>
            <input type="text" placeholder="Ex: Vacances, Formation, Maladie..." value={motif}
              onChange={e => setMotif(e.target.value)} />
          </div>

          <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: '#334155', marginBottom: 8 }}>
            <input type="checkbox" checked={actif} onChange={e => setActif(e.target.checked)}
              style={{ width: 16, height: 16, cursor: 'pointer' }} />
            Actif
          </label>

          <div className="modal-actions" style={{ marginTop: 24 }}>
            <button type="button" className="btn btn-ghost" onClick={onClose} disabled={loading}>Annuler</button>
            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading ? 'Enregistrement…' : (isEdit ? 'Enregistrer' : 'Créer')}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

function DeleteIndispoModal({ indispo, onClose, onConfirm, loading }) {
  if (!indispo) return null
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={e => e.stopPropagation()} style={{ maxWidth: 440 }}>
        <h3 style={{ margin: 0, fontSize: 18, color: '#dc2626' }}>Confirmer la suppression</h3>
        <p style={{ margin: '16px 0 20px', fontSize: 14, color: '#334155', lineHeight: 1.5 }}>
          Supprimer cette indisponibilité ({indispo.type_cible} — {indispo.type_periode_libelle || indispo.type_periode}) ?
        </p>
        <div className="modal-actions">
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={loading}>Annuler</button>
          <button type="button" className="btn btn-danger" onClick={onConfirm} disabled={loading}>
            {loading ? 'Suppression…' : 'Oui, supprimer'}
          </button>
        </div>
      </div>
    </div>
  )
}

// ─── Main Dashboard ───────────────────────────────────────────────────────────
const DASH_NAV = [
  {
    id: 'emploi',
    label: 'Emploi du temps',
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <rect x="3" y="4" width="18" height="18" rx="2" ry="2" />
        <line x1="16" y1="2" x2="16" y2="6" />
        <line x1="8" y1="2" x2="8" y2="6" />
        <line x1="3" y1="10" x2="21" y2="10" />
      </svg>
    ),
  },
  {
    id: 'groupes',
    label: 'Groupes',
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" />
        <circle cx="9" cy="7" r="4" />
        <path d="M23 21v-2a4 4 0 0 0-3-3.87" />
        <path d="M16 3.13a4 4 0 0 1 0 7.75" />
      </svg>
    ),
  },
  {
    id: 'profs',
    label: 'Formateurs',
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M22 10v6M2 10l10-5 10 5-10 5z" />
        <path d="M6 12v5c3 3 9 3 12 0v-5" />
      </svg>
    ),
  },
  {
    id: 'emplois-formateurs',
    label: 'Emplois formateurs',
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <rect x="3" y="4" width="18" height="18" rx="2" ry="2" />
        <path d="M8 2v4M16 2v4M3 10h18M9 14l2 2 4-4" />
      </svg>
    ),
  },
  {
    id: 'affectations',
    label: 'Affectations',
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71" />
        <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71" />
      </svg>
    ),
  },
  {
    id: 'demandes',
    label: 'Demandes profil',
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M22 12h-6l-2 3h-4l-2-3H2" />
        <path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z" />
      </svg>
    ),
  },
  {
    id: 'salles',
    label: 'Salles',
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M3 21h18" />
        <path d="M5 21V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16" />
        <path d="M14 12h.01" />
      </svg>
    ),
  },
  {
    id: 'modules',
    label: 'Modules',
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" />
        <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
      </svg>
    ),
  },
  {
    id: 'filieres',
    label: 'Filières',
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <polygon points="12 2 2 7 12 12 22 7 12 2" />
        <polyline points="2 17 12 22 22 17" />
        <polyline points="2 12 12 17 22 12" />
      </svg>
    ),
  },
  {
    id: 'indispos',
    label: 'Période-off',
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <rect x="3" y="4" width="18" height="18" rx="2" ry="2" />
        <line x1="16" y1="2" x2="16" y2="6" />
        <line x1="8" y1="2" x2="8" y2="6" />
        <line x1="3" y1="10" x2="21" y2="10" />
        <line x1="9" y1="15" x2="15" y2="15" />
      </svg>
    ),
  },
]

export default function Dashboard({ role = 'admin', onLogout }) {
  const [institute] = useInstitute()
  const [activeNav, setActiveNav] = useState('emploi')
  // Vue de l'emploi du temps : formateurs (calculé en premier), stagiaires et salles (dérivés)
  const [emploiVue, setEmploiVue] = useState('formateurs')
  const [dernierePipeline, setDernierePipeline] = useState(null)
  const [semaines, setSemaines] = useState([])
  const [selectedSemaine, setSelectedSemaine] = useState(null)
  const [seances, setSeances] = useState([])
  const [groupes, setGroupes] = useState([])
  const [professeurs, setProfesseurs] = useState([])
  const [salles, setSalles] = useState([])
  const [typesSalles, setTypesSalles] = useState([])
  const [creneaux, setCreneaux] = useState([])
  const [unites, setUnites] = useState([])
  const [filieres, setFilieres] = useState([])
  const [modules, setModules] = useState([])
  const [secteurs, setSecteurs] = useState([])
  const [stats, setStats] = useState(null)

  // Demandes de modification de profil formateur
  const [demandesProfil, setDemandesProfil] = useState([])
  const [commentairesDemandes, setCommentairesDemandes] = useState({})
  const [traitementDemande, setTraitementDemande] = useState(null)

  // Filters
  const [selectedSectionFilter, setSelectedSectionFilter] = useState('all')
  const [searchGroupe, setSearchGroupe] = useState('')
  const [origineFilter, setOrigineFilter] = useState('all')
  const [alertGroupesOnly, setAlertGroupesOnly] = useState(false)
  const [showSyntheseGroupes, setShowSyntheseGroupes] = useState(false)

  // State flags & Modals
  const [loadingSeances, setLoadingSeances] = useState(false)
  const [loadingGen, setLoadingGen] = useState(false)
  const [generationError, setGenerationError] = useState(null)
  const [editSeance, setEditSeance] = useState(null)
  const [openSelectModify, setOpenSelectModify] = useState(false)
  const [addPrefill, setAddPrefill] = useState(null)

  // Groupe CRUD Modals & Filters
  const [groupeModalOpen, setGroupeModalOpen] = useState(false)
  const [editingGroupe, setEditingGroupe] = useState(null)
  const [deletingGroupe, setDeletingGroupe] = useState(null)
  const [deletingLoading, setDeletingLoading] = useState(false)
  const [groupeSearch, setGroupeSearch] = useState('')
  const [groupeFiliereFilter, setGroupeFiliereFilter] = useState('all')
  const [groupeAnneeFilter, setGroupeAnneeFilter] = useState('all')

  // Formateur CRUD Modals & Filters
  const [profModalOpen, setProfModalOpen] = useState(false)
  const [editingProf, setEditingProf] = useState(null)
  const [deletingProf, setDeletingProf] = useState(null)
  const [deletingProfLoading, setDeletingProfLoading] = useState(false)
  const [profSearch, setProfSearch] = useState('')
  const [profStatutFilter, setProfStatutFilter] = useState('all')

  // Salle CRUD Modals & Filters
  const [salleModalOpen, setSalleModalOpen] = useState(false)
  const [editingSalle, setEditingSalle] = useState(null)
  const [deletingSalle, setDeletingSalle] = useState(null)
  const [deletingSalleLoading, setDeletingSalleLoading] = useState(false)
  const [salleSearch, setSalleSearch] = useState('')
  const [salleTypeFilter, setSalleTypeFilter] = useState('all')

  // Module CRUD Modals & Filters
  const [moduleModalOpen, setModuleModalOpen] = useState(false)
  const [editingModule, setEditingModule] = useState(null)
  const [deletingModule, setDeletingModule] = useState(null)
  const [deletingModuleLoading, setDeletingModuleLoading] = useState(false)
  const [moduleSearch, setModuleSearch] = useState('')
  const [moduleTypeFilter, setModuleTypeFilter] = useState('all')

  // Filière CRUD Modals & Filters
  const [filiereModalOpen, setFiliereModalOpen] = useState(false)
  const [editingFiliere, setEditingFiliere] = useState(null)
  const [deletingFiliere, setDeletingFiliere] = useState(null)
  const [deletingFiliereLoading, setDeletingFiliereLoading] = useState(false)
  const [indisponibilites, setIndisponibilites] = useState([])
  const [indispoModalOpen, setIndispoModalOpen] = useState(false)
  const [editingIndispo, setEditingIndispo] = useState(null)
  const [deletingIndispo, setDeletingIndispo] = useState(null)
  const [deletingIndispoLoading, setDeletingIndispoLoading] = useState(false)
  const [indispoSearch, setIndispoSearch] = useState('')
  const [filiereSearch, setFiliereSearch] = useState('')
  const [filiereSecteurFilter, setFiliereSecteurFilter] = useState('all')

  // Affectations Groupe + Module → Formateur
  const [affectations, setAffectations] = useState([])
  const [affectationRow, setAffectationRow] = useState(null)
  const [nouvelleAffectation, setNouvelleAffectation] = useState(false)
  const [deletingAffectation, setDeletingAffectation] = useState(null)
  const [deletingAffectationLoading, setDeletingAffectationLoading] = useState(false)
  const [affectationSearch, setAffectationSearch] = useState('')
  const [affectationFiliereFilter, setAffectationFiliereFilter] = useState('all')
  const [affectationStatutFilter, setAffectationStatutFilter] = useState('all')

  const [toasts, setToasts] = useState([])
  const [dbStatus, setDbStatus] = useState(null)

  const addToast = useCallback((message, type = 'success') => {
    const id = Date.now()
    setToasts(t => [...t, { id, message, type }])
    setTimeout(() => setToasts(t => t.filter(x => x.id !== id)), 4000)
  }, [])

  // Load static data
  useEffect(() => {
    const init = async () => {
      try {
        let sw = await apiFetch(`${API}/semaines`)
        if (sw.length === 0) {
          await apiFetch(`${API}/init-semaines`, { method: 'POST' })
          sw = await apiFetch(`${API}/semaines`)
        }

        const [g, p, sl, cr, u, f, ts, hc, m, sec, ind, aff, dp] = await Promise.all([
          apiFetch(`${API}/groupes`),
          apiFetch(`${API}/professeurs`),
          apiFetch(`${API}/salles`),
          apiFetch(`${API}/creneaux`),
          apiFetch(`${API}/unites`).catch(() => []),
          apiFetch(`${API}/filieres`).catch(() => []),
          apiFetch(`${API}/types-salles`).catch(() => []),
          apiFetch(`${API}/health`),
          apiFetch(`${API}/modules`).catch(() => []),
          apiFetch(`${API}/secteurs`).catch(() => []),
          apiFetch(`${API}/indisponibilites`).catch(() => []),
          apiFetch(`${API}/affectations`).catch(() => []),
          apiFetch(`${API}/demandes-profil`).catch(() => []),
        ])
        setSemaines(sw)
        setGroupes(g)
        setProfesseurs(p)
        setSalles(sl)
        setCreneaux(cr)
        setUnites(u)
        setFilieres(f)
        setTypesSalles(ts)
        setModules(m)
        setSecteurs(sec)
        setIndisponibilites(ind)
        setAffectations(aff)
        setDemandesProfil(Array.isArray(dp) ? dp : [])
        setDbStatus(hc.status)
        if (sw.length > 0) setSelectedSemaine(sw[0])
      } catch (e) {
        setDbStatus('error')
        addToast('Impossible de joindre le serveur backend.', 'error')
      }
    }
    init()
  }, [addToast])

  // Load sessions when week changes
  const loadWeekData = useCallback(async (semaineId) => {
    if (!semaineId) return
    setLoadingSeances(true)
    try {
      const [sc, st] = await Promise.all([
        apiFetch(`${API}/emploi-du-temps/${semaineId}`),
        apiFetch(`${API}/stats/${semaineId}`).catch(() => null),
      ])
      setSeances(sc)
      setStats(st)
    } catch (e) {
      addToast(e.message, 'error')
    } finally {
      setLoadingSeances(false)
    }
  }, [addToast])

  useEffect(() => {
    if (selectedSemaine) {
      loadWeekData(selectedSemaine.id)
    }
  }, [selectedSemaine, loadWeekData])

  const refreshSeances = useCallback(() => {
    if (selectedSemaine) loadWeekData(selectedSemaine.id)
  }, [selectedSemaine, loadWeekData])

  // Generator for current week
  const handleGenerate = async () => {
    if (!selectedSemaine) return
    const manuellesAvant = seances.filter(s => s.origine === 'manuelle' || s.verrouillee)
    const nbManuelles = manuellesAvant.length
    const confirmMsg = nbManuelles > 0
      ? `Générer automatiquement l'emploi du temps pour la Semaine ${selectedSemaine.numero} ?\n\n${nbManuelles} séance(s) manuelle(s) / verrouillée(s) seront conservées à l'identique.\nSeules les séances automatiques non verrouillées seront recalculées.`
      : `Générer automatiquement l'emploi du temps pour la Semaine ${selectedSemaine.numero} ?\nLes séances brouillon non verrouillées de cette semaine seront recalculées.`
    if (!window.confirm(confirmMsg)) return
    setLoadingGen(true)
    setGenerationError(null)
    try {
      const res = await apiFetch(`${API}/generer/${selectedSemaine.id}`, { method: 'POST' })
      const nbConservees = typeof res?.seances_manuelles_conservees === 'number'
        ? res.seances_manuelles_conservees
        : nbManuelles
      addToast(
        nbConservees > 0
          ? `${res.message} (${nbConservees} séance(s) manuelle(s) conservée(s))`
          : res.message,
        'success'
      )
      const avertissements = res?.resume?.avertissements_manuels
      if (Array.isArray(avertissements) && avertissements.length > 0) {
        addToast(avertissements[0], 'warning')
      }
      setDernierePipeline({ resume: res.resume, numero: selectedSemaine.numero })
      refreshSeances()
    } catch (e) {
      addToast(e.message, 'error')
      setGenerationError({
        message: e.message,
        diagnostics: Array.isArray(e.diagnostics) ? e.diagnostics : [],
      })
    } finally {
      setLoadingGen(false)
    }
  }

  // Validate all sessions for current week
  const handleValider = async () => {
    if (!selectedSemaine) return
    if (!window.confirm(`Valider toutes les séances de la Semaine ${selectedSemaine.numero} ?`)) return
    try {
      await apiFetch(`${API}/semaines/${selectedSemaine.id}/valider`, { method: 'POST' })
      addToast('Emploi du temps validé avec succès', 'success')
      refreshSeances()
    } catch (e) {
      addToast(e.message, 'error')
    }
  }

  // Clear current week
  const handleVider = async () => {
    if (!selectedSemaine) return
    if (!window.confirm(`Attention : Vider toutes les séances de la Semaine ${selectedSemaine.numero} ?`)) return
    try {
      await apiFetch(`${API}/vider-semaine/${selectedSemaine.id}`, { method: 'POST' })
      addToast('Toutes les séances de la semaine ont été effacées', 'warning')
      refreshSeances()
    } catch (e) {
      addToast(e.message, 'error')
    }
  }

  // Clear full academic year
  const handleViderAnnee = async () => {
    const confirmation = window.confirm(
      "ATTENTION ACTION MAJEURE :\n\nÊtes-vous absolument sûr de vouloir vider l'emploi du temps de TOUTE L'ANNÉE (toutes les semaines) ?\n\nCette action supprimera toutes les séances générées ou saisies sur l'ensemble de l'année scolaire (sauf celles verrouillées)."
    )
    if (!confirmation) return

    try {
      const res = await apiFetch(`${API}/vider-annee`, { method: 'POST' })
      addToast(res?.message || "L'emploi du temps complet de l'année a été vidé", 'warning')
      refreshSeances()
    } catch (e) {
      addToast(e.message, 'error')
    }
  }

  // Delete single session
  const handleDelete = async (seance) => {
    if (!window.confirm(`Supprimer la séance : ${seance.module_intitule || seance.module_code} ?`)) return
    try {
      await apiFetch(`${API}/seances/${seance.id}`, { method: 'DELETE' })
      addToast('Séance supprimée', 'warning')
      setEditSeance(null)
      refreshSeances()
    } catch (e) {
      addToast(e.message, 'error')
    }
  }

  // Handle cell click on empty slot to add session
  const handleCellClickEmpty = (groupe, jour, seanceNum) => {
    const creneau = creneaux.find(c => c.jour === jour && c.numero_seance === seanceNum)
    setAddPrefill({
      groupe,
      jour,
      seance: seanceNum,
      creneauId: creneau?.id,
    })
  }

  // Handle direct click on 'Ajouter une séance' button
  const handleAddDirect = () => {
    setAddPrefill({
      groupe: groupes[0] || null,
      jour: 1,
      seance: 1,
      creneauId: creneaux[0]?.id,
    })
  }

  // Groupe CRUD handlers
  const handleSaveGroupe = (savedGroupe, isEdit) => {
    if (isEdit) {
      setGroupes(prev => prev.map(g => g.id === savedGroupe.id ? savedGroupe : g))
      addToast(`Groupe ${savedGroupe.code} modifié avec succès`, 'success')
    } else {
      setGroupes(prev => [...prev, savedGroupe].sort((a, b) => a.code.localeCompare(b.code, undefined, { numeric: true })))
      addToast(`Groupe ${savedGroupe.code} créé avec succès`, 'success')
    }
    setGroupeModalOpen(false)
    setEditingGroupe(null)
  }

  const handleDeleteGroupeConfirm = async () => {
    if (!deletingGroupe) return
    setDeletingLoading(true)
    try {
      const res = await apiFetch(`${API}/groupes/${deletingGroupe.id}`, { method: 'DELETE' })
      setGroupes(prev => prev.filter(g => g.id !== deletingGroupe.id))
      addToast(res.message || `Groupe ${deletingGroupe.code} supprimé avec succès`, 'success')
      setDeletingGroupe(null)
    } catch (err) {
      addToast(err.message || 'Erreur lors de la suppression du groupe', 'error')
    } finally {
      setDeletingLoading(false)
    }
  }

  const filteredGroupesList = useMemo(() => {
    return groupes.filter(g => {
      const q = (groupeSearch || '').trim().toLowerCase()
      const matchSearch = !q ||
        (g.code && g.code.toLowerCase().includes(q)) ||
        formatGroupeDisplay(g.code).toLowerCase().includes(q) ||
        (g.filiere_nom && g.filiere_nom.toLowerCase().includes(q)) ||
        (g.filiere_code && g.filiere_code.toLowerCase().includes(q))

      const matchFiliere = groupeFiliereFilter === 'all' ||
        String(g.filiere_id) === String(groupeFiliereFilter) ||
        g.filiere_code === groupeFiliereFilter

      const matchAnnee = groupeAnneeFilter === 'all' ||
        String(g.annee_etude) === String(groupeAnneeFilter)

      return matchSearch && matchFiliere && matchAnnee
    })
  }, [groupes, groupeSearch, groupeFiliereFilter, groupeAnneeFilter])

  // Professeur CRUD handlers
  const handleSaveProf = (savedProf, isEdit) => {
    if (isEdit) {
      setProfesseurs(prev => prev.map(p => p.id === savedProf.id ? savedProf : p))
      addToast(`Formateur ${savedProf.nom_complet} modifié avec succès`, 'success')
    } else {
      setProfesseurs(prev => [...prev, savedProf].sort((a, b) => a.nom_complet.localeCompare(b.nom_complet)))
      addToast(`Formateur ${savedProf.nom_complet} créé avec succès`, 'success')
    }
    setProfModalOpen(false)
    setEditingProf(null)
  }

  const handleDeleteProfConfirm = async () => {
    if (!deletingProf) return
    setDeletingProfLoading(true)
    try {
      const res = await apiFetch(`${API}/professeurs/${deletingProf.id}`, { method: 'DELETE' })
      setProfesseurs(prev => prev.filter(p => p.id !== deletingProf.id))
      addToast(res.message || `Formateur ${deletingProf.nom_complet} supprimé avec succès`, 'success')
      setDeletingProf(null)
    } catch (err) {
      addToast(err.message || 'Erreur lors de la suppression du formateur', 'error')
    } finally {
      setDeletingProfLoading(false)
    }
  }

  const groupesAssignesProf = (prof, moduleId) => (
    (prof?.affectations || [])
      .filter(a => a.module_id === moduleId)
      .map(a => (groupes.find(g => g.id === a.groupe_id) || {}).code)
      .filter(Boolean)
  )

  const filteredProfsList = useMemo(() => {
    return professeurs.filter(p => {
      const q = (profSearch || '').trim().toLowerCase()
      const matchModules = !q || (p.modules || []).some(m =>
        (m.code && m.code.toLowerCase().includes(q)) ||
        (m.intitule && m.intitule.toLowerCase().includes(q))
      )
      const matchSearch = !q ||
        (p.nom_complet && p.nom_complet.toLowerCase().includes(q)) ||
        (p.matricule && p.matricule.toLowerCase().includes(q)) ||
        (p.email && p.email.toLowerCase().includes(q)) ||
        matchModules

      const matchStatut = profStatutFilter === 'all' || p.statut === profStatutFilter

      return matchSearch && matchStatut
    })
  }, [professeurs, profSearch, profStatutFilter])

  // ── Affectations : lignes Groupe + Module issues des filières ──────────────
  const affectationRows = useMemo(() => {
    const parCouple = new Map()
    affectations.forEach(a => {
      const key = `${a.groupe_id}-${a.module_id}`
      if (!parCouple.has(key)) parCouple.set(key, [])
      parCouple.get(key).push(a)
    })

    const rows = []
    const vus = new Set()

    const construireRow = (g, filiere, module, list, horsFiliere = false) => {
      const assignees = list.filter(a => a.professeur_id)
      const besoinOuvert = list.find(a => !a.professeur_id) || null
      return {
        key: `${g.id}-${module.id}`,
        groupe: g,
        filiere,
        module,
        affectations: assignees,
        besoinOuvert,
        horsFiliere,
      }
    }

    groupes.forEach(g => {
      const filiere = filieres.find(f => f.id === g.filiere_id)
        ; (filiere?.module_ids || []).forEach(moduleId => {
          const module = modules.find(m => m.id === moduleId)
          if (!module) return
          const key = `${g.id}-${moduleId}`
          vus.add(key)
          rows.push(construireRow(g, filiere, module, parCouple.get(key) || []))
        })
    })

    // Affectations existantes dont le module n'est plus coché dans la filière.
    parCouple.forEach((list, key) => {
      if (vus.has(key)) return
      const a = list[0]
      const groupe = groupes.find(g => g.id === a.groupe_id)
      const module = modules.find(m => m.id === a.module_id)
      if (!groupe || !module) return
      rows.push(construireRow(
        groupe,
        filieres.find(f => f.id === groupe.filiere_id),
        module,
        list,
        true,
      ))
    })

    return rows.sort((a, b) => {
      const g = (a.groupe.code || '').localeCompare(b.groupe.code || '', undefined, { numeric: true })
      if (g !== 0) return g
      return (a.module.code || '').localeCompare(b.module.code || '', undefined, { numeric: true })
    })
  }, [groupes, filieres, modules, affectations])

  const filteredAffectationRows = useMemo(() => {
    const q = (affectationSearch || '').trim().toLowerCase()
    return affectationRows.filter(row => {
      const matchSearch = !q ||
        (row.groupe.code || '').toLowerCase().includes(q) ||
        (row.filiere?.code || '').toLowerCase().includes(q) ||
        (row.module.code || '').toLowerCase().includes(q) ||
        (row.module.intitule || '').toLowerCase().includes(q) ||
        (row.affectations || []).some(a =>
          (a.professeur_nom || '').toLowerCase().includes(q) ||
          (a.matricule || '').toLowerCase().includes(q)
        )
      const matchFiliere = affectationFiliereFilter === 'all' ||
        String(row.groupe.filiere_id) === String(affectationFiliereFilter)
      const sansFormateur = row.affectations.length === 0
      const statutOuvert = row.besoinOuvert?.statut || null
      const matchStatut = affectationStatutFilter === 'all' ||
        (affectationStatutFilter === 'affecte' && !sansFormateur) ||
        (affectationStatutFilter === 'sans_formateur' && sansFormateur) ||
        (affectationStatutFilter === 'a_pourvoir' && sansFormateur && statutOuvert === 'a_pourvoir') ||
        (affectationStatutFilter === 'vacataire' && sansFormateur && statutOuvert === 'vacataire_a_recruter')
      return matchSearch && matchFiliere && matchStatut
    })
  }, [affectationRows, affectationSearch, affectationFiliereFilter, affectationStatutFilter])

  // ─── Demandes de modification de profil ────────────────────────────────────
  const nomSalleProfil = (id) => {
    if (!id) return 'Aucune'
    const salle = salles.find(s => String(s.id) === String(id))
    return salle?.nom || `Salle #${id}`
  }

  const valeurProfilAffichee = (cle, valeur) => {
    if (cle.startsWith('salle_')) return nomSalleProfil(valeur)
    if (cle === 'heures_max_semaine') {
      return valeur === null || valeur === undefined || valeur === '' ? '—' : `${valeur} h`
    }
    if (cle === 'statut') return valeur === 'vacataire' ? 'Vacataire' : 'Permanent'
    return valeur || '—'
  }

  const changementsDemandeProfil = (demande) => {
    const donnees = demande?.donnees || {}
    const actuel = demande?.actuel || {}
    return Object.entries(donnees)
      .map(([cle, apres]) => ({
        cle,
        label: CHAMPS_PROFIL_LABELS[cle] || cle,
        avant: valeurProfilAffichee(cle, actuel[cle]),
        apres: valeurProfilAffichee(cle, apres),
      }))
      .filter(changement => changement.avant !== changement.apres)
  }

  const demandesProfilEnAttente = useMemo(
    () => demandesProfil.filter(d => d.statut === 'en_attente'),
    [demandesProfil]
  )

  const demandesProfilTraitees = useMemo(
    () => demandesProfil.filter(d => d.statut !== 'en_attente'),
    [demandesProfil]
  )

  const traiterDemandeProfil = async (demande, decision) => {
    setTraitementDemande(demande.id)
    try {
      const res = await apiFetch(
        `${API}/demandes-profil/${demande.id}/${decision === 'approuvee' ? 'approuver' : 'refuser'}`,
        {
          method: 'POST',
          body: JSON.stringify({
            commentaire_admin: (commentairesDemandes[demande.id] || '').trim(),
          }),
        }
      )
      setDemandesProfil(prev => prev.map(d => (d.id === demande.id ? res.demande : d)))
      if (res.professeur) {
        setProfesseurs(prev => prev.map(p => (p.id === res.professeur.id ? res.professeur : p)))
      }
      addToast(
        decision === 'approuvee' ? 'Demande de profil approuvée.' : 'Demande de profil refusée.',
        'success'
      )
    } catch (e) {
      addToast(e.message, 'error')
    } finally {
      setTraitementDemande(null)
    }
  }

  const handleSaveAffectation = (saved) => {
    setAffectations(prev => (
      prev.some(a => a.id === saved.id)
        ? prev.map(a => (a.id === saved.id ? saved : a))
        : [...prev, saved]
    ))
    addToast(
      saved.professeur_nom
        ? `${saved.professeur_nom} affecté à ${saved.module_code} / ${saved.groupe_code}`
        : `Besoin « ${saved.statut_label} » enregistré pour ${saved.module_code} / ${saved.groupe_code}`,
      'success'
    )
    setAffectationRow(null)
    apiFetch(`${API}/professeurs`).then(setProfesseurs).catch(() => { })
  }

  const handleDeleteAffectationConfirm = async () => {
    if (!deletingAffectation) return
    setDeletingAffectationLoading(true)
    const cible = deletingAffectation
    try {
      if (cible.professeur_id) {
        // On conserve le besoin : il redevient un poste à pourvoir.
        try {
          const res = await apiFetch(`${API}/affectations/${cible.id}`, {
            method: 'PATCH',
            body: JSON.stringify({ professeur_id: null, statut: 'a_pourvoir' }),
          })
          setAffectations(prev => prev.map(a => (a.id === res.id ? res : a)))
          addToast(
            `Formateur retiré. Le besoin reste à pourvoir pour ${res.module_code} / ${res.groupe_code}.`,
            'success'
          )
        } catch {
          // Un besoin ouvert existait déjà pour ce couple : on retire la ligne.
          await apiFetch(`${API}/affectations/${cible.id}`, { method: 'DELETE' })
          setAffectations(prev => prev.filter(a => a.id !== cible.id))
          addToast('Formateur retiré. Le besoin à pourvoir est déjà enregistré.', 'success')
        }
      } else {
        const res = await apiFetch(`${API}/affectations/${cible.id}`, { method: 'DELETE' })
        setAffectations(prev => prev.filter(a => a.id !== cible.id))
        addToast(res.message || 'Besoin supprimé.', 'success')
      }
      setDeletingAffectation(null)
      apiFetch(`${API}/professeurs`).then(setProfesseurs).catch(() => { })
    } catch (err) {
      addToast(err.message || "Erreur lors du retrait de l'affectation", 'error')
    } finally {
      setDeletingAffectationLoading(false)
    }
  }

  // Salle CRUD handlers
  const handleSaveSalle = (savedSalle, isEdit) => {
    if (isEdit) {
      setSalles(prev => prev.map(s => s.id === savedSalle.id ? savedSalle : s))
      addToast(`Salle ${savedSalle.nom} modifiée avec succès`, 'success')
    } else {
      setSalles(prev => [...prev, savedSalle].sort((a, b) => a.nom.localeCompare(b.nom, undefined, { numeric: true })))
      addToast(`Salle ${savedSalle.nom} créée avec succès`, 'success')
    }
    setSalleModalOpen(false)
    setEditingSalle(null)
  }

  const handleDeleteSalleConfirm = async () => {
    if (!deletingSalle) return
    setDeletingSalleLoading(true)
    try {
      const res = await apiFetch(`${API}/salles/${deletingSalle.id}`, { method: 'DELETE' })
      setSalles(prev => prev.filter(s => s.id !== deletingSalle.id))
      addToast(res.message || `Salle ${deletingSalle.nom} supprimée avec succès`, 'success')
      setDeletingSalle(null)
    } catch (err) {
      addToast(err.message || 'Erreur lors de la suppression de la salle', 'error')
    } finally {
      setDeletingSalleLoading(false)
    }
  }

  const filteredSallesList = useMemo(() => {
    return salles.filter(s => {
      const q = (salleSearch || '').trim().toLowerCase()
      const matchSearch = !q ||
        (s.nom && s.nom.toLowerCase().includes(q)) ||
        (s.type_libelle && s.type_libelle.toLowerCase().includes(q)) ||
        (s.type_code && s.type_code.toLowerCase().includes(q))

      const matchType = salleTypeFilter === 'all' ||
        String(s.type_salle_id) === String(salleTypeFilter) ||
        s.type_code === salleTypeFilter

      return matchSearch && matchType
    })
  }, [salles, salleSearch, salleTypeFilter])

  // Module CRUD handlers
  const handleSaveModule = (savedModule, isEdit) => {
    if (isEdit) {
      setModules(prev => prev.map(m => m.id === savedModule.id ? savedModule : m))
      addToast(`Module ${savedModule.code} modifié avec succès`, 'success')
    } else {
      setModules(prev => [...prev, savedModule].sort((a, b) => a.code.localeCompare(b.code, undefined, { numeric: true })))
      addToast(`Module ${savedModule.code} créé avec succès`, 'success')
    }
    setModuleModalOpen(false)
    setEditingModule(null)
  }

  const handleDeleteModuleConfirm = async () => {
    if (!deletingModule) return
    setDeletingModuleLoading(true)
    try {
      const res = await apiFetch(`${API}/modules/${deletingModule.id}`, { method: 'DELETE' })
      setModules(prev => prev.filter(m => m.id !== deletingModule.id))
      addToast(res.message || `Module ${deletingModule.code} supprimé avec succès`, 'success')
      setDeletingModule(null)
    } catch (err) {
      addToast(err.message || 'Erreur lors de la suppression du module', 'error')
    } finally {
      setDeletingModuleLoading(false)
    }
  }

  const filteredModulesList = useMemo(() => {
    return modules.filter(m => {
      const q = (moduleSearch || '').trim().toLowerCase()
      const matchSearch = !q ||
        (m.code && m.code.toLowerCase().includes(q)) ||
        (m.intitule && m.intitule.toLowerCase().includes(q))

      const matchType = moduleTypeFilter === 'all' || m.type_module === moduleTypeFilter

      return matchSearch && matchType
    })
  }, [modules, moduleSearch, moduleTypeFilter])

  // Filière CRUD handlers
  const handleSaveFiliere = (savedFiliere, isEdit) => {
    if (isEdit) {
      setFilieres(prev => prev.map(f => f.id === savedFiliere.id ? savedFiliere : f))
      addToast(`Filière ${savedFiliere.code} modifiée avec succès`, 'success')
    } else {
      setFilieres(prev => [...prev, savedFiliere].sort((a, b) => a.code.localeCompare(b.code, undefined, { numeric: true })))
      addToast(`Filière ${savedFiliere.code} créée avec succès`, 'success')
    }
    setFiliereModalOpen(false)
    setEditingFiliere(null)
    // Un nouveau secteur a pu être créé depuis la modale : rafraîchir la liste.
    apiFetch(`${API}/secteurs`).then(setSecteurs).catch(() => { })
  }

  const handleDeleteFiliereConfirm = async () => {
    if (!deletingFiliere) return
    setDeletingFiliereLoading(true)
    try {
      const res = await apiFetch(`${API}/filieres/${deletingFiliere.id}`, { method: 'DELETE' })
      setFilieres(prev => prev.filter(f => f.id !== deletingFiliere.id))
      addToast(res.message || `Filière ${deletingFiliere.code} supprimée avec succès`, 'success')
      setDeletingFiliere(null)
    } catch (err) {
      addToast(err.message || 'Erreur lors de la suppression de la filière', 'error')
    } finally {
      setDeletingFiliereLoading(false)
    }
  }

  const filteredFilieresList = useMemo(() => {
    return filieres.filter(f => {
      const q = (filiereSearch || '').trim().toLowerCase()
      const matchModules = !q || (f.modules || []).some(m =>
        (m.code && m.code.toLowerCase().includes(q)) ||
        (m.intitule && m.intitule.toLowerCase().includes(q))
      )
      const matchSearch = !q ||
        (f.code && f.code.toLowerCase().includes(q)) ||
        (f.intitule && f.intitule.toLowerCase().includes(q)) ||
        (f.secteur_nom && f.secteur_nom.toLowerCase().includes(q)) ||
        matchModules

      const matchSecteur = filiereSecteurFilter === 'all' ||
        String(f.secteur_id) === String(filiereSecteurFilter)

      return matchSearch && matchSecteur
    })
  }, [filieres, filiereSearch, filiereSecteurFilter])

  // Indisponibilité CRUD handlers
  const handleSaveIndispo = (saved, isEdit) => {
    if (isEdit) {
      setIndisponibilites(prev => prev.map(i => i.id === saved.id ? saved : i))
      addToast('Indisponibilité modifiée avec succès', 'success')
    } else {
      setIndisponibilites(prev => [saved, ...prev])
      addToast('Indisponibilité créée avec succès', 'success')
    }
    setIndispoModalOpen(false)
    setEditingIndispo(null)
  }

  const handleDeleteIndispoConfirm = async () => {
    if (!deletingIndispo) return
    setDeletingIndispoLoading(true)
    try {
      const res = await apiFetch(`${API}/indisponibilites/${deletingIndispo.id}`, { method: 'DELETE' })
      setIndisponibilites(prev => prev.filter(i => i.id !== deletingIndispo.id))
      addToast(res.message || 'Indisponibilité supprimée avec succès', 'success')
      setDeletingIndispo(null)
    } catch (err) {
      addToast(err.message || 'Erreur lors de la suppression', 'error')
    } finally {
      setDeletingIndispoLoading(false)
    }
  }

  const filteredIndisposList = useMemo(() => {
    const q = (indispoSearch || '').trim().toLowerCase()
    return indisponibilites.filter(i => {
      if (!q) return true
      return (
        (i.motif && i.motif.toLowerCase().includes(q)) ||
        (i.groupe_code && i.groupe_code.toLowerCase().includes(q)) ||
        (i.professeur_nom && i.professeur_nom.toLowerCase().includes(q)) ||
        (i.type_cible && i.type_cible.toLowerCase().includes(q))
      )
    })
  }, [indisponibilites, indispoSearch])

  // Groupes structured by sections (DEV 1ère, DEV 2ème, ID 1ère, ID 2ème, GE, etc.)
  const groupedSections = useMemo(() => {
    // 1. Group groups by section ID
    const sectionMap = {}
    SECTIONS.forEach(s => { sectionMap[s.id] = [] })

    groupes.forEach(g => {
      const sId = getSectionForGroupe(g)
      if (!sectionMap[sId]) sectionMap[sId] = []
      sectionMap[sId].push(g)
    })

    // 2. Sort groups inside each section naturally
    Object.keys(sectionMap).forEach(k => {
      sectionMap[k].sort((a, b) => a.code.localeCompare(b.code, undefined, { numeric: true }))
    })

    // 3. Build ordered list of sections with filter applied
    const result = []
    SECTIONS.forEach(s => {
      if (selectedSectionFilter !== 'all' && selectedSectionFilter !== s.id) return

      let gList = sectionMap[s.id] || []
      if (searchGroupe.trim()) {
        const query = searchGroupe.trim().toLowerCase()
        gList = gList.filter(g => {
          const fullDisplay = formatGroupeDisplay(g.code).toLowerCase()
          const rawCode = (g.code || '').toLowerCase()
          return fullDisplay.includes(query) || rawCode.includes(query)
        })
      }

      if (gList.length > 0) {
        result.push({
          ...s,
          groupes: gList
        })
      }
    })

    return result
  }, [groupes, selectedSectionFilter, searchGroupe])

  const groupSummaries = useMemo(
    () => computeGroupSummaries(groupes, seances, stats),
    [groupes, seances, stats]
  )

  const syntheseGlobaleGroupes = useMemo(() => {
    const visibleGroupes = groupedSections.flatMap(sec => sec.groupes)
    const totaux = { total: visibleGroupes.length, ok: 0, sous_charge: 0, surcharge: 0, conflit: 0, trous: 0 }
    for (const g of visibleGroupes) {
      const gs = groupSummaries[g.id]
      if (!gs) continue
      if (gs.statut === 'conflit') totaux.conflit += 1
      else if (gs.statut === 'surcharge') totaux.surcharge += 1
      else if (gs.statut === 'sous_charge') totaux.sous_charge += 1
      else if (gs.statut === 'ok') totaux.ok += 1
      totaux.trous += gs.trous
    }
    return { visibleGroupes, totaux }
  }, [groupedSections, groupSummaries])

  const displayedSections = useMemo(() => {
    if (!alertGroupesOnly) return groupedSections
    return groupedSections
      .map(sec => ({
        ...sec,
        groupes: sec.groupes.filter(g => {
          const st = groupSummaries[g.id]?.statut
          return st === 'conflit' || st === 'surcharge' || st === 'sous_charge'
        }),
      }))
      .filter(sec => sec.groupes.length > 0)
  }, [groupedSections, alertGroupesOnly, groupSummaries])

  const nbSeancesManuelles = useMemo(
    () => seances.filter(s => s.origine === 'manuelle' || s.verrouillee).length,
    [seances]
  )

  const filteredSeances = useMemo(() => {
    if (origineFilter === 'manuelle') {
      return seances.filter(s => s.origine === 'manuelle' || s.verrouillee)
    }
    if (origineFilter === 'auto') {
      return seances.filter(s => s.origine !== 'manuelle' && !s.verrouillee)
    }
    return seances
  }, [seances, origineFilter])

  // Lookup map: for fast rendering:
  // key: `${groupe.id}_${jour}_${seanceNum}` -> seance
  const seanceMapAll = useMemo(() => {
    const map = {}
    for (const s of seances) {
      for (const g of (s.groupes || [])) {
        const key = `${g.groupe_id}_${s.jour}_${s.numero_seance}`
        map[key] = s
      }
    }
    return map
  }, [seances])

  const seanceMap = useMemo(() => {
    const map = {}
    for (const s of filteredSeances) {
      for (const g of (s.groupes || [])) {
        const key = `${g.groupe_id}_${s.jour}_${s.numero_seance}`
        map[key] = s
      }
    }
    return map
  }, [filteredSeances])

  // Export CSV in the EXACT 24-columns layout
  const handleExportCSV = () => {
    if (!selectedSemaine) return
    const headers1 = ['Groupe', 'Information']
    JOURS.forEach(j => {
      headers1.push(j.nom, '', '', '')
    })
    headers1.push('Effectif')

    const headers2 = ['', '']
    JOURS.forEach(() => {
      headers2.push('SEANCE 1', 'SEANCE 2', 'SEANCE 3', 'SEANCE 4')
    })
    headers2.push('')

    const headers3 = ['', '']
    JOURS.forEach(j => {
      for (let s = 1; s <= 4; s++) {
        headers3.push(getSlotHoraire(j.id, s))
      }
    })
    headers3.push('')

    const escapeCsv = cell => `"${String(cell || '').replace(/"/g, '""')}"`

    const rows = [
      headers1.map(escapeCsv).join(';'),
      headers2.map(escapeCsv).join(';'),
      headers3.map(escapeCsv).join(';'),
    ]

    groupedSections.forEach(sec => {
      rows.push([`=== ${sec.title} ===`].map(escapeCsv).join(';'))

      for (const g of sec.groupes) {
        const gCode = formatGroupeDisplay(g.code)

        // Row 1: Formateur
        const r1 = [gCode, 'FORMATEUR']
        ALL_24_SLOTS.forEach(slot => {
          const s = seanceMap[`${g.id}_${slot.jour}_${slot.seance}`]
          r1.push(s ? formatProfDisplay(s.professeurs) : '')
        })
        r1.push(g.effectif || 25)
        rows.push(r1.map(escapeCsv).join(';'))

        // Row 2: Module
        const r2 = ['', 'MODULE']
        ALL_24_SLOTS.forEach(slot => {
          const s = seanceMap[`${g.id}_${slot.jour}_${slot.seance}`]
          const moduleLabel = s
            ? `${s.module_intitule || s.module_code}${s.nature === 'examen' ? ' (EFM)' : ''}`
            : ''
          r2.push(moduleLabel)
        })
        r2.push('')
        rows.push(r2.map(escapeCsv).join(';'))

        // Row 3: Salle
        const r3 = ['', 'SALLE']
        ALL_24_SLOTS.forEach(slot => {
          const s = seanceMap[`${g.id}_${slot.jour}_${slot.seance}`]
          const salle = s ? (s.salle_nom || (s.mode === 'distance' ? 'TEAM' : '—')) : ''
          r3.push(salle)
        })
        r3.push('')
        rows.push(r3.map(escapeCsv).join(';'))
      }
    })

    // Add BOM for Excel UTF-8 compatibility
    const csvContent = '\uFEFF' + rows.join('\r\n')
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.setAttribute('href', url)
    link.setAttribute('download', `Emploi_${institute.groupPrefix}_Semaine_${selectedSemaine.numero}.csv`)
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
  }

  // Week navigation
  const currentWeekIdx = semaines.findIndex(s => s.id === selectedSemaine?.id)
  const prevWeek = () => currentWeekIdx < semaines.length - 1 ? setSelectedSemaine(semaines[currentWeekIdx + 1]) : null
  const nextWeek = () => currentWeekIdx > 0 ? setSelectedSemaine(semaines[currentWeekIdx - 1]) : null

  return (
    <div className="dashboard">
      <ToastContainer toasts={toasts} />

      {/* ── Sidebar ── */}
      <aside className="dash-sidebar">
        <div className="dash-sidebar-logo">
          <span className="dash-sidebar-brand-mark" aria-hidden="true">G</span>
          <div className="dash-sidebar-brand-text">
            <h2>{APP_NAME}</h2>
            <span>{NETWORK_NAME} · OFPPT</span>
          </div>
        </div>

        <div className="dash-sidebar-workspace">
          <span className="dash-sidebar-workspace-label">Espace de travail</span>
          <InstituteSwitcher variant="dark" />
        </div>

        <nav className="dash-nav" aria-label="Navigation du tableau de bord">
          <span className="dash-nav-section">Pilotage</span>
          {DASH_NAV.map(item => (
            <button
              key={item.id}
              className={`dash-nav-item ${activeNav === item.id ? 'active' : ''}`}
              onClick={() => setActiveNav(item.id)}
              title={item.label}
            >
              <span className="nav-icon" aria-hidden="true">{item.icon}</span>
              <span>{item.label}</span>
            </button>
          ))}
        </nav>

        <div className="dash-sidebar-footer">
          <div className="dash-db-status">
            <span className="dash-db-dot" style={{ background: dbStatus === 'ok' ? '#4ade80' : '#f87171' }} aria-hidden="true"></span>
            <span>Base de données</span>
            <strong style={{ color: dbStatus === 'ok' ? '#4ade80' : '#f87171' }}>
              {dbStatus === 'ok' ? 'Connectée' : 'Erreur'}
            </strong>
          </div>
          <button className="dash-logout-btn" onClick={onLogout}>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
              <polyline points="16 17 21 12 16 7" />
              <line x1="21" y1="12" x2="9" y2="12" />
            </svg>
            <span>Déconnexion</span>
          </button>
        </div>
      </aside>

      {/* ── Main Area ── */}
      <main className="dash-main">
        <header className="dash-topbar">
          <div className="dash-topbar-heading">
            <h1>
              {activeNav === 'emploi' && 'Emploi du temps'}
              {activeNav === 'groupes' && 'Gestion des Groupes'}
              {activeNav === 'profs' && 'Gestion des Formateurs'}
              {activeNav === 'emplois-formateurs' && 'Emplois des formateurs'}
              {activeNav === 'affectations' && 'Affectations Groupe + Module'}
              {activeNav === 'demandes' && 'Validation des profils formateurs'}
              {activeNav === 'salles' && 'Salles et Locaux'}
              {activeNav === 'modules' && 'Gestion des Modules'}
              {activeNav === 'filieres' && 'Gestion des Filières'}
              {activeNav === 'indispos' && 'Congés & Jours libres'}
            </h1>
            <p className="dash-topbar-sub">
              {institute.name} · {institute.district}, {institute.city}
            </p>
          </div>
          <div className="topbar-right">
            <span className="dash-topbar-institute">
              <span className="dash-topbar-institute-dot" aria-hidden="true"></span>
              {institute.code}
            </span>
            <div className="dash-topbar-user">
              <span className="dash-topbar-avatar" aria-hidden="true">
                {role === 'admin' ? 'AD' : 'FO'}
              </span>
              <div className="dash-topbar-user-text">
                <strong>{role === 'admin' ? 'Administrateur' : 'Formateur'}</strong>
                <span>{institute.shortName}</span>
              </div>
            </div>
          </div>
        </header>

        <div className="dash-content">
          {activeNav === 'emploi' && (
            <>
              {/* ── KPI Overview ── */}
              <div className="stats-grid">
                {[
                  { id: 'seances', label: 'Séances cette semaine', value: seances.length, tone: 'blue', icon: DASH_NAV[0].icon },
                  { id: 'groupes', label: 'Groupes actifs', value: groupes.length, tone: 'green', icon: DASH_NAV[1].icon },
                  { id: 'formateurs', label: 'Formateurs', value: professeurs.length, tone: 'violet', icon: DASH_NAV[2].icon },
                  { id: 'salles', label: 'Salles', value: salles.length, tone: 'amber', icon: DASH_NAV.find(n => n.id === 'salles')?.icon },
                ].map(kpi => (
                  <div key={kpi.id} className="stat-card">
                    <div className={`stat-icon ${kpi.tone}`} aria-hidden="true">{kpi.icon}</div>
                    <div className="stat-info">
                      <h3>{kpi.value}</h3>
                      <p>{kpi.label}</p>
                    </div>
                  </div>
                ))}
              </div>

              {/* ── Controls Bar ── */}
              <div className="controls-bar">
                {/* Week selector */}
                <div className="week-nav">
                  <button className="btn btn-ghost" onClick={prevWeek} disabled={currentWeekIdx >= semaines.length - 1} title="Semaine précédente">Précédent</button>
                  <select
                    style={{ minWidth: 260, fontWeight: 600 }}
                    value={selectedSemaine?.id || ''}
                    onChange={e => setSelectedSemaine(semaines.find(s => s.id === +e.target.value))}
                  >
                    {semaines.map(s => (
                      <option key={s.id} value={s.id}>
                        Semaine {s.numero} ({formatDate(s.date_debut)} au {formatDate(s.date_fin)})
                      </option>
                    ))}
                  </select>
                  <button className="btn btn-ghost" onClick={nextWeek} disabled={currentWeekIdx <= 0} title="Semaine suivante">Suivant</button>
                </div>

                {emploiVue === 'stagiaires' && (<>
                {/* Section filter */}
                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <label>Section :</label>
                  <select
                    value={selectedSectionFilter}
                    onChange={e => setSelectedSectionFilter(e.target.value)}
                    style={{ minWidth: 200 }}
                  >
                    <option value="all">Toutes les sections ({groupes.length} groupes)</option>
                    {SECTIONS.map(s => (
                      <option key={s.id} value={s.id}>{s.short}</option>
                    ))}
                  </select>
                </div>

                {/* Search input */}
                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <input
                    type="text"
                    placeholder="Filtrer un groupe (ex: FS201)..."
                    value={searchGroupe}
                    onChange={e => setSearchGroupe(e.target.value)}
                    style={{ width: 190 }}
                  />
                </div>

                </>)}

                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <label>Origine :</label>
                  <select
                    value={origineFilter}
                    onChange={e => setOrigineFilter(e.target.value)}
                    style={{ minWidth: 165 }}
                  >
                    <option value="all">Toutes ({seances.length})</option>
                    <option value="manuelle">Manuelles uniquement ({nbSeancesManuelles})</option>
                    <option value="auto">Automatiques uniquement ({seances.length - nbSeancesManuelles})</option>
                  </select>
                </div>

                <div style={{ flex: 1 }} />

                {/* Action buttons */}
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                  {role === 'admin' && (
                    <>
                      <button
                        className="btn btn-primary"
                        onClick={handleGenerate}
                        disabled={loadingGen || !selectedSemaine}
                        title="Générer automatiquement cette semaine"
                      >
                        {loadingGen ? 'Génération en cours…' : 'Générer l\'emploi'}
                      </button>
                      <button
                        className="btn btn-success"
                        onClick={handleValider}
                        disabled={!selectedSemaine}
                        title="Valider toutes les séances de cette semaine"
                      >
                        Valider la semaine
                      </button>
                      <button
                        className="btn btn-ghost"
                        onClick={handleVider}
                        disabled={!selectedSemaine}
                        title="Effacer les séances non verrouillées de cette semaine"
                        style={{ color: '#dc2626' }}
                      >
                        Vider la semaine
                      </button>
                      <button
                        className="btn btn-ghost"
                        onClick={handleViderAnnee}
                        title="Attention : Vider l'emploi du temps de toutes les semaines de l'année complète"
                        style={{ color: '#991b1b', fontWeight: 600, border: '1px dashed #f87171' }}
                      >
                        Vider toute l'année
                      </button>
                      <button
                        className="btn btn-warning"
                        onClick={() => setOpenSelectModify(true)}
                        title="Sélectionner et modifier une séance existante"
                      >
                        Modifier une séance
                      </button>
                      <button
                        className="btn btn-primary"
                        onClick={handleAddDirect}
                        title="Ajouter manuellement une nouvelle séance"
                      >
                        Ajouter une séance
                      </button>
                    </>
                  )}
                  <button
                    className="btn btn-ghost"
                    onClick={handleExportCSV}
                    title="Télécharger l'emploi du temps sous format Excel / CSV"
                  >
                    Exporter CSV
                  </button>
                  <button
                    className="btn btn-ghost"
                    onClick={() => window.print()}
                    title="Imprimer l'emploi du temps au format officiel"
                  >
                    Imprimer
                  </button>
                </div>
              </div>

              {/* ── Les trois emplois : formateurs d'abord, stagiaires et salles en découlent ── */}
              {generationError && (
                <div style={{
                  background: '#fef2f2', border: '1px solid #fecaca', borderRadius: 10,
                  padding: '12px 16px', margin: '12px 0', color: '#991b1b', fontSize: 13,
                }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                    <strong>Échec de génération : {generationError.message}</strong>
                    <div style={{ display: 'flex', gap: 8 }}>
                      <button
                        type="button"
                        className="btn btn-primary"
                        onClick={() => setActiveNav('emplois-formateurs')}
                        style={{ height: 30, padding: '0 12px', fontSize: 12 }}
                      >
                        Configurer les emplois formateurs →
                      </button>
                      <button
                        type="button"
                        className="btn btn-ghost"
                        onClick={() => setGenerationError(null)}
                        style={{ height: 30, padding: '0 10px', fontSize: 12 }}
                      >
                        Fermer
                      </button>
                    </div>
                  </div>
                  {generationError.diagnostics && generationError.diagnostics.length > 0 && (
                    <ul style={{ margin: '8px 0 0 18px', padding: 0 }}>
                      {generationError.diagnostics.map((d, idx) => (
                        <li key={idx} style={{ marginTop: 2 }}>{d}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', margin: '12px 0 4px' }}>
                {[
                  { id: 'formateurs', label: '1 · Emploi des formateurs' },
                  { id: 'stagiaires', label: '2 · Emploi des stagiaires' },
                  { id: 'salles', label: '3 · Emploi des salles' },
                ].map(v => (
                  <button
                    key={v.id}
                    className={`btn ${emploiVue === v.id ? 'btn-primary' : 'btn-ghost'}`}
                    onClick={() => setEmploiVue(v.id)}
                  >
                    {v.label}
                  </button>
                ))}
                <span style={{ fontSize: 12, color: '#64748b' }}>
                  L'emploi des formateurs est généré en premier ; ceux des stagiaires et des salles en sont dérivés.
                </span>
              </div>

              {dernierePipeline && dernierePipeline.numero === selectedSemaine?.numero && (
                <PipelineGeneration
                  resume={dernierePipeline.resume}
                  numeroSemaine={dernierePipeline.numero}
                  onClose={() => setDernierePipeline(null)}
                />
              )}

              {/* ── Official Header ── */}
              <div style={{ textAlign: 'center', margin: '16px 0 12px' }}>
                <h2 style={{ margin: 0, fontSize: 22, fontWeight: 700, color: '#0f2d5e' }}>
                  Emploi du temps — {institute.shortName}
                </h2>
                {selectedSemaine && (
                  <p style={{ margin: '6px 0 0', color: '#64748b', fontSize: 13 }}>
                    Semaine {selectedSemaine.numero} : du {formatDate(selectedSemaine.date_debut)} au {formatDate(selectedSemaine.date_fin)}
                    {' · '}
                    <strong>{seances.length}</strong> séances planifiées
                    {' · '}
                    <span style={{ color: '#4338ca', fontWeight: 600 }}>{nbSeancesManuelles} manuelles/verrouillées</span>
                    {' · '}
                    <span style={{ color: '#16a34a' }}>{seances.filter(s => s.statut === 'valide').length} validées</span>
                    {' · '}
                    <span style={{ color: '#d97706' }}>{seances.filter(s => s.statut === 'brouillon').length} brouillon</span>
                  </p>
                )}
              </div>

              {nbSeancesManuelles > 0 && (
                <div style={{
                  background: '#eef2ff',
                  border: '1px solid #c7d2fe',
                  borderRadius: 6,
                  padding: '8px 14px',
                  margin: '0 0 10px',
                  fontSize: 12.5,
                  color: '#312e81',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  flexWrap: 'wrap',
                  gap: 8,
                }}>
                  <span>
                    <span className="manual-badge" style={{ marginRight: 8 }}>Manuelle</span>
                    <strong>{nbSeancesManuelles} séance(s) manuelle(s) / verrouillée(s)</strong> seront conservées à l'identique lors de la génération.
                  </span>
                  <span style={{ fontSize: 11.5, color: '#4338ca' }}>
                    Légende : bordure indigo = séance figée · cliquez sur une séance pour la modifier ou la rendre régénérable.
                  </span>
                </div>
              )}

              {emploiVue === 'stagiaires' && (<>
              {/* ── Synthèse compacte par groupe ── */}
              <div className="group-summary-strip">
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                  <strong style={{ color: '#0f2d5e' }}>
                    Synthèse groupes ({syntheseGlobaleGroupes.totaux.total}) :
                  </strong>
                  <span className="gs-alert-pill gs-alert-ok">
                    {syntheseGlobaleGroupes.totaux.ok} conformes
                  </span>
                  {syntheseGlobaleGroupes.totaux.sous_charge > 0 && (
                    <span className="gs-alert-pill gs-alert-sous_charge">
                      {syntheseGlobaleGroupes.totaux.sous_charge} sous-charge
                    </span>
                  )}
                  {syntheseGlobaleGroupes.totaux.surcharge > 0 && (
                    <span className="gs-alert-pill gs-alert-surcharge">
                      {syntheseGlobaleGroupes.totaux.surcharge} surcharge
                    </span>
                  )}
                  {syntheseGlobaleGroupes.totaux.conflit > 0 && (
                    <span className="gs-alert-pill gs-alert-conflit">
                      {syntheseGlobaleGroupes.totaux.conflit} conflit(s)
                    </span>
                  )}
                  <span style={{ color: syntheseGlobaleGroupes.totaux.trous > 0 ? '#b45309' : '#475569', fontWeight: 600 }}>
                    Trous totaux : {syntheseGlobaleGroupes.totaux.trous}
                  </span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                  {(syntheseGlobaleGroupes.totaux.conflit + syntheseGlobaleGroupes.totaux.surcharge + syntheseGlobaleGroupes.totaux.sous_charge > 0 || alertGroupesOnly) && (
                    <button
                      type="button"
                      className={`btn ${alertGroupesOnly ? 'btn-warning' : 'btn-ghost'}`}
                      style={{ padding: '4px 10px', fontSize: 12 }}
                      onClick={() => setAlertGroupesOnly(v => !v)}
                    >
                      {alertGroupesOnly
                        ? 'Afficher tous les groupes'
                        : `Alertes uniquement (${syntheseGlobaleGroupes.totaux.conflit + syntheseGlobaleGroupes.totaux.surcharge + syntheseGlobaleGroupes.totaux.sous_charge})`}
                    </button>
                  )}
                  <button
                    type="button"
                    className={`btn ${showSyntheseGroupes ? 'btn-primary' : 'btn-ghost'}`}
                    style={{ padding: '4px 10px', fontSize: 12 }}
                    onClick={() => setShowSyntheseGroupes(v => !v)}
                  >
                    {showSyntheseGroupes ? 'Masquer le récapitulatif' : 'Récapitulatif détaillé'}
                  </button>
                </div>
              </div>

              {showSyntheseGroupes && syntheseGlobaleGroupes.visibleGroupes.length > 0 && (
                <div className="group-summary-drawer">
                  <table>
                    <thead>
                      <tr>
                        <th>Groupe</th>
                        <th>Réalisé / Prévu</th>
                        <th>Séances</th>
                        <th>Jours présence</th>
                        <th>Trous</th>
                        <th>Matin / Après-midi</th>
                        <th>Statut</th>
                      </tr>
                    </thead>
                    <tbody>
                      {syntheseGlobaleGroupes.visibleGroupes.map(g => {
                        const gs = groupSummaries[g.id]
                        if (!gs) return null
                        const ecartSigne = gs.ecartPrevu !== null
                          ? (gs.ecartPrevu > 0 ? `+${formatHeures(gs.ecartPrevu)}` : formatHeures(gs.ecartPrevu))
                          : null
                        return (
                          <tr key={g.id}>
                            <td style={{ fontWeight: 700, color: '#0f172a' }}>{formatGroupeDisplay(g.code)}</td>
                            <td>
                              <strong>{formatHeures(gs.heures)} h</strong>
                              {gs.heuresPrevues !== null ? (
                                <span style={{ color: '#475569', marginLeft: 4 }}>
                                  / {formatHeures(gs.heuresPrevues)} h ({ecartSigne} h)
                                </span>
                              ) : (
                                <span style={{ color: '#94a3b8', marginLeft: 4 }}>(prévision indisponible)</span>
                              )}
                            </td>
                            <td>{gs.nbSeances}</td>
                            <td>{gs.joursPresence} j</td>
                            <td className={gs.trous > 0 ? 'gs-trou-warn' : ''}>{gs.trous}</td>
                            <td>
                              M : {gs.nbMatin} ({formatHeures(gs.heuresMatin)} h) · AM : {gs.nbApm} ({formatHeures(gs.heuresApm)} h)
                            </td>
                            <td title={gs.alerteMotif || ''}>
                              <span className={`gs-alert-pill gs-alert-${gs.statut}`}>{gs.label}</span>
                              {gs.alerteMotif && (
                                <span style={{ marginLeft: 6, fontSize: 11, color: '#64748b' }}>{gs.alerteMotif}</span>
                              )}
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              )}

              {/* ── Notice Admin Edit ── */}
              <div style={{ background: '#eff6ff', border: '1px solid #bfdbfe', borderRadius: 6, padding: '10px 16px', margin: '14px 0 8px', fontSize: 12.5, color: '#1e40af', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                <span>
                  <strong>Modification directe :</strong> Cliquez sur n'importe quelle séance du tableau pour la modifier (Formateur, Module, Salle, Créneau, Statut) ou cliquez sur une case vide pour ajouter une nouvelle séance.
                </span>
              </div>

              {/* ── THE EXACT NTIC2 TABLE ── */}
              {loadingSeances ? (
                <div className="loading-state">
                  Chargement de l'emploi du temps de la semaine {selectedSemaine?.numero}…
                </div>
              ) : displayedSections.length === 0 ? (
                <div className="empty-state">
                  <h3>Aucun groupe trouvé</h3>
                  <p>Essayez de modifier vos filtres de recherche, d'alerte ou de section.</p>
                </div>
              ) : (
                <div className="table-container">
                  <table className="ntic-table">
                    <thead>
                      <tr>
                        <th rowSpan={3}>Groupe</th>
                        <th rowSpan={3}>Information</th>
                        <th colSpan={4}>Lundi</th>
                        <th colSpan={4}>Mardi</th>
                        <th colSpan={4}>Mercredi</th>
                        <th colSpan={4}>Jeudi</th>
                        <th colSpan={4}>Vendredi</th>
                        <th colSpan={4}>Samedi</th>
                        <th rowSpan={3}>Effectif</th>
                      </tr>

                      <tr>
                        <th>SEANCE 1</th>
                        <th>SEANCE 2</th>
                        <th>SEANCE 3</th>
                        <th>SEANCE 4</th>

                        <th>SEANCE 1</th>
                        <th>SEANCE 2</th>
                        <th>SEANCE 3</th>
                        <th>SEANCE 4</th>

                        <th>SEANCE 1</th>
                        <th>SEANCE 2</th>
                        <th>SEANCE 3</th>
                        <th>SEANCE 4</th>

                        <th>SEANCE 1</th>
                        <th>SEANCE 2</th>
                        <th>SEANCE 3</th>
                        <th>SEANCE 4</th>

                        <th>SEANCE 1</th>
                        <th>SEANCE 2</th>
                        <th>SEANCE 3</th>
                        <th>SEANCE 4</th>

                        <th>SEANCE 1</th>
                        <th>SEANCE 2</th>
                        <th>SEANCE 3</th>
                        <th>SEANCE 4</th>
                      </tr>

                      <tr className="horaire">
                        {/* Lundi: 08h00-13h00 matin, 13h30-18h30 après-midi */}
                        <th>08h00-10h30</th>
                        <th>10h30-13h00</th>
                        <th>13h30-16h00</th>
                        <th>16h00-18h30</th>

                        {/* Mardi */}
                        <th>08h00-10h30</th>
                        <th>10h30-13h00</th>
                        <th>13h30-16h00</th>
                        <th>16h00-18h30</th>

                        {/* Mercredi */}
                        <th>08h00-10h30</th>
                        <th>10h30-13h00</th>
                        <th>13h30-16h00</th>
                        <th>16h00-18h30</th>

                        {/* Jeudi */}
                        <th>08h00-10h30</th>
                        <th>10h30-13h00</th>
                        <th>13h30-16h00</th>
                        <th>16h00-18h30</th>

                        {/* Vendredi: 08h00-12h30 matin, 14h30-18h30 après-midi */}
                        <th>08h00-10h30</th>
                        <th>10h30-12h30</th>
                        <th>14h30-16h30</th>
                        <th>16h30-18h30</th>

                        {/* Samedi */}
                        <th>08h00-10h30</th>
                        <th>10h30-13h00</th>
                        <th>13h30-16h00</th>
                        <th>16h00-18h30</th>
                      </tr>
                    </thead>

                    <tbody>
                      {displayedSections.map(section => (
                        <Fragment key={section.id}>
                          {/* ── Section Title Banner (e.g. DEV 1ÈRE ANNÉE, DEV 2ÈME ANNÉE) ── */}
                          <tr className="section-divider-row">
                            <td colSpan={27} className="section-divider-cell">
                              {section.title}
                            </td>
                          </tr>

                          {section.groupes.map(groupe => {
                            const displayCode = formatGroupeDisplay(groupe.code)
                            const gs = groupSummaries[groupe.id]
                            const ecartStr = gs?.ecartPrevu !== null && gs?.ecartPrevu !== undefined && gs.ecartPrevu !== 0
                              ? ` (${gs.ecartPrevu > 0 ? '+' : ''}${formatHeures(gs.ecartPrevu)} h)`
                              : ''

                            return (
                              <Fragment key={groupe.id}>
                                {/* ROW 1: FORMATEUR */}
                                <tr>
                                  <td
                                    rowSpan={3}
                                    className="groupe group-summary-cell"
                                    title={gs ? (
                                      `${displayCode} — ${gs.label}` +
                                      (gs.alerteMotif ? ` (${gs.alerteMotif})` : '') +
                                      ` | Réalisé : ${formatHeures(gs.heures)} h` +
                                      (gs.heuresPrevues !== null ? ` / Prévu : ${formatHeures(gs.heuresPrevues)} h${ecartStr}` : '') +
                                      ` | ${gs.nbSeances} séance(s) sur ${gs.joursPresence} jour(s)` +
                                      ` | ${gs.trous} trou(x)` +
                                      ` | Matin : ${gs.nbMatin} (${formatHeures(gs.heuresMatin)} h) · Après-midi : ${gs.nbApm} (${formatHeures(gs.heuresApm)} h)`
                                    ) : displayCode}
                                  >
                                    <div className="group-summary-head">
                                      <span>{displayCode}</span>
                                      {gs && (
                                        <span className={`gs-alert-pill gs-alert-${gs.statut}`}>
                                          {gs.label}
                                        </span>
                                      )}
                                    </div>
                                    {gs && (
                                      <div className="group-summary-meta">
                                        <div className="group-summary-line">
                                          <span>
                                            <strong>
                                              {gs.heuresPrevues !== null
                                                ? `${formatHeures(gs.heures)} / ${formatHeures(gs.heuresPrevues)} h`
                                                : `${formatHeures(gs.heures)} h`}
                                            </strong>
                                          </span>
                                          <span>{gs.nbSeances} séan.</span>
                                        </div>
                                        <div className="group-summary-line">
                                          <span>{gs.joursPresence} j prés.</span>
                                          <span className={gs.trous > 0 ? 'gs-trou-warn' : ''}>
                                            {gs.trous} trou{gs.trous > 1 ? 's' : ''}
                                          </span>
                                        </div>
                                        <div className="group-summary-line">
                                          <span>M {gs.nbMatin} ({formatHeures(gs.heuresMatin)}h)</span>
                                          <span>AM {gs.nbApm} ({formatHeures(gs.heuresApm)}h)</span>
                                        </div>
                                      </div>
                                    )}
                                  </td>
                                  <td className="type">FORMATEUR</td>

                                  {ALL_24_SLOTS.map(slot => {
                                    const s = seanceMap[`${groupe.id}_${slot.jour}_${slot.seance}`]
                                    const underlying = seanceMapAll[`${groupe.id}_${slot.jour}_${slot.seance}`]
                                    const profLabel = s ? formatProfDisplay(s.professeurs) : ''
                                    const estManuelle = s && s.origine === 'manuelle'
                                    const estVerrouillee = s && Boolean(s.verrouillee)

                                    return (
                                      <td
                                        key={`prof_${groupe.id}_${slot.jour}_${slot.seance}`}
                                        className={s ? `${estManuelle || estVerrouillee ? 'cell-manuelle ' : ''}cell-clickable` : 'vide cell-clickable'}
                                        onClick={() => (s || underlying) ? setEditSeance(s || underlying) : handleCellClickEmpty(groupe, slot.jour, slot.seance)}
                                        title={s
                                          ? `${s.module_intitule} | Formateur: ${s.professeurs?.map(p => p.prof_nom).join(', ') || '—'} | Salle: ${s.salle_nom || (s.mode === 'distance' ? 'TEAM' : '—')}${estManuelle ? ' | [Manuelle · Verrouillée]' : estVerrouillee ? ' | [Verrouillée]' : ''} | Cliquez pour modifier`
                                          : `Cliquer pour ajouter une séance (${displayCode} - ${slot.jourNom} S${slot.seance})`
                                        }
                                      >
                                        {profLabel}
                                      </td>
                                    )
                                  })}

                                  <td rowSpan={3} className="effectif">{groupe.effectif || 25}</td>
                                </tr>

                                {/* ROW 2: MODULE */}
                                <tr>
                                  <td className="type">MODULE</td>

                                  {ALL_24_SLOTS.map(slot => {
                                    const s = seanceMap[`${groupe.id}_${slot.jour}_${slot.seance}`]
                                    const underlying = seanceMapAll[`${groupe.id}_${slot.jour}_${slot.seance}`]
                                    const estManuelle = s && s.origine === 'manuelle'
                                    const estVerrouillee = s && Boolean(s.verrouillee)

                                    return (
                                      <td
                                        key={`mod_${groupe.id}_${slot.jour}_${slot.seance}`}
                                        className={s ? `module ${estManuelle || estVerrouillee ? 'cell-manuelle ' : ''}cell-clickable` : 'vide cell-clickable'}
                                        onClick={() => (s || underlying) ? setEditSeance(s || underlying) : handleCellClickEmpty(groupe, slot.jour, slot.seance)}
                                        title={s
                                          ? `${s.module_intitule} (${s.module_code})${s.nature === 'examen' ? ' — EFM (examen de fin de module)' : ''}${estManuelle ? ' | [Manuelle · Verrouillée]' : estVerrouillee ? ' | [Verrouillée]' : ''} | Cliquez pour modifier`
                                          : `Cliquer pour ajouter une séance (${displayCode} - ${slot.jourNom} S${slot.seance})`
                                        }
                                      >
                                        {s ? (
                                          <span style={{ display: 'inline-flex', flexDirection: 'column', alignItems: 'flex-start', gap: 2 }}>
                                            {(s.nature === 'examen' || estManuelle || estVerrouillee) && (
                                              <span style={{ display: 'inline-flex', gap: 3, flexWrap: 'wrap' }}>
                                                {s.nature === 'examen' && <span className="efm-badge">EFM</span>}
                                                {estManuelle && <span className="manual-badge">Manuelle</span>}
                                                {!estManuelle && estVerrouillee && <span className="lock-badge">Verrouillée</span>}
                                              </span>
                                            )}
                                            <span>{s.module_intitule || s.module_code}</span>
                                          </span>
                                        ) : ''}
                                      </td>
                                    )
                                  })}
                                </tr>

                                {/* ROW 3: SALLE */}
                                <tr>
                                  <td className="type">SALLE</td>

                                  {ALL_24_SLOTS.map(slot => {
                                    const s = seanceMap[`${groupe.id}_${slot.jour}_${slot.seance}`]
                                    const underlying = seanceMapAll[`${groupe.id}_${slot.jour}_${slot.seance}`]
                                    const salleLabel = s ? (s.salle_nom || (s.mode === 'distance' ? 'TEAM' : '—')) : ''
                                    const estManuelle = s && s.origine === 'manuelle'
                                    const estVerrouillee = s && Boolean(s.verrouillee)

                                    return (
                                      <td
                                        key={`sal_${groupe.id}_${slot.jour}_${slot.seance}`}
                                        className={s ? `${estManuelle || estVerrouillee ? 'cell-manuelle ' : ''}cell-clickable` : 'vide cell-clickable'}
                                        onClick={() => (s || underlying) ? setEditSeance(s || underlying) : handleCellClickEmpty(groupe, slot.jour, slot.seance)}
                                        title={s
                                          ? `Salle: ${salleLabel}${estManuelle ? ' | [Manuelle · Verrouillée]' : estVerrouillee ? ' | [Verrouillée]' : ''} | Cliquez pour modifier`
                                          : `Cliquer pour ajouter une séance (${displayCode} - ${slot.jourNom} S${slot.seance})`
                                        }
                                      >
                                        {salleLabel}
                                      </td>
                                    )
                                  })}
                                </tr>
                              </Fragment>
                            )
                          })}
                        </Fragment>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              </>)}

              {emploiVue !== 'stagiaires' && (
                loadingSeances ? (
                  <div className="loading-state">
                    Chargement de l'emploi du temps de la semaine {selectedSemaine?.numero}…
                  </div>
                ) : (
                  <EmploiParRessource
                    mode={emploiVue === 'formateurs' ? 'formateur' : 'salle'}
                    seances={filteredSeances}
                    professeurs={professeurs}
                    salles={salles}
                    jours={JOURS}
                    slots={ALL_24_SLOTS}
                    formatGroupe={formatGroupeDisplay}
                    formatProf={formatProfDisplay}
                    onSelectSeance={setEditSeance}
                  />
                )
              )}
            </>
          )}

          {/* ── GROUPES VIEW ── */}
          {activeNav === 'groupes' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
              {/* Header card */}
              <div style={{
                background: '#fff',
                borderRadius: 12,
                padding: '20px 24px',
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)',
                border: '1px solid #e2e8f0',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                flexWrap: 'wrap',
                gap: 16
              }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <h2 style={{ margin: 0, fontSize: 20, color: '#0f2d5e', fontWeight: 700 }}>
                      Gestion des Groupes
                    </h2>
                    <span style={{
                      background: '#eff6ff',
                      color: '#1a5fa8',
                      fontSize: 12,
                      fontWeight: 700,
                      padding: '3px 10px',
                      borderRadius: 20,
                      border: '1px solid #bfdbfe'
                    }}>
                      {groupes.length} groupes
                    </span>
                  </div>
                  <p style={{ margin: '4px 0 0', fontSize: 13, color: '#64748b' }}>
                    Effectif total : <strong>{groupes.reduce((a, g) => a + (g.effectif || 0), 0)}</strong> stagiaires • Structure pédagogique de l'établissement
                  </p>
                </div>

                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => {
                    setEditingGroupe(null)
                    setGroupeModalOpen(true)
                  }}
                  style={{ padding: '0 20px', height: 40, fontSize: 13, boxShadow: '0 2px 6px rgba(26,95,168,0.25)' }}
                >
                  + Ajouter un Groupe
                </button>
              </div>

              {/* Filters toolbar */}
              <div style={{
                background: '#fff',
                borderRadius: 12,
                padding: '16px 20px',
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)',
                border: '1px solid #e2e8f0',
                display: 'flex',
                alignItems: 'center',
                gap: 14,
                flexWrap: 'wrap'
              }}>
                <div style={{ flex: '1 1 240px', minWidth: 200 }}>
                  <input
                    type="text"
                    placeholder="Rechercher un groupe (ex: DEV101, TSM, Full Stack...)"
                    value={groupeSearch}
                    onChange={e => setGroupeSearch(e.target.value)}
                    style={{
                      width: '100%',
                      height: 38,
                      padding: '0 12px',
                      border: '1.5px solid #e2e8f0',
                      borderRadius: 8,
                      fontSize: 13,
                      outline: 'none',
                      background: '#f8fafc'
                    }}
                  />
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <label style={{ fontSize: 12, fontWeight: 600, color: '#64748b' }}>Filière :</label>
                  <select
                    value={groupeFiliereFilter}
                    onChange={e => setGroupeFiliereFilter(e.target.value)}
                    style={{
                      height: 38,
                      padding: '0 12px',
                      border: '1.5px solid #e2e8f0',
                      borderRadius: 8,
                      fontSize: 13,
                      background: '#fff',
                      outline: 'none',
                      cursor: 'pointer'
                    }}
                  >
                    <option value="all">Toutes les filières</option>
                    {filieres.map(f => (
                      <option key={f.id} value={f.id}>{f.intitule} ({f.code})</option>
                    ))}
                  </select>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <label style={{ fontSize: 12, fontWeight: 600, color: '#64748b' }}>Année :</label>
                  <select
                    value={groupeAnneeFilter}
                    onChange={e => setGroupeAnneeFilter(e.target.value)}
                    style={{
                      height: 38,
                      padding: '0 12px',
                      border: '1.5px solid #e2e8f0',
                      borderRadius: 8,
                      fontSize: 13,
                      background: '#fff',
                      outline: 'none',
                      cursor: 'pointer'
                    }}
                  >
                    <option value="all">Toutes les années</option>
                    <option value="1">1ère Année</option>
                    <option value="2">2ème Année</option>
                    <option value="3">3ème Année</option>
                  </select>
                </div>

                {(groupeSearch || groupeFiliereFilter !== 'all' || groupeAnneeFilter !== 'all') && (
                  <button
                    type="button"
                    className="btn btn-ghost"
                    onClick={() => {
                      setGroupeSearch('')
                      setGroupeFiliereFilter('all')
                      setGroupeAnneeFilter('all')
                    }}
                    style={{ height: 38, padding: '0 12px', fontSize: 12 }}
                  >
                    Réinitialiser les filtres
                  </button>
                )}

                <div style={{ marginLeft: 'auto', fontSize: 12, color: '#64748b' }}>
                  Affichage de <strong>{filteredGroupesList.length}</strong> sur {groupes.length} groupes
                </div>
              </div>

              {/* Table Card */}
              <div style={{
                background: '#fff',
                borderRadius: 12,
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)',
                border: '1px solid #e2e8f0',
                overflow: 'hidden'
              }}>
                <div style={{ overflowX: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', textAlign: 'left', fontSize: 13 }}>
                    <thead>
                      <tr style={{ background: '#f8fafc', borderBottom: '2px solid #e2e8f0', color: '#475569' }}>
                        <th style={{ padding: '14px 18px' }}>Code Affiché</th>
                        <th style={{ padding: '14px 18px' }}>Code BDD</th>
                        <th style={{ padding: '14px 18px' }}>Filière</th>
                        <th style={{ padding: '14px 18px', textAlign: 'center' }}>Année</th>
                        <th style={{ padding: '14px 18px', textAlign: 'center' }}>Effectif</th>
                        <th style={{ padding: '14px 18px' }}>Mode</th>
                        <th style={{ padding: '14px 18px' }}>Régime</th>
                        <th style={{ padding: '14px 18px', textAlign: 'right' }}>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredGroupesList.length === 0 ? (
                        <tr>
                          <td colSpan={8} style={{ padding: 48, textAlign: 'center', color: '#94a3b8' }}>

                            <div style={{ fontWeight: 600, fontSize: 15, color: '#475569' }}>Aucun groupe trouvé</div>
                            <div style={{ fontSize: 13, marginTop: 4 }}>Essayez de modifier vos critères de recherche</div>
                          </td>
                        </tr>
                      ) : (
                        filteredGroupesList.map(g => (
                          <tr
                            key={g.id}
                            style={{
                              borderBottom: '1px solid #f1f5f9',
                              transition: 'background 0.15s'
                            }}
                            onMouseEnter={e => e.currentTarget.style.background = '#f8fafc'}
                            onMouseLeave={e => e.currentTarget.style.background = 'transparent'}
                          >
                            <td style={{ padding: '14px 18px', fontWeight: 700, color: '#1e3a8a' }}>
                              <span style={{
                                background: '#eff6ff',
                                color: '#1e40af',
                                padding: '4px 10px',
                                borderRadius: 6,
                                border: '1px solid #bfdbfe'
                              }}>
                                {formatGroupeDisplay(g.code)}
                              </span>
                            </td>
                            <td style={{ padding: '14px 18px', fontWeight: 600, color: '#334155' }}>
                              {g.code}
                            </td>
                            <td style={{ padding: '14px 18px' }}>
                              <div style={{ fontWeight: 600, color: '#0f172a' }}>{g.filiere_nom}</div>
                              <div style={{ fontSize: 11, color: '#64748b' }}>{g.filiere_code}</div>
                            </td>
                            <td style={{ padding: '14px 18px', textAlign: 'center' }}>
                              <span style={{
                                background: g.annee_etude === 1 ? '#f0fdf4' : (g.annee_etude === 2 ? '#eff6ff' : '#fdf4ff'),
                                color: g.annee_etude === 1 ? '#15803d' : (g.annee_etude === 2 ? '#1d4ed8' : '#86198f'),
                                padding: '3px 8px',
                                borderRadius: 6,
                                fontSize: 12,
                                fontWeight: 600
                              }}>
                                {g.annee_etude}ère / ème
                              </span>
                            </td>
                            <td style={{ padding: '14px 18px', textAlign: 'center', fontWeight: 700, color: '#0f172a' }}>
                              {g.effectif}
                            </td>
                            <td style={{ padding: '14px 18px', color: '#475569' }}>
                              {g.mode_formation_libelle || g.mode_formation || 'Présentiel'}
                            </td>
                            <td style={{ padding: '14px 18px', color: '#64748b', fontSize: 12 }}>
                              <span style={{ background: '#f1f5f9', padding: '2px 6px', borderRadius: 4 }}>
                                {g.regime || 'CDJ'}
                              </span>
                            </td>
                            <td style={{ padding: '14px 18px', textAlign: 'right' }}>
                              <div style={{ display: 'inline-flex', gap: 6 }}>
                                <button
                                  type="button"
                                  onClick={() => {
                                    setEditingGroupe(g)
                                    setGroupeModalOpen(true)
                                  }}
                                  title="Modifier le groupe"
                                  style={{
                                    padding: '6px 12px',
                                    borderRadius: 6,
                                    border: '1px solid #bfdbfe',
                                    background: '#eff6ff',
                                    color: '#1d4ed8',
                                    fontSize: 12,
                                    fontWeight: 600,
                                    cursor: 'pointer',
                                    display: 'inline-flex',
                                    alignItems: 'center',
                                    gap: 4,
                                    transition: 'all 0.15s'
                                  }}
                                  onMouseEnter={e => {
                                    e.currentTarget.style.background = '#dbeafe'
                                  }}
                                  onMouseLeave={e => {
                                    e.currentTarget.style.background = '#eff6ff'
                                  }}
                                >
                                  Modifier
                                </button>

                                <button
                                  type="button"
                                  onClick={() => setDeletingGroupe(g)}
                                  title="Supprimer le groupe"
                                  style={{
                                    padding: '6px 12px',
                                    borderRadius: 6,
                                    border: '1px solid #fecaca',
                                    background: '#fef2f2',
                                    color: '#b91c1c',
                                    fontSize: 12,
                                    fontWeight: 600,
                                    cursor: 'pointer',
                                    display: 'inline-flex',
                                    alignItems: 'center',
                                    gap: 4,
                                    transition: 'all 0.15s'
                                  }}
                                  onMouseEnter={e => {
                                    e.currentTarget.style.background = '#fee2e2'
                                  }}
                                  onMouseLeave={e => {
                                    e.currentTarget.style.background = '#fef2f2'
                                  }}
                                >
                                  Supprimer
                                </button>
                              </div>
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* ── FORMATEURS VIEW ── */}
          {activeNav === 'profs' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
              {/* Header card */}
              <div style={{
                background: '#fff',
                borderRadius: 12,
                padding: '20px 24px',
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)',
                border: '1px solid #e2e8f0',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                flexWrap: 'wrap',
                gap: 16
              }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <h2 style={{ margin: 0, fontSize: 20, color: '#0f2d5e', fontWeight: 700 }}>
                      Gestion des Formateurs
                    </h2>
                    <span style={{
                      background: '#f0fdf4',
                      color: '#15803d',
                      fontSize: 12,
                      fontWeight: 700,
                      padding: '3px 10px',
                      borderRadius: 20,
                      border: '1px solid #bbf7d0'
                    }}>
                      {professeurs.length} formateurs
                    </span>
                  </div>
                  <p style={{ margin: '4px 0 0', fontSize: 13, color: '#64748b' }}>
                    Corps professoral de l'établissement • Disponibilités et salles préférées
                  </p>
                </div>

                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => {
                    setEditingProf(null)
                    setProfModalOpen(true)
                  }}
                  style={{ padding: '0 20px', height: 40, fontSize: 13, boxShadow: '0 2px 6px rgba(26,95,168,0.25)' }}
                >
                  + Ajouter un Formateur
                </button>
              </div>

              {/* Filters toolbar */}
              <div style={{
                background: '#fff',
                borderRadius: 12,
                padding: '16px 20px',
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)',
                border: '1px solid #e2e8f0',
                display: 'flex',
                alignItems: 'center',
                gap: 14,
                flexWrap: 'wrap'
              }}>
                <div style={{ flex: '1 1 260px', minWidth: 200 }}>
                  <input
                    type="text"
                    placeholder="Rechercher un formateur (nom, matricule, email...)"
                    value={profSearch}
                    onChange={e => setProfSearch(e.target.value)}
                    style={{
                      width: '100%',
                      height: 38,
                      padding: '0 12px',
                      border: '1.5px solid #e2e8f0',
                      borderRadius: 8,
                      fontSize: 13,
                      outline: 'none',
                      background: '#f8fafc'
                    }}
                  />
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <label style={{ fontSize: 12, fontWeight: 600, color: '#64748b' }}>Statut :</label>
                  <select
                    value={profStatutFilter}
                    onChange={e => setProfStatutFilter(e.target.value)}
                    style={{
                      height: 38,
                      padding: '0 12px',
                      border: '1.5px solid #e2e8f0',
                      borderRadius: 8,
                      fontSize: 13,
                      background: '#fff',
                      outline: 'none',
                      cursor: 'pointer'
                    }}
                  >
                    <option value="all">Tous les statuts</option>
                    <option value="permanent">Permanent</option>
                    <option value="vacataire">Vacataire</option>
                  </select>
                </div>

                {(profSearch || profStatutFilter !== 'all') && (
                  <button
                    type="button"
                    className="btn btn-ghost"
                    onClick={() => {
                      setProfSearch('')
                      setProfStatutFilter('all')
                    }}
                    style={{ height: 38, padding: '0 12px', fontSize: 12 }}
                  >
                    Réinitialiser
                  </button>
                )}

                <div style={{ marginLeft: 'auto', fontSize: 12, color: '#64748b' }}>
                  Affichage de <strong>{filteredProfsList.length}</strong> sur {professeurs.length} formateurs
                </div>
              </div>

              {/* Table Card */}
              <div style={{
                background: '#fff',
                borderRadius: 12,
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)',
                border: '1px solid #e2e8f0',
                overflow: 'hidden'
              }}>
                <div style={{ overflowX: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', textAlign: 'left', fontSize: 13 }}>
                    <thead>
                      <tr style={{ background: '#f8fafc', borderBottom: '2px solid #e2e8f0', color: '#475569' }}>
                        <th style={{ padding: '14px 18px' }}>Nom Complet</th>
                        <th style={{ padding: '14px 18px' }}>Nom Affiché (Emploi)</th>
                        <th style={{ padding: '14px 18px' }}>Matricule</th>
                        <th style={{ padding: '14px 18px' }}>Email</th>
                        <th style={{ padding: '14px 18px' }}>Modules affectés</th>
                        <th style={{ padding: '14px 18px', textAlign: 'center' }}>Statut</th>
                        <th style={{ padding: '14px 18px', textAlign: 'center' }}>Présence</th>
                        <th style={{ padding: '14px 18px', textAlign: 'center' }}>Salle préf. Matin</th>
                        <th style={{ padding: '14px 18px', textAlign: 'center' }}>Salle préf. Après-midi</th>
                        <th style={{ padding: '14px 18px', textAlign: 'right' }}>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredProfsList.length === 0 ? (
                        <tr>
                          <td colSpan={10} style={{ padding: 48, textAlign: 'center', color: '#94a3b8' }}>

                            <div style={{ fontWeight: 600, fontSize: 15, color: '#475569' }}>Aucun formateur trouvé</div>
                            <div style={{ fontSize: 13, marginTop: 4 }}>Modifiez votre filtre ou terme de recherche</div>
                          </td>
                        </tr>
                      ) : (
                        filteredProfsList.map(p => (
                          <tr
                            key={p.id}
                            style={{
                              borderBottom: '1px solid #f1f5f9',
                              transition: 'background 0.15s'
                            }}
                            onMouseEnter={e => e.currentTarget.style.background = '#f8fafc'}
                            onMouseLeave={e => e.currentTarget.style.background = 'transparent'}
                          >
                            <td style={{ padding: '14px 18px', fontWeight: 600, color: '#0f172a' }}>
                              {p.nom_complet}
                            </td>
                            <td style={{ padding: '14px 18px', fontWeight: 700, color: '#1e3a8a' }}>
                              <span style={{
                                background: '#eff6ff',
                                color: '#1e40af',
                                padding: '3px 8px',
                                borderRadius: 6,
                                border: '1px solid #bfdbfe',
                                fontSize: 12
                              }}>
                                {formatProfDisplay([{ prof_nom: p.nom_complet }])}
                              </span>
                            </td>
                            <td style={{ padding: '14px 18px', color: '#64748b', fontFamily: 'monospace' }}>
                              {p.matricule || '—'}
                            </td>
                            <td style={{ padding: '14px 18px', color: '#475569' }}>
                              {p.email || '—'}
                            </td>
                            <td style={{ padding: '14px 18px' }}>
                              {(p.modules || []).length === 0 ? (
                                <span style={{ color: '#94a3b8', fontSize: 11 }}>Aucun — voir Affectations</span>
                              ) : (
                                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                                  {(p.modules || []).slice(0, 3).map(m => (
                                    <span
                                      key={m.id}
                                      title={(() => {
                                        const codes = groupesAssignesProf(p, m.id)
                                        return codes.length
                                          ? `${m.intitule} — Groupes : ${codes.join(', ')}`
                                          : m.intitule
                                      })()}
                                      style={{
                                        background: '#eff6ff', color: '#1d4ed8', padding: '2px 7px',
                                        borderRadius: 4, border: '1px solid #bfdbfe', fontSize: 11, fontWeight: 600
                                      }}
                                    >
                                      {m.code}
                                    </span>
                                  ))}
                                  {(p.modules || []).length > 3 && (
                                    <span style={{
                                      background: '#f1f5f9', color: '#475569', padding: '2px 7px',
                                      borderRadius: 4, border: '1px solid #e2e8f0', fontSize: 11, fontWeight: 600
                                    }}>
                                      +{(p.modules || []).length - 3}
                                    </span>
                                  )}
                                </div>
                              )}
                            </td>
                            <td style={{ padding: '14px 18px', textAlign: 'center' }}>
                              <span style={{
                                background: p.statut === 'vacataire' ? '#eff6ff' : '#f0fdf4',
                                color: p.statut === 'vacataire' ? '#1d4ed8' : '#15803d',
                                padding: '3px 8px',
                                borderRadius: 4,
                                fontSize: 11,
                                fontWeight: 600,
                                textTransform: 'capitalize'
                              }}>
                                {p.statut || 'Permanent'}
                              </span>
                            </td>
                            <td style={{ padding: '14px 18px', textAlign: 'center', fontWeight: 600, color: '#334155' }}>
                              {p.taux_presence ? `${p.taux_presence}%` : '100%'}
                            </td>
                            <td style={{ padding: '14px 18px', textAlign: 'center' }}>
                              {p.salle_preferee_matin_nom ? (
                                <span style={{
                                  background: '#fef9c3',
                                  color: '#854d0e',
                                  padding: '3px 8px',
                                  borderRadius: 4,
                                  fontSize: 11,
                                  fontWeight: 600
                                }}>
                                  {p.salle_preferee_matin_nom}
                                </span>
                              ) : '—'}
                            </td>
                            <td style={{ padding: '14px 18px', textAlign: 'center' }}>
                              {p.salle_preferee_apm_nom ? (
                                <span style={{
                                  background: '#e0e7ff',
                                  color: '#3730a3',
                                  padding: '3px 8px',
                                  borderRadius: 4,
                                  fontSize: 11,
                                  fontWeight: 600
                                }}>
                                  {p.salle_preferee_apm_nom}
                                </span>
                              ) : '—'}
                            </td>
                            <td style={{ padding: '14px 18px', textAlign: 'right' }}>
                              <div style={{ display: 'inline-flex', gap: 6 }}>
                                <button
                                  type="button"
                                  onClick={() => {
                                    setEditingProf(p)
                                    setProfModalOpen(true)
                                  }}
                                  title="Modifier le formateur"
                                  style={{
                                    padding: '6px 12px',
                                    borderRadius: 6,
                                    border: '1px solid #bfdbfe',
                                    background: '#eff6ff',
                                    color: '#1d4ed8',
                                    fontSize: 12,
                                    fontWeight: 600,
                                    cursor: 'pointer',
                                    display: 'inline-flex',
                                    alignItems: 'center',
                                    gap: 4
                                  }}
                                  onMouseEnter={e => e.currentTarget.style.background = '#dbeafe'}
                                  onMouseLeave={e => e.currentTarget.style.background = '#eff6ff'}
                                >
                                  Modifier
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setDeletingProf(p)}
                                  title="Supprimer le formateur"
                                  style={{
                                    padding: '6px 12px',
                                    borderRadius: 6,
                                    border: '1px solid #fecaca',
                                    background: '#fef2f2',
                                    color: '#b91c1c',
                                    fontSize: 12,
                                    fontWeight: 600,
                                    cursor: 'pointer',
                                    display: 'inline-flex',
                                    alignItems: 'center',
                                    gap: 4
                                  }}
                                  onMouseEnter={e => e.currentTarget.style.background = '#fee2e2'}
                                  onMouseLeave={e => e.currentTarget.style.background = '#fef2f2'}
                                >
                                  Supprimer
                                </button>
                              </div>
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* ── AFFECTATIONS VIEW ── */}
          {activeNav === 'affectations' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
              {/* Header card */}
              <div style={{
                background: '#fff',
                borderRadius: 12,
                padding: '20px 24px',
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)',
                border: '1px solid #e2e8f0',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                flexWrap: 'wrap',
                gap: 16
              }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <h2 style={{ margin: 0, fontSize: 20, color: '#0f2d5e', fontWeight: 700 }}>
                      Affectations Groupe + Module
                    </h2>
                    <span style={{
                      background: '#eff6ff',
                      color: '#1d4ed8',
                      fontSize: 12,
                      fontWeight: 700,
                      padding: '3px 10px',
                      borderRadius: 20,
                      border: '1px solid #bfdbfe'
                    }}>
                      {affectations.filter(a => a.professeur_id).length} affectation{affectations.filter(a => a.professeur_id).length > 1 ? 's' : ''} nommée{affectations.filter(a => a.professeur_id).length > 1 ? 's' : ''}
                    </span>
                  </div>
                  <p style={{ margin: '4px 0 0', fontSize: 13, color: '#64748b' }}>
                    Un besoin existe par couple Groupe + Module, même sans formateur nommé.
                  </p>
                </div>
                <div style={{
                  fontSize: 12,
                  color: '#64748b',
                  textAlign: 'right',
                  lineHeight: 1.6
                }}>
                  <strong style={{ color: '#0f2d5e' }}>{affectationRows.length}</strong> couple{affectationRows.length > 1 ? 's' : ''} groupe/module
                  <br />
                  <strong style={{ color: '#b45309' }}>
                    {affectationRows.filter(r => r.affectations.length === 0).length}
                  </strong>{' '}
                  sans formateur
                  {affectationRows.some(r => r.besoinOuvert?.statut === 'vacataire_a_recruter') && (
                    <>
                      {' · '}
                      <strong style={{ color: '#c2410c' }}>
                        {affectationRows.filter(r => r.besoinOuvert?.statut === 'vacataire_a_recruter').length}
                      </strong>{' '}
                      vacataire{affectationRows.filter(r => r.besoinOuvert?.statut === 'vacataire_a_recruter').length > 1 ? 's' : ''} à recruter
                    </>
                  )}
                </div>
              </div>

              {/* Workflow hint */}
              <div style={{
                background: '#eff6ff',
                border: '1px solid #bfdbfe',
                borderRadius: 12,
                padding: '14px 18px',
                fontSize: 12,
                color: '#1e3a8a',
                lineHeight: 1.7,
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                flexWrap: 'wrap'
              }}>
                <strong>Comment ça marche :</strong>
                <span>1. cochez les modules dans</span>
                <button
                  type="button"
                  className="btn btn-ghost"
                  style={{ padding: '2px 10px', fontSize: 11 }}
                  onClick={() => setActiveNav('filieres')}
                >
                  Filières
                </button>
                <span>2. renseignez « Heures / sem. » dans</span>
                <button
                  type="button"
                  className="btn btn-ghost"
                  style={{ padding: '2px 10px', fontSize: 11 }}
                  onClick={() => setActiveNav('modules')}
                >
                  Modules
                </button>
                <span>3. nommez un formateur ou laissez le poste « à pourvoir » / « vacataire à recruter ». Sans formateur, les séances restent planifiées.</span>
              </div>

              {/* Filters toolbar */}
              <div style={{
                background: '#fff',
                borderRadius: 12,
                padding: '16px 20px',
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)',
                border: '1px solid #e2e8f0',
                display: 'flex',
                alignItems: 'center',
                gap: 14,
                flexWrap: 'wrap'
              }}>
                <div style={{ flex: '1 1 260px', minWidth: 200 }}>
                  <input
                    type="text"
                    placeholder="Rechercher (groupe, module, formateur...)"
                    value={affectationSearch}
                    onChange={e => setAffectationSearch(e.target.value)}
                    style={{
                      width: '100%',
                      height: 38,
                      padding: '0 12px',
                      border: '1.5px solid #e2e8f0',
                      borderRadius: 8,
                      fontSize: 13,
                      outline: 'none',
                      background: '#f8fafc'
                    }}
                  />
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <label style={{ fontSize: 12, fontWeight: 600, color: '#64748b' }}>Filière :</label>
                  <select
                    value={affectationFiliereFilter}
                    onChange={e => setAffectationFiliereFilter(e.target.value)}
                    style={{
                      height: 38,
                      padding: '0 12px',
                      border: '1.5px solid #e2e8f0',
                      borderRadius: 8,
                      fontSize: 13,
                      background: '#fff',
                      outline: 'none',
                      cursor: 'pointer'
                    }}
                  >
                    <option value="all">Toutes les filières</option>
                    {filieres.map(f => (
                      <option key={f.id} value={f.id}>{f.code}</option>
                    ))}
                  </select>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <label style={{ fontSize: 12, fontWeight: 600, color: '#64748b' }}>Statut :</label>
                  <select
                    value={affectationStatutFilter}
                    onChange={e => setAffectationStatutFilter(e.target.value)}
                    style={{
                      height: 38,
                      padding: '0 12px',
                      border: '1.5px solid #e2e8f0',
                      borderRadius: 8,
                      fontSize: 13,
                      background: '#fff',
                      outline: 'none',
                      cursor: 'pointer'
                    }}
                  >
                    <option value="all">Tous</option>
                    <option value="affecte">Affectés</option>
                    <option value="a_pourvoir">À pourvoir</option>
                    <option value="vacataire">Vacataires à recruter</option>
                    <option value="sans_formateur">Sans formateur (tous)</option>
                  </select>
                </div>

                {(affectationSearch || affectationFiliereFilter !== 'all' || affectationStatutFilter !== 'all') && (
                  <button
                    type="button"
                    className="btn btn-ghost"
                    onClick={() => {
                      setAffectationSearch('')
                      setAffectationFiliereFilter('all')
                      setAffectationStatutFilter('all')
                    }}
                    style={{ height: 38, padding: '0 12px', fontSize: 12 }}
                  >
                    Réinitialiser
                  </button>
                )}

                <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 12 }}>
                  <div style={{ fontSize: 12, color: '#64748b' }}>
                    Affichage de <strong>{filteredAffectationRows.length}</strong> sur {affectationRows.length} couples
                  </div>
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => setNouvelleAffectation(true)}
                    style={{ height: 38, padding: '0 14px', fontSize: 12, whiteSpace: 'nowrap' }}
                  >
                    + Nouveau couple
                  </button>
                </div>
              </div>

              {/* Table Card */}
              <div style={{
                background: '#fff',
                borderRadius: 12,
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)',
                border: '1px solid #e2e8f0',
                overflow: 'hidden'
              }}>
                <div style={{ overflowX: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', textAlign: 'left', fontSize: 13 }}>
                    <thead>
                      <tr style={{ background: '#f8fafc', borderBottom: '2px solid #e2e8f0', color: '#475569' }}>
                        <th style={{ padding: '14px 18px' }}>Groupe</th>
                        <th style={{ padding: '14px 18px' }}>Module</th>
                        <th style={{ padding: '14px 18px', textAlign: 'center' }}>Heures / sem.</th>
                        <th style={{ padding: '14px 18px' }}>Formateur(s)</th>
                        <th style={{ padding: '14px 18px', textAlign: 'right' }}>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredAffectationRows.length === 0 ? (
                        <tr>
                          <td colSpan={5} style={{ padding: 48, textAlign: 'center', color: '#94a3b8' }}>
                            <div style={{ fontWeight: 600, fontSize: 15, color: '#475569' }}>
                              Aucun couple groupe/module à afficher
                            </div>
                            <div style={{ fontSize: 13, marginTop: 6 }}>
                              Cochez des modules dans les filières, ou créez un couple avec « + Nouveau couple ».
                            </div>
                          </td>
                        </tr>
                      ) : filteredAffectationRows.map(row => (
                        <tr key={row.key} style={{ borderBottom: '1px solid #eef2f7' }}>
                          <td style={{ padding: '12px 18px' }}>
                            <div style={{ fontWeight: 700, color: '#0f2d5e' }}>
                              {formatGroupeDisplay(row.groupe.code)}
                            </div>
                            <div style={{ fontSize: 11, color: '#64748b' }}>
                              {row.filiere?.code || row.groupe.filiere_code || '—'}
                            </div>
                          </td>
                          <td style={{ padding: '12px 18px' }}>
                            <div style={{ color: '#334155' }}>
                              <strong style={{ color: '#0f2d5e' }}>{row.module.code}</strong> — {row.module.intitule}
                            </div>
                            {row.horsFiliere && (
                              <span style={{
                                display: 'inline-block',
                                marginTop: 3,
                                background: '#fffbeb',
                                color: '#b45309',
                                border: '1px solid #fde68a',
                                borderRadius: 4,
                                padding: '1px 6px',
                                fontSize: 10,
                                fontWeight: 700
                              }}>
                                Module hors filière
                              </span>
                            )}
                          </td>
                          <td style={{ padding: '12px 18px', textAlign: 'center', fontWeight: 700, color: '#1d4ed8' }}>
                            {row.module.heures_hebdomadaires != null
                              ? `${row.module.heures_hebdomadaires} h`
                              : '—'}
                          </td>
                          <td style={{ padding: '12px 18px' }}>
                            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                              {row.affectations.map(a => (
                                <span
                                  key={a.id}
                                  style={{
                                    display: 'inline-flex',
                                    alignItems: 'center',
                                    gap: 6,
                                    background: '#f0fdf4',
                                    color: '#15803d',
                                    border: '1px solid #bbf7d0',
                                    borderRadius: 20,
                                    padding: '3px 6px 3px 10px',
                                    fontSize: 11,
                                    fontWeight: 600
                                  }}
                                >
                                  {a.professeur_nom}
                                  <button
                                    type="button"
                                    title="Retirer ce formateur"
                                    onClick={() => setDeletingAffectation(a)}
                                    style={{
                                      border: 'none',
                                      background: '#dcfce7',
                                      color: '#166534',
                                      width: 16,
                                      height: 16,
                                      borderRadius: '50%',
                                      cursor: 'pointer',
                                      fontSize: 11,
                                      lineHeight: '14px',
                                      padding: 0
                                    }}
                                  >
                                    ×
                                  </button>
                                </span>
                              ))}

                              {row.besoinOuvert && (
                                <span
                                  title={row.besoinOuvert.notes || ''}
                                  style={{
                                    display: 'inline-flex',
                                    alignItems: 'center',
                                    gap: 6,
                                    background: row.besoinOuvert.statut === 'vacataire_a_recruter' ? '#fff7ed' : '#fffbeb',
                                    color: row.besoinOuvert.statut === 'vacataire_a_recruter' ? '#c2410c' : '#b45309',
                                    border: `1px solid ${row.besoinOuvert.statut === 'vacataire_a_recruter' ? '#fed7aa' : '#fde68a'}`,
                                    borderRadius: 20,
                                    padding: '3px 6px 3px 10px',
                                    fontSize: 11,
                                    fontWeight: 700
                                  }}
                                >
                                  {row.besoinOuvert.statut === 'vacataire_a_recruter'
                                    ? 'Vacataire à recruter'
                                    : 'Poste à pourvoir'}
                                  <button
                                    type="button"
                                    title="Supprimer ce besoin"
                                    onClick={() => setDeletingAffectation(row.besoinOuvert)}
                                    style={{
                                      border: 'none',
                                      background: 'transparent',
                                      color: 'inherit',
                                      width: 16,
                                      height: 16,
                                      borderRadius: '50%',
                                      cursor: 'pointer',
                                      fontSize: 11,
                                      lineHeight: '14px',
                                      padding: 0
                                    }}
                                  >
                                    ×
                                  </button>
                                </span>
                              )}

                              {row.affectations.length === 0 && !row.besoinOuvert && (
                                <span style={{
                                  background: '#f1f5f9',
                                  color: '#64748b',
                                  border: '1px solid #e2e8f0',
                                  borderRadius: 20,
                                  padding: '3px 10px',
                                  fontSize: 11,
                                  fontWeight: 700
                                }}>
                                  Non affecté
                                </span>
                              )}
                            </div>
                          </td>
                          <td style={{ padding: '12px 18px', textAlign: 'right' }}>
                            <button
                              type="button"
                              className="btn btn-ghost"
                              style={{ padding: '5px 10px', fontSize: 12 }}
                              onClick={() => setAffectationRow(row)}
                            >
                              {row.besoinOuvert ? 'Gérer le besoin' : (row.affectations.length ? '+ Affecter' : '+ Définir')}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* ── DEMANDES PROFIL VIEW ── */}
          {activeNav === 'demandes' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
              <div style={{
                background: '#fff',
                borderRadius: 12,
                padding: '20px 24px',
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)',
                border: '1px solid #e2e8f0',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                flexWrap: 'wrap',
                gap: 16
              }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <h2 style={{ margin: 0, fontSize: 20, color: '#0f2d5e', fontWeight: 700 }}>
                      Demandes de modification de profil
                    </h2>
                    <span style={{
                      background: '#fef3c7',
                      color: '#92400e',
                      fontSize: 12,
                      fontWeight: 700,
                      padding: '3px 10px',
                      borderRadius: 20,
                      border: '1px solid #fde68a'
                    }}>
                      {demandesProfilEnAttente.length} en attente
                    </span>
                  </div>
                  <p style={{ margin: '4px 0 0', fontSize: 13, color: '#64748b' }}>
                    Les formateurs envoient leurs demandes depuis « Mon Profil ». Validez ou refusez chaque changement.
                  </p>
                </div>
                <div style={{ fontSize: 12, color: '#64748b', textAlign: 'right', lineHeight: 1.6 }}>
                  <strong style={{ color: '#0f2d5e' }}>{demandesProfil.length}</strong> demande{demandesProfil.length > 1 ? 's' : ''} au total
                  <br />
                  <strong style={{ color: '#b45309' }}>{demandesProfilEnAttente.length}</strong> à traiter
                </div>
              </div>

              {demandesProfilEnAttente.length === 0 ? (
                <div style={{
                  background: '#f8fafc',
                  border: '1px dashed #cbd5e1',
                  borderRadius: 12,
                  padding: '40px 20px',
                  textAlign: 'center',
                  fontSize: 13.5,
                  color: '#64748b'
                }}>
                  <strong style={{ display: 'block', color: '#334155', fontSize: 15, marginBottom: 4 }}>
                    Aucune demande en attente
                  </strong>
                  Les nouvelles demandes des formateurs apparaîtront ici.
                </div>
              ) : (
                demandesProfilEnAttente.map(demande => {
                  const changements = changementsDemandeProfil(demande)
                  const enCours = traitementDemande === demande.id
                  return (
                    <div key={demande.id} style={{
                      background: '#fff',
                      borderRadius: 12,
                      border: '1px solid #fde68a',
                      padding: '18px 22px',
                      boxShadow: '0 1px 4px rgba(0,0,0,0.06)'
                    }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap', marginBottom: 12 }}>
                        <div>
                          <h3 style={{ margin: 0, fontSize: 15, color: '#0f2d5e' }}>
                            {demande.professeur_nom}
                          </h3>
                          <p style={{ margin: '3px 0 0', fontSize: 12, color: '#64748b' }}>
                            Matricule {demande.matricule || '—'} · demandé le{' '}
                            {demande.date_demande
                              ? new Date(demande.date_demande).toLocaleDateString('fr-MA')
                              : '—'}
                          </p>
                        </div>
                        <span style={{
                          alignSelf: 'flex-start',
                          background: '#fef3c7',
                          color: '#92400e',
                          fontSize: 11,
                          fontWeight: 700,
                          padding: '2px 10px',
                          borderRadius: 20,
                          border: '1px solid #fde68a',
                          whiteSpace: 'nowrap'
                        }}>
                          En attente
                        </span>
                      </div>

                      <ul style={{ listStyle: 'none', margin: '0 0 12px', padding: 0, display: 'flex', flexDirection: 'column', gap: 6 }}>
                        {changements.length === 0 ? (
                          <li style={{ fontSize: 12.5, color: '#64748b' }}>
                            Aucun changement détecté.
                          </li>
                        ) : (
                          changements.map(changement => (
                            <li key={changement.cle} style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', fontSize: 12.5 }}>
                              <span style={{ minWidth: 160, fontWeight: 700, color: '#334155' }}>
                                {changement.label}
                              </span>
                              <span style={{ color: '#b91c1c', textDecoration: 'line-through' }}>
                                {changement.avant}
                              </span>
                              <span style={{ color: '#94a3b8' }}>→</span>
                              <span style={{ fontWeight: 700, color: '#15803d' }}>
                                {changement.apres}
                              </span>
                            </li>
                          ))
                        )}
                      </ul>

                      {demande.commentaire_formateur && (
                        <p style={{ margin: '0 0 12px', fontSize: 12.5, color: '#475569' }}>
                          <strong>Motif :</strong> {demande.commentaire_formateur}
                        </p>
                      )}

                      <label style={{ display: 'flex', flexDirection: 'column', gap: 5, fontSize: 12.5, color: '#334155' }}>
                        <span style={{ fontWeight: 600 }}>Commentaire de l'administration (optionnel)</span>
                        <textarea
                          rows={2}
                          value={commentairesDemandes[demande.id] || ''}
                          onChange={e => setCommentairesDemandes(prev => ({ ...prev, [demande.id]: e.target.value }))}
                          placeholder="Motif de la décision…"
                          style={{
                            border: '1px solid #cbd5e1',
                            borderRadius: 8,
                            padding: '7px 10px',
                            fontFamily: 'inherit',
                            fontSize: 13,
                            resize: 'vertical'
                          }}
                        />
                      </label>

                      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10, marginTop: 12, flexWrap: 'wrap' }}>
                        <button
                          type="button"
                          className="btn btn-ghost"
                          disabled={enCours}
                          onClick={() => traiterDemandeProfil(demande, 'refusee')}
                        >
                          {enCours ? 'Traitement…' : 'Refuser'}
                        </button>
                        <button
                          type="button"
                          className="btn btn-primary"
                          disabled={enCours}
                          onClick={() => traiterDemandeProfil(demande, 'approuvee')}
                        >
                          {enCours ? 'Traitement…' : 'Approuver'}
                        </button>
                      </div>
                    </div>
                  )
                })
              )}

              <div style={{
                background: '#fff',
                borderRadius: 12,
                border: '1px solid #e2e8f0',
                padding: '18px 22px',
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)'
              }}>
                <h3 style={{ margin: '0 0 12px', fontSize: 14, color: '#0f2d5e' }}>Historique</h3>
                {demandesProfilTraitees.length === 0 ? (
                  <p style={{ margin: 0, fontSize: 12.5, color: '#64748b' }}>
                    Aucune demande traitée pour le moment.
                  </p>
                ) : (
                  <div style={{ overflowX: 'auto' }}>
                    <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                      <thead>
                        <tr>
                          {['Formateur', 'Date', 'Statut', 'Modifications', 'Commentaire'].map(label => (
                            <th key={label} style={{
                              textAlign: 'left',
                              padding: '10px 12px',
                              borderBottom: '1px solid #e2e8f0',
                              color: '#64748b',
                              fontSize: 11.5,
                              textTransform: 'uppercase',
                              letterSpacing: '0.03em'
                            }}>
                              {label}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {demandesProfilTraitees.map(demande => (
                          <tr key={demande.id}>
                            <td style={{ padding: '10px 12px', borderBottom: '1px solid #eef2f7', color: '#0f2d5e', fontWeight: 600 }}>
                              {demande.professeur_nom}
                            </td>
                            <td style={{ padding: '10px 12px', borderBottom: '1px solid #eef2f7', color: '#475569' }}>
                              {demande.date_traitement
                                ? new Date(demande.date_traitement).toLocaleDateString('fr-MA')
                                : '—'}
                            </td>
                            <td style={{ padding: '10px 12px', borderBottom: '1px solid #eef2f7' }}>
                              <span style={{
                                background: demande.statut === 'approuvee' ? '#dcfce7' : '#fee2e2',
                                color: demande.statut === 'approuvee' ? '#15803d' : '#b91c1c',
                                fontSize: 11,
                                fontWeight: 700,
                                padding: '2px 9px',
                                borderRadius: 20
                              }}>
                                {STATUTS_DEMANDE_PROFIL[demande.statut] || demande.statut}
                              </span>
                            </td>
                            <td style={{ padding: '10px 12px', borderBottom: '1px solid #eef2f7', color: '#475569', fontSize: 12.5 }}>
                              {changementsDemandeProfil(demande).map(c => `${c.label} : ${c.avant} → ${c.apres}`).join(' · ') || '—'}
                            </td>
                            <td style={{ padding: '10px 12px', borderBottom: '1px solid #eef2f7', color: '#475569', fontSize: 12.5 }}>
                              {demande.commentaire_admin || '—'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* ── SALLES VIEW ── */}
          {activeNav === 'salles' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
              {/* Header card */}
              <div style={{
                background: '#fff',
                borderRadius: 12,
                padding: '20px 24px',
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)',
                border: '1px solid #e2e8f0',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                flexWrap: 'wrap',
                gap: 16
              }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <h2 style={{ margin: 0, fontSize: 20, color: '#0f2d5e', fontWeight: 700 }}>
                      Gestion des Salles et Locaux
                    </h2>
                    <span style={{
                      background: '#fef3c7',
                      color: '#b45309',
                      fontSize: 12,
                      fontWeight: 700,
                      padding: '3px 10px',
                      borderRadius: 20,
                      border: '1px solid #fde68a'
                    }}>
                      {salles.length} salles
                    </span>
                  </div>
                  <p style={{ margin: '4px 0 0', fontSize: 13, color: '#64748b' }}>
                    Capacité d'accueil globale : <strong>{salles.reduce((a, s) => a + (s.capacite || 30), 0)}</strong> places • Salles de cours, spécialisées et laboratoires
                  </p>
                </div>

                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => {
                    setEditingSalle(null)
                    setSalleModalOpen(true)
                  }}
                  style={{ padding: '0 20px', height: 40, fontSize: 13, boxShadow: '0 2px 6px rgba(26,95,168,0.25)' }}
                >
                  + Ajouter une Salle
                </button>
              </div>

              {/* Filters toolbar */}
              <div style={{
                background: '#fff',
                borderRadius: 12,
                padding: '16px 20px',
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)',
                border: '1px solid #e2e8f0',
                display: 'flex',
                alignItems: 'center',
                gap: 14,
                flexWrap: 'wrap'
              }}>
                <div style={{ flex: '1 1 240px', minWidth: 200 }}>
                  <input
                    type="text"
                    placeholder="Rechercher une salle (ex: SC1, SP2, LABO...)"
                    value={salleSearch}
                    onChange={e => setSalleSearch(e.target.value)}
                    style={{
                      width: '100%',
                      height: 38,
                      padding: '0 12px',
                      border: '1.5px solid #e2e8f0',
                      borderRadius: 8,
                      fontSize: 13,
                      outline: 'none',
                      background: '#f8fafc'
                    }}
                  />
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <label style={{ fontSize: 12, fontWeight: 600, color: '#64748b' }}>Type de Salle :</label>
                  <select
                    value={salleTypeFilter}
                    onChange={e => setSalleTypeFilter(e.target.value)}
                    style={{
                      height: 38,
                      padding: '0 12px',
                      border: '1.5px solid #e2e8f0',
                      borderRadius: 8,
                      fontSize: 13,
                      background: '#fff',
                      outline: 'none',
                      cursor: 'pointer'
                    }}
                  >
                    <option value="all">Tous les types</option>
                    {typesSalles?.map(t => (
                      <option key={t.id} value={t.id}>{t.libelle} ({t.code})</option>
                    ))}
                  </select>
                </div>

                {(salleSearch || salleTypeFilter !== 'all') && (
                  <button
                    type="button"
                    className="btn btn-ghost"
                    onClick={() => {
                      setSalleSearch('')
                      setSalleTypeFilter('all')
                    }}
                    style={{ height: 38, padding: '0 12px', fontSize: 12 }}
                  >
                    Réinitialiser
                  </button>
                )}

                <div style={{ marginLeft: 'auto', fontSize: 12, color: '#64748b' }}>
                  Affichage de <strong>{filteredSallesList.length}</strong> sur {salles.length} salles
                </div>
              </div>

              {/* Salles Grid of Cards */}
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 16 }}>
                {filteredSallesList.length === 0 ? (
                  <div style={{ gridColumn: '1 / -1', background: '#fff', borderRadius: 12, padding: 48, textAlign: 'center', color: '#94a3b8', border: '1px solid #e2e8f0' }}>

                    <div style={{ fontWeight: 600, fontSize: 15, color: '#475569' }}>Aucune salle trouvée</div>
                    <div style={{ fontSize: 13, marginTop: 4 }}>Modifiez votre filtre ou terme de recherche</div>
                  </div>
                ) : (
                  filteredSallesList.map(s => {
                    const isLabo = s.type_code === 'LABO'
                    const isSP = s.type_code === 'SP'
                    const badgeBg = isLabo ? '#fdf4ff' : (isSP ? '#eff6ff' : '#f0fdf4')
                    const badgeColor = isLabo ? '#86198f' : (isSP ? '#1d4ed8' : '#15803d')

                    return (
                      <div
                        key={s.id}
                        style={{
                          background: '#fff',
                          borderRadius: 12,
                          border: '1px solid #e2e8f0',
                          padding: 18,
                          boxShadow: '0 1px 3px rgba(0,0,0,0.05)',
                          display: 'flex',
                          flexDirection: 'column',
                          justifyContent: 'space-between',
                          gap: 14,
                          transition: 'transform 0.15s, box-shadow 0.15s'
                        }}
                        onMouseEnter={e => {
                          e.currentTarget.style.transform = 'translateY(-2px)'
                          e.currentTarget.style.boxShadow = '0 6px 14px rgba(0,0,0,0.08)'
                        }}
                        onMouseLeave={e => {
                          e.currentTarget.style.transform = 'translateY(0)'
                          e.currentTarget.style.boxShadow = '0 1px 3px rgba(0,0,0,0.05)'
                        }}
                      >
                        <div>
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>

                              <div>
                                <h3 style={{ margin: 0, fontSize: 18, fontWeight: 700, color: '#0f2d5e' }}>{s.nom}</h3>
                                <span style={{ fontSize: 12, color: '#64748b' }}>Salle {s.nom}</span>
                              </div>
                            </div>
                            <span style={{
                              background: badgeBg,
                              color: badgeColor,
                              padding: '3px 8px',
                              borderRadius: 6,
                              fontSize: 11,
                              fontWeight: 700
                            }}>
                              {s.type_code}
                            </span>
                          </div>

                          <div style={{ marginTop: 14, background: '#f8fafc', padding: 10, borderRadius: 8, fontSize: 12, color: '#475569', display: 'flex', justifyContent: 'space-between' }}>
                            <span>Type : <strong>{s.type_libelle}</strong></span>
                            <span>Capacité : <strong>{s.capacite || 30} pl.</strong></span>
                          </div>
                        </div>

                        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 6, borderTop: '1px solid #f1f5f9', paddingTop: 12 }}>
                          <button
                            type="button"
                            onClick={() => {
                              setEditingSalle(s)
                              setSalleModalOpen(true)
                            }}
                            title="Modifier la salle"
                            style={{
                              padding: '6px 12px',
                              borderRadius: 6,
                              border: '1px solid #bfdbfe',
                              background: '#eff6ff',
                              color: '#1d4ed8',
                              fontSize: 12,
                              fontWeight: 600,
                              cursor: 'pointer',
                              display: 'inline-flex',
                              alignItems: 'center',
                              gap: 4
                            }}
                            onMouseEnter={e => e.currentTarget.style.background = '#dbeafe'}
                            onMouseLeave={e => e.currentTarget.style.background = '#eff6ff'}
                          >
                            Modifier
                          </button>
                          <button
                            type="button"
                            onClick={() => setDeletingSalle(s)}
                            title="Supprimer la salle"
                            style={{
                              padding: '6px 12px',
                              borderRadius: 6,
                              border: '1px solid #fecaca',
                              background: '#fef2f2',
                              color: '#b91c1c',
                              fontSize: 12,
                              fontWeight: 600,
                              cursor: 'pointer',
                              display: 'inline-flex',
                              alignItems: 'center',
                              gap: 4
                            }}
                            onMouseEnter={e => e.currentTarget.style.background = '#fee2e2'}
                            onMouseLeave={e => e.currentTarget.style.background = '#fef2f2'}
                          >
                            Supprimer
                          </button>
                        </div>
                      </div>
                    )
                  })
                )}
              </div>
            </div>
          )}
          {/* ── MODULES VIEW ── */}
          {activeNav === 'modules' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
              <div style={{
                background: '#fff', borderRadius: 12, padding: '20px 24px',
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)', border: '1px solid #e2e8f0',
                display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                flexWrap: 'wrap', gap: 16
              }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <h2 style={{ margin: 0, fontSize: 20, color: '#0f2d5e', fontWeight: 700 }}>
                      Gestion des Modules
                    </h2>
                    <span style={{
                      background: '#eef2ff', color: '#4338ca', fontSize: 12, fontWeight: 700,
                      padding: '3px 10px', borderRadius: 20, border: '1px solid #c7d2fe'
                    }}>
                      {modules.length} modules
                    </span>
                  </div>
                  <p style={{ margin: '4px 0 0', fontSize: 13, color: '#64748b' }}>
                    Référentiel des modules techniques et généraux • Types de salles compatibles
                  </p>
                </div>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => { setEditingModule(null); setModuleModalOpen(true) }}
                  style={{ padding: '0 20px', height: 40, fontSize: 13, boxShadow: '0 2px 6px rgba(26,95,168,0.25)' }}
                >
                  + Ajouter un Module
                </button>
              </div>

              <div style={{
                background: '#fff', borderRadius: 12, padding: '16px 20px',
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)', border: '1px solid #e2e8f0',
                display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap'
              }}>
                <div style={{ flex: '1 1 260px', minWidth: 200 }}>
                  <input
                    type="text"
                    placeholder="Rechercher un module (code, intitulé...)"
                    value={moduleSearch}
                    onChange={e => setModuleSearch(e.target.value)}
                    style={{
                      width: '100%', height: 38, padding: '0 12px', border: '1.5px solid #e2e8f0',
                      borderRadius: 8, fontSize: 13, outline: 'none', background: '#f8fafc'
                    }}
                  />
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <label style={{ fontSize: 12, fontWeight: 600, color: '#64748b' }}>Type :</label>
                  <select
                    value={moduleTypeFilter}
                    onChange={e => setModuleTypeFilter(e.target.value)}
                    style={{
                      height: 38, padding: '0 12px', border: '1.5px solid #e2e8f0', borderRadius: 8,
                      fontSize: 13, background: '#fff', outline: 'none', cursor: 'pointer'
                    }}
                  >
                    <option value="all">Tous les types</option>
                    <option value="technique">Technique (Métier)</option>
                    <option value="general">Général (Soft Skills)</option>
                  </select>
                </div>
                <div style={{ marginLeft: 'auto', fontSize: 12, color: '#64748b' }}>
                  Affichage de <strong>{filteredModulesList.length}</strong> sur {modules.length} modules
                </div>
              </div>

              <div style={{
                background: '#fff', borderRadius: 12, boxShadow: '0 1px 4px rgba(0,0,0,0.06)',
                border: '1px solid #e2e8f0', overflow: 'hidden'
              }}>
                <div style={{ overflowX: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', textAlign: 'left', fontSize: 13 }}>
                    <thead>
                      <tr style={{ background: '#f8fafc', borderBottom: '2px solid #e2e8f0', color: '#475569' }}>
                        <th style={{ padding: '14px 18px' }}>Code</th>
                        <th style={{ padding: '14px 18px' }}>Intitulé</th>
                        <th style={{ padding: '14px 18px', textAlign: 'center' }}>Type</th>
                        <th style={{ padding: '14px 18px', textAlign: 'center' }}>Régional</th>
                        <th style={{ padding: '14px 18px', textAlign: 'center' }}>EFM</th>
                        <th style={{ padding: '14px 18px', textAlign: 'center' }}>Séances</th>
                        <th style={{ padding: '14px 18px', textAlign: 'center' }}>Heures / sem.</th>
                        <th style={{ padding: '14px 18px' }}>Salles compatibles</th>
                        <th style={{ padding: '14px 18px', textAlign: 'right' }}>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredModulesList.length === 0 ? (
                        <tr>
                          <td colSpan={9} style={{ padding: 48, textAlign: 'center', color: '#94a3b8' }}>
                            <div style={{ fontWeight: 600, fontSize: 15, color: '#475569' }}>Aucun module trouvé</div>
                            <div style={{ fontSize: 13, marginTop: 4 }}>Modifiez votre filtre ou terme de recherche</div>
                          </td>
                        </tr>
                      ) : filteredModulesList.map(m => (
                        <tr
                          key={m.id}
                          style={{ borderBottom: '1px solid #f1f5f9' }}
                          onMouseEnter={e => e.currentTarget.style.background = '#f8fafc'}
                          onMouseLeave={e => e.currentTarget.style.background = 'transparent'}
                        >
                          <td style={{ padding: '14px 18px' }}>
                            <span style={{
                              background: '#eef2ff', color: '#4338ca', padding: '4px 10px',
                              borderRadius: 6, border: '1px solid #c7d2fe', fontWeight: 700
                            }}>
                              {m.code}
                            </span>
                          </td>
                          <td style={{ padding: '14px 18px', fontWeight: 600, color: '#0f172a' }}>{m.intitule}</td>
                          <td style={{ padding: '14px 18px', textAlign: 'center' }}>
                            <span style={{
                              background: m.type_module === 'general' ? '#fef3c7' : '#f0fdf4',
                              color: m.type_module === 'general' ? '#b45309' : '#15803d',
                              padding: '3px 8px', borderRadius: 4, fontSize: 11, fontWeight: 700
                            }}>
                              {m.type_module_libelle || m.type_module}
                            </span>
                          </td>
                          <td style={{ padding: '14px 18px', textAlign: 'center', color: '#475569' }}>
                            {m.regional ? 'Oui' : '—'}
                          </td>
                          <td style={{ padding: '14px 18px', textAlign: 'center' }}>
                            {m.efm_fin_module ? (
                              <span style={{
                                display: 'inline-flex', flexDirection: 'column',
                                alignItems: 'center', gap: 3
                              }}>
                                <span style={{
                                  background: '#fee2e2', color: '#b91c1c',
                                  padding: '3px 8px', borderRadius: 4, fontSize: 11, fontWeight: 700
                                }}>
                                  EFM
                                </span>
                                {m.date_efm && (
                                  <span style={{ fontSize: 11, color: '#475569' }}>
                                    {formatDate(m.date_efm)}
                                  </span>
                                )}
                              </span>
                            ) : '—'}
                          </td>
                          <td style={{ padding: '14px 18px', textAlign: 'center' }}>
                            <span style={{
                              background: m.peut_avoir_seance_2_5 ? '#fef3c7' : '#f1f5f9',
                              color: m.peut_avoir_seance_2_5 ? '#b45309' : '#475569',
                              padding: '3px 8px', borderRadius: 4, fontSize: 11, fontWeight: 700
                            }}>
                              {m.peut_avoir_seance_2_5 ? '5 h / 2,5 h' : '5 h'}
                            </span>
                          </td>
                          <td style={{ padding: '14px 18px', textAlign: 'center', fontWeight: 700, color: '#1d4ed8' }}>
                            {m.heures_hebdomadaires != null ? `${m.heures_hebdomadaires} h` : '—'}
                          </td>
                          <td style={{ padding: '14px 18px', color: '#475569', fontSize: 12 }}>
                            {m.types_salles_libelles?.length ? m.types_salles_libelles.join(', ') : 'Toutes'}
                          </td>
                          <td style={{ padding: '14px 18px', textAlign: 'right' }}>
                            <div style={{ display: 'inline-flex', gap: 6 }}>
                              <button
                                type="button"
                                onClick={() => { setEditingModule(m); setModuleModalOpen(true) }}
                                style={{
                                  padding: '6px 12px', borderRadius: 6, border: '1px solid #bfdbfe',
                                  background: '#eff6ff', color: '#1d4ed8', fontSize: 12, fontWeight: 600, cursor: 'pointer'
                                }}
                              >
                                Modifier
                              </button>
                              <button
                                type="button"
                                onClick={() => setDeletingModule(m)}
                                style={{
                                  padding: '6px 12px', borderRadius: 6, border: '1px solid #fecaca',
                                  background: '#fef2f2', color: '#b91c1c', fontSize: 12, fontWeight: 600, cursor: 'pointer'
                                }}
                              >
                                Supprimer
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* ── FILIÈRES VIEW ── */}
          {activeNav === 'filieres' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
              <div style={{
                background: '#fff', borderRadius: 12, padding: '20px 24px',
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)', border: '1px solid #e2e8f0',
                display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                flexWrap: 'wrap', gap: 16
              }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <h2 style={{ margin: 0, fontSize: 20, color: '#0f2d5e', fontWeight: 700 }}>
                      Gestion des Filières
                    </h2>
                    <span style={{
                      background: '#fdf4ff', color: '#86198f', fontSize: 12, fontWeight: 700,
                      padding: '3px 10px', borderRadius: 20, border: '1px solid #f5d0fe'
                    }}>
                      {filieres.length} filières
                    </span>
                  </div>
                  <p style={{ margin: '4px 0 0', fontSize: 13, color: '#64748b' }}>
                    Filières de formation rattachées aux secteurs • {groupes.length} groupes répartis
                  </p>
                </div>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => { setEditingFiliere(null); setFiliereModalOpen(true) }}
                  style={{ padding: '0 20px', height: 40, fontSize: 13, boxShadow: '0 2px 6px rgba(26,95,168,0.25)' }}
                >
                  + Ajouter une Filière
                </button>
              </div>

              <div style={{
                background: '#fff', borderRadius: 12, padding: '16px 20px',
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)', border: '1px solid #e2e8f0',
                display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap'
              }}>
                <div style={{ flex: '1 1 260px', minWidth: 200 }}>
                  <input
                    type="text"
                    placeholder="Rechercher une filière (code, intitulé, secteur...)"
                    value={filiereSearch}
                    onChange={e => setFiliereSearch(e.target.value)}
                    style={{
                      width: '100%', height: 38, padding: '0 12px', border: '1.5px solid #e2e8f0',
                      borderRadius: 8, fontSize: 13, outline: 'none', background: '#f8fafc'
                    }}
                  />
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <label style={{ fontSize: 12, fontWeight: 600, color: '#64748b' }}>Secteur :</label>
                  <select
                    value={filiereSecteurFilter}
                    onChange={e => setFiliereSecteurFilter(e.target.value)}
                    style={{
                      height: 38, padding: '0 12px', border: '1.5px solid #e2e8f0', borderRadius: 8,
                      fontSize: 13, background: '#fff', outline: 'none', cursor: 'pointer'
                    }}
                  >
                    <option value="all">Tous les secteurs</option>
                    {secteurs.map(s => (
                      <option key={s.id} value={s.id}>{s.intitule} ({s.code})</option>
                    ))}
                  </select>
                </div>
                <div style={{ marginLeft: 'auto', fontSize: 12, color: '#64748b' }}>
                  Affichage de <strong>{filteredFilieresList.length}</strong> sur {filieres.length} filières
                </div>
              </div>

              <div style={{
                background: '#fff', borderRadius: 12, boxShadow: '0 1px 4px rgba(0,0,0,0.06)',
                border: '1px solid #e2e8f0', overflow: 'hidden'
              }}>
                <div style={{ overflowX: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', textAlign: 'left', fontSize: 13 }}>
                    <thead>
                      <tr style={{ background: '#f8fafc', borderBottom: '2px solid #e2e8f0', color: '#475569' }}>
                        <th style={{ padding: '14px 18px' }}>Code</th>
                        <th style={{ padding: '14px 18px' }}>Intitulé</th>
                        <th style={{ padding: '14px 18px' }}>Secteur</th>
                        <th style={{ padding: '14px 18px' }}>Modules</th>
                        <th style={{ padding: '14px 18px', textAlign: 'center' }}>Niveau</th>
                        <th style={{ padding: '14px 18px', textAlign: 'center' }}>Groupes</th>
                        <th style={{ padding: '14px 18px', textAlign: 'right' }}>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredFilieresList.length === 0 ? (
                        <tr>
                          <td colSpan={7} style={{ padding: 48, textAlign: 'center', color: '#94a3b8' }}>
                            <div style={{ fontWeight: 600, fontSize: 15, color: '#475569' }}>Aucune filière trouvée</div>
                            <div style={{ fontSize: 13, marginTop: 4 }}>Modifiez votre filtre ou terme de recherche</div>
                          </td>
                        </tr>
                      ) : filteredFilieresList.map(f => (
                        <tr
                          key={f.id}
                          style={{ borderBottom: '1px solid #f1f5f9' }}
                          onMouseEnter={e => e.currentTarget.style.background = '#f8fafc'}
                          onMouseLeave={e => e.currentTarget.style.background = 'transparent'}
                        >
                          <td style={{ padding: '14px 18px' }}>
                            <span style={{
                              background: '#fdf4ff', color: '#86198f', padding: '4px 10px',
                              borderRadius: 6, border: '1px solid #f5d0fe', fontWeight: 700
                            }}>
                              {f.code}
                            </span>
                          </td>
                          <td style={{ padding: '14px 18px', fontWeight: 600, color: '#0f172a' }}>{f.intitule}</td>
                          <td style={{ padding: '14px 18px', color: '#475569' }}>
                            <div style={{ fontWeight: 600 }}>{f.secteur_nom}</div>
                            <div style={{ fontSize: 11, color: '#64748b' }}>{f.secteur_code}</div>
                          </td>
                          <td style={{ padding: '14px 18px' }}>
                            {(f.modules || []).length === 0 ? (
                              <span style={{ color: '#94a3b8', fontSize: 12 }}>—</span>
                            ) : (
                              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                                {(f.modules || []).slice(0, 3).map(m => (
                                  <span
                                    key={m.id}
                                    title={m.intitule}
                                    style={{
                                      background: '#eff6ff', color: '#1d4ed8', padding: '2px 7px',
                                      borderRadius: 4, border: '1px solid #bfdbfe', fontSize: 11, fontWeight: 600
                                    }}
                                  >
                                    {m.code}
                                  </span>
                                ))}
                                {(f.modules || []).length > 3 && (
                                  <span style={{
                                    background: '#f1f5f9', color: '#475569', padding: '2px 7px',
                                    borderRadius: 4, border: '1px solid #e2e8f0', fontSize: 11, fontWeight: 600
                                  }}>
                                    +{(f.modules || []).length - 3}
                                  </span>
                                )}
                              </div>
                            )}
                          </td>
                          <td style={{ padding: '14px 18px', textAlign: 'center', color: '#475569' }}>{f.niveau || '—'}</td>
                          <td style={{ padding: '14px 18px', textAlign: 'center', fontWeight: 700, color: '#0f172a' }}>
                            {groupes.filter(g => g.filiere_id === f.id).length}
                          </td>
                          <td style={{ padding: '14px 18px', textAlign: 'right' }}>
                            <div style={{ display: 'inline-flex', gap: 6 }}>
                              <button
                                type="button"
                                onClick={() => { setEditingFiliere(f); setFiliereModalOpen(true) }}
                                style={{
                                  padding: '6px 12px', borderRadius: 6, border: '1px solid #bfdbfe',
                                  background: '#eff6ff', color: '#1d4ed8', fontSize: 12, fontWeight: 600, cursor: 'pointer'
                                }}
                              >
                                Modifier
                              </button>
                              <button
                                type="button"
                                onClick={() => setDeletingFiliere(f)}
                                style={{
                                  padding: '6px 12px', borderRadius: 6, border: '1px solid #fecaca',
                                  background: '#fef2f2', color: '#b91c1c', fontSize: 12, fontWeight: 600, cursor: 'pointer'
                                }}
                              >
                                Supprimer
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* ── EMPLOIS FIXES & CONTRATS FORMATEURS VIEW ── */}
          {activeNav === 'emplois-formateurs' && (
            <EmploisFormateursAdmin
              professeurs={professeurs}
              creneaux={creneaux}
              semaines={semaines}
              selectedSemaine={selectedSemaine}
              apiFetch={apiFetch}
              addToast={addToast}
            />
          )}
          {/* ── INDISPONIBILITÉS VIEW ── */}
          {activeNav === 'indispos' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
              <div style={{
                background: '#fff', borderRadius: 12, padding: '20px 24px',
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)', border: '1px solid #e2e8f0',
                display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                flexWrap: 'wrap', gap: 16
              }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <h2 style={{ margin: 0, fontSize: 20, color: '#0f2d5e', fontWeight: 700 }}>
                      Congés & Jours libres
                    </h2>
                    <span style={{
                      background: '#fef3c7', color: '#92400e', fontSize: 12, fontWeight: 700,
                      padding: '3px 10px', borderRadius: 20, border: '1px solid #fde68a'
                    }}>
                      {indisponibilites.length} entrées
                    </span>
                  </div>
                  <p style={{ margin: '4px 0 0', fontSize: 13, color: '#64748b' }}>
                    Jours / semaines / périodes libres pour un groupe, un formateur ou tous les groupes — pris en compte par le planificateur
                  </p>
                </div>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => { setEditingIndispo(null); setIndispoModalOpen(true) }}
                  style={{ padding: '0 20px', height: 40, fontSize: 13, boxShadow: '0 2px 6px rgba(26,95,168,0.25)' }}
                >
                  + Ajouter
                </button>
              </div>

              <div style={{
                background: '#fff', borderRadius: 12, padding: '16px 20px',
                boxShadow: '0 1px 4px rgba(0,0,0,0.06)', border: '1px solid #e2e8f0',
                display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap'
              }}>
                <div style={{ flex: '1 1 260px', minWidth: 200 }}>
                  <input
                    type="text"
                    placeholder="Rechercher (motif, groupe, formateur...)"
                    value={indispoSearch}
                    onChange={e => setIndispoSearch(e.target.value)}
                    style={{
                      width: '100%', height: 38, padding: '0 12px', border: '1.5px solid #e2e8f0',
                      borderRadius: 8, fontSize: 13, outline: 'none', background: '#f8fafc'
                    }}
                  />
                </div>
                <div style={{ marginLeft: 'auto', fontSize: 12, color: '#64748b' }}>
                  Affichage de <strong>{filteredIndisposList.length}</strong> sur {indisponibilites.length}
                </div>
              </div>

              <div style={{
                background: '#fff', borderRadius: 12, boxShadow: '0 1px 4px rgba(0,0,0,0.06)',
                border: '1px solid #e2e8f0', overflow: 'hidden'
              }}>
                <div style={{ overflowX: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', textAlign: 'left', fontSize: 13 }}>
                    <thead>
                      <tr style={{ background: '#f8fafc', borderBottom: '2px solid #e2e8f0', color: '#475569' }}>
                        <th style={{ padding: '14px 18px' }}>Cible</th>
                        <th style={{ padding: '14px 18px' }}>Période</th>
                        <th style={{ padding: '14px 18px' }}>Détail</th>
                        <th style={{ padding: '14px 18px' }}>Motif</th>
                        <th style={{ padding: '14px 18px', textAlign: 'center' }}>Actif</th>
                        <th style={{ padding: '14px 18px', textAlign: 'right' }}>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredIndisposList.length === 0 ? (
                        <tr>
                          <td colSpan={6} style={{ padding: 48, textAlign: 'center', color: '#94a3b8' }}>
                            <div style={{ fontWeight: 600, fontSize: 15, color: '#475569' }}>Aucune indisponibilité</div>
                            <div style={{ fontSize: 13, marginTop: 4 }}>Cliquez sur « + Ajouter » pour en créer une</div>
                          </td>
                        </tr>
                      ) : filteredIndisposList.map(i => (
                        <tr
                          key={i.id}
                          style={{ borderBottom: '1px solid #f1f5f9' }}
                          onMouseEnter={e => e.currentTarget.style.background = '#f8fafc'}
                          onMouseLeave={e => e.currentTarget.style.background = 'transparent'}
                        >
                          <td style={{ padding: '14px 18px', fontWeight: 600, color: '#0f172a' }}>
                            {i.type_cible === 'tous' ? 'Tous les groupes' :
                              i.type_cible === 'groupe' ? (i.groupe_code || '—') :
                                (i.professeur_nom || '—')}
                          </td>
                          <td style={{ padding: '14px 18px', color: '#475569' }}>
                            {i.type_periode_libelle || i.type_periode}
                          </td>
                          <td style={{ padding: '14px 18px', color: '#64748b', fontSize: 12 }}>
                            {i.type_periode === 'jour' && `Sem. ${i.semaine_numero} — Jour ${i.jour}`}
                            {i.type_periode === 'semaine' && `Semaine ${i.semaine_numero}`}
                            {i.type_periode === 'periode' && `${i.date_debut} → ${i.date_fin}`}
                          </td>
                          <td style={{ padding: '14px 18px', color: '#475569' }}>{i.motif || '—'}</td>
                          <td style={{ padding: '14px 18px', textAlign: 'center' }}>
                            {i.actif ? '✓' : '—'}
                          </td>
                          <td style={{ padding: '14px 18px', textAlign: 'right' }}>
                            <div style={{ display: 'inline-flex', gap: 6 }}>
                              <button
                                type="button"
                                onClick={() => { setEditingIndispo(i); setIndispoModalOpen(true) }}
                                style={{
                                  padding: '6px 12px', borderRadius: 6, border: '1px solid #bfdbfe',
                                  background: '#eff6ff', color: '#1d4ed8', fontSize: 12, fontWeight: 600, cursor: 'pointer'
                                }}
                              >
                                Modifier
                              </button>
                              <button
                                type="button"
                                onClick={() => setDeletingIndispo(i)}
                                style={{
                                  padding: '6px 12px', borderRadius: 6, border: '1px solid #fecaca',
                                  background: '#fef2f2', color: '#b91c1c', fontSize: 12, fontWeight: 600, cursor: 'pointer'
                                }}
                              >
                                Supprimer
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

        </div>
      </main>

      {/* ── Modals ── */}
      {editSeance && (
        <EditModal
          seance={editSeance}
          role={role}
          unites={unites}
          salles={salles}
          creneaux={creneaux}
          professeurs={professeurs}
          onClose={() => setEditSeance(null)}
          onSave={(msg) => {
            setEditSeance(null)
            addToast(msg || 'Séance mise à jour avec succès', 'success')
            refreshSeances()
          }}
          onDelete={handleDelete}
        />
      )}

      {addPrefill && (
        <AddModal
          prefill={addPrefill}
          semaine={selectedSemaine}
          unites={unites}
          salles={salles}
          creneaux={creneaux}
          professeurs={professeurs}
          groupes={groupes}
          onClose={() => setAddPrefill(null)}
          onSave={() => {
            setAddPrefill(null)
            addToast('Nouvelle séance créée avec succès', 'success')
            refreshSeances()
          }}
        />
      )}

      {openSelectModify && (
        <SelectModifyModal
          seances={seances}
          groupes={groupes}
          onClose={() => setOpenSelectModify(false)}
          onSelectSeance={s => setEditSeance(s)}
        />
      )}

      {groupeModalOpen && (
        <GroupeModal
          groupe={editingGroupe}
          filieres={filieres}
          onClose={() => {
            setGroupeModalOpen(false)
            setEditingGroupe(null)
          }}
          onSave={handleSaveGroupe}
        />
      )}

      {deletingGroupe && (
        <DeleteGroupeModal
          groupe={deletingGroupe}
          loading={deletingLoading}
          onClose={() => setDeletingGroupe(null)}
          onConfirm={handleDeleteGroupeConfirm}
        />
      )}

      {profModalOpen && (
        <ProfesseurModal
          prof={editingProf}
          salles={salles}
          onClose={() => {
            setProfModalOpen(false)
            setEditingProf(null)
          }}
          onSave={handleSaveProf}
        />
      )}

      {deletingProf && (
        <DeleteProfesseurModal
          prof={deletingProf}
          loading={deletingProfLoading}
          onClose={() => setDeletingProf(null)}
          onConfirm={handleDeleteProfConfirm}
        />
      )}

      {affectationRow && (
        <AffectationModal
          row={affectationRow}
          professeurs={professeurs}
          onClose={() => setAffectationRow(null)}
          onSave={handleSaveAffectation}
        />
      )}

      {nouvelleAffectation && (
        <NouvelleAffectationModal
          groupes={groupes}
          modules={modules}
          professeurs={professeurs}
          onClose={() => setNouvelleAffectation(false)}
          onSave={saved => {
            handleSaveAffectation(saved)
            setNouvelleAffectation(false)
          }}
        />
      )}

      {deletingAffectation && (
        <DeleteAffectationModal
          affectation={deletingAffectation}
          loading={deletingAffectationLoading}
          onClose={() => setDeletingAffectation(null)}
          onConfirm={handleDeleteAffectationConfirm}
        />
      )}

      {salleModalOpen && (
        <SalleModal
          salle={editingSalle}
          typesSalles={typesSalles}
          onClose={() => {
            setSalleModalOpen(false)
            setEditingSalle(null)
          }}
          onSave={handleSaveSalle}
        />
      )}

      {deletingSalle && (
        <DeleteSalleModal
          salle={deletingSalle}
          loading={deletingSalleLoading}
          onClose={() => setDeletingSalle(null)}
          onConfirm={handleDeleteSalleConfirm}
        />
      )}

      {moduleModalOpen && (
        <ModuleModal
          module={editingModule}
          modules={modules}
          typesSalles={typesSalles}
          onClose={() => {
            setModuleModalOpen(false)
            setEditingModule(null)
          }}
          onSave={handleSaveModule}
        />
      )}

      {deletingModule && (
        <DeleteModuleModal
          module={deletingModule}
          loading={deletingModuleLoading}
          onClose={() => setDeletingModule(null)}
          onConfirm={handleDeleteModuleConfirm}
        />
      )}

      {filiereModalOpen && (
        <FiliereModal
          filiere={editingFiliere}
          secteurs={secteurs}
          modules={modules}
          onClose={() => {
            setFiliereModalOpen(false)
            setEditingFiliere(null)
          }}
          onSave={handleSaveFiliere}
        />
      )}

      {deletingFiliere && (
        <DeleteFiliereModal
          filiere={deletingFiliere}
          loading={deletingFiliereLoading}
          onClose={() => setDeletingFiliere(null)}
          onConfirm={handleDeleteFiliereConfirm}
        />
      )}

      {indispoModalOpen && (
        <IndisponibiliteModal
          indispo={editingIndispo}
          groupes={groupes}
          professeurs={professeurs}
          semaines={semaines}
          onClose={() => {
            setIndispoModalOpen(false)
            setEditingIndispo(null)
          }}
          onSave={handleSaveIndispo}
        />
      )}

      {deletingIndispo && (
        <DeleteIndispoModal
          indispo={deletingIndispo}
          loading={deletingIndispoLoading}
          onClose={() => setDeletingIndispo(null)}
          onConfirm={handleDeleteIndispoConfirm}
        />
      )}
    </div>
  )
}
