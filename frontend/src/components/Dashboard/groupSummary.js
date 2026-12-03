/**
 * Calcul de la synthèse hebdomadaire compacte par groupe.
 * Agrège en temps réel depuis les séances de la semaine et les prévisions /api/stats :
 *   1. heures placées dans la semaine
 *   2. nombre de séances
 *   3. nombre de jours de présence
 *   4. créneaux vides (trous) entre séances sur un même jour
 *   5. répartition matin / après-midi
 *   6. alerte visuelle (sous-charge, surcharge, conflit, indisponible, conforme)
 *   7. comparaison réalisé / prévu par rapport aux prévisions horaires
 */

export function formatHeures(val) {
  if (val === null || val === undefined || Number.isNaN(val)) return '—'
  const rounded = Math.round(val * 10) / 10
  return String(rounded).replace('.', ',')
}

const JOURS_COURTS = { 1: 'Lun', 2: 'Mar', 3: 'Mer', 4: 'Jeu', 5: 'Ven', 6: 'Sam' }

function compterTrousJour(numeros) {
  const uniques = Array.from(new Set(numeros)).sort((a, b) => a - b)
  if (uniques.length < 2) return 0
  return (uniques[uniques.length - 1] - uniques[0] + 1) - uniques.length
}

export function computeGroupSummaries(groupes, seances, stats) {
  const prevuesMap = stats?.heures_prevues_par_groupe || {}
  const indispoSet = new Set(stats?.groupes_indisponibles || [])
  const minObj = typeof stats?.objectif_min_h === 'number' ? stats.objectif_min_h : 15
  const maxObj = typeof stats?.objectif_max_h === 'number' ? stats.objectif_max_h : 25

  // Index global des collisions inter-séances (salle physique & formateur) sur chaque créneau
  const salleOcc = {}
  const profOcc = {}
  for (const s of seances || []) {
    const slotKey = `${s.jour}_${s.numero_seance}`
    if (s.salle_id && s.mode !== 'distance' && s.type_salle_code !== 'TEAM') {
      const k = `${slotKey}_${s.salle_id}`
      if (!salleOcc[k]) salleOcc[k] = []
      salleOcc[k].push(s.id)
    }
    for (const p of s.professeurs || []) {
      const k = `${slotKey}_${p.prof_id}`
      if (!profOcc[k]) profOcc[k] = []
      profOcc[k].push(s.id)
    }
  }

  // Index des séances par groupe
  const parGroupe = {}
  for (const s of seances || []) {
    for (const g of s.groupes || []) {
      if (!parGroupe[g.groupe_id]) parGroupe[g.groupe_id] = []
      parGroupe[g.groupe_id].push(s)
    }
  }

  const summaries = {}
  for (const g of groupes || []) {
    const liste = parGroupe[g.id] || []
    let heures = 0
    let nbMatin = 0
    let nbApm = 0
    let heuresMatin = 0
    let heuresApm = 0
    const joursSet = new Set()
    const numerosParJour = {}
    const slotsGroupe = {}
    const conflitDetailsSet = new Set()

    for (const s of liste) {
      const duree = Number(s.duree_h) || 2.5
      heures += duree
      joursSet.add(s.jour)

      if (!numerosParJour[s.jour]) numerosParJour[s.jour] = []
      numerosParJour[s.jour].push(s.numero_seance)

      const estMatin = s.periode === 'matin' || (!s.periode && s.numero_seance <= 2)
      if (estMatin) {
        nbMatin += 1
        heuresMatin += duree
      } else {
        nbApm += 1
        heuresApm += duree
      }

      const slotKey = `${s.jour}_${s.numero_seance}`
      if (!slotsGroupe[slotKey]) slotsGroupe[slotKey] = []
      slotsGroupe[slotKey].push(s)

      // Collision salle physique / formateur sur une des séances du groupe
      if (s.salle_id && s.mode !== 'distance' && s.type_salle_code !== 'TEAM') {
        const occ = salleOcc[`${slotKey}_${s.salle_id}`] || []
        if (occ.length > 1) {
          conflitDetailsSet.add(
            `Conflit salle (${s.salle_nom || '#' + s.salle_id}) le ${JOURS_COURTS[s.jour] || 'J' + s.jour} S${s.numero_seance}`
          )
        }
      }
      for (const p of s.professeurs || []) {
        const occ = profOcc[`${slotKey}_${p.prof_id}`] || []
        if (occ.length > 1) {
          conflitDetailsSet.add(
            `Conflit formateur (${p.prof_nom}) le ${JOURS_COURTS[s.jour] || 'J' + s.jour} S${s.numero_seance}`
          )
        }
      }
    }

    for (const [slotKey, items] of Object.entries(slotsGroupe)) {
      if (items.length > 1) {
        const [j, num] = slotKey.split('_')
        conflitDetailsSet.add(
          `Double séance groupe (${items.length}) le ${JOURS_COURTS[j] || 'J' + j} S${num}`
        )
      }
    }

    let trous = 0
    for (const nums of Object.values(numerosParJour)) {
      trous += compterTrousJour(nums)
    }

    const nbSeances = liste.length
    const joursPresence = joursSet.size
    const conflits = conflitDetailsSet.size
    const conflitDetails = Array.from(conflitDetailsSet)

    const hasPrevu = Object.prototype.hasOwnProperty.call(prevuesMap, String(g.id))
    const heuresPrevues = hasPrevu ? Number(prevuesMap[String(g.id)]) : null
    const ecartPrevu = heuresPrevues !== null ? Math.round((heures - heuresPrevues) * 10) / 10 : null

    const estIndispo = indispoSet.has(g.id)
    let statut = 'ok'
    let label = 'Conforme'
    let alerteMotif = ''

    if (conflits > 0) {
      statut = 'conflit'
      label = 'Conflit'
      alerteMotif = conflitDetails.join(' ; ')
    } else if (estIndispo && nbSeances === 0) {
      statut = 'indisponible'
      label = 'Indisp.'
      alerteMotif = 'Groupe indisponible toute la semaine'
    } else if (
      heures > maxObj + 0.01 ||
      (heuresPrevues !== null && heuresPrevues > 0 && heures > heuresPrevues + 0.01)
    ) {
      statut = 'surcharge'
      label = 'Surcharge'
      alerteMotif = heuresPrevues !== null && heures > heuresPrevues + 0.01
        ? `${formatHeures(heures)} h placées > ${formatHeures(heuresPrevues)} h prévues`
        : `${formatHeures(heures)} h placées > plafond ${formatHeures(maxObj)} h`
    } else if (
      (heuresPrevues !== null && heuresPrevues > 0 && heures < heuresPrevues - 0.01) ||
      (heuresPrevues === null && heures < minObj - 0.01)
    ) {
      statut = 'sous_charge'
      label = 'Sous-charge'
      alerteMotif = heuresPrevues !== null
        ? `${formatHeures(heures)} h placées < ${formatHeures(heuresPrevues)} h prévues`
        : `${formatHeures(heures)} h placées < minimum ${formatHeures(minObj)} h`
    }

    summaries[g.id] = {
      groupeId: g.id,
      heures: Math.round(heures * 10) / 10,
      heuresPrevues,
      ecartPrevu,
      nbSeances,
      joursPresence,
      trous,
      nbMatin,
      nbApm,
      heuresMatin: Math.round(heuresMatin * 10) / 10,
      heuresApm: Math.round(heuresApm * 10) / 10,
      conflits,
      conflitDetails,
      statut,
      label,
      alerteMotif,
    }
  }
  return summaries
}
