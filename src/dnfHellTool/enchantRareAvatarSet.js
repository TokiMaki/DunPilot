export function buildRareAvatarSetTarget(avatar = {}, row = {}) {
  const targets = new Map((row.targetAvatarSlots || []).map((slot) => [slot.slotId, slot]));
  const slots = (avatar.slots || []).map((slot) => (
    targets.has(slot.slotId)
      ? {
        ...structuredClone(targets.get(slot.slotId)),
        ...(slot.simulatedEmblems ? {
          emblems: [0, 1].map((index) => slot.simulatedEmblemSocketIndexes?.includes(index) ? structuredClone(slot.emblems[index]) : null),
          simulatedEmblems: true,
          simulatedEmblemSocketIndexes: [...(slot.simulatedEmblemSocketIndexes || [])],
        } : {}),
      }
      : structuredClone(slot)
  ));
  const present = new Set(slots.map((slot) => slot.slotId));
  for (const [slotId, slot] of targets) {
    if (!present.has(slotId)) slots.push(structuredClone(slot));
  }
  return {
    ...structuredClone(avatar),
    slots,
    bodyEffects: structuredClone(row.targetAvatarBodyEffects || {}),
    // Rare top/bottom recognition contributes to equipment score, not actual option stats.
    equipmentScoreBodyStatBonus: Number(row.addedRareTopBottomCount || 0) * 30,
    recognizedTopOptionLevelContribution: Number(row.targetTopOptionLevel || 0),
    bodySkillDamageMultiplier: Number(row.skillDamageMultiplier || 1),
    rareAvatarSetSlotIds: [...targets.keys()],
    needsRareAvatarSet: false,
    missingBaseRareAvatarSlots: [],
    rareAvatarSlots: slots.filter((slot) => slot.itemRarity === '레어').map((slot) => slot.slotName),
    rareAvatarCount: slots.filter((slot) => slot.itemRarity === '레어').length,
  };
}

export function getAvatarBodyEffectsTotal(avatar = {}, mode = 'actual', statKey = 'str') {
  const effects = { ...(avatar.bodyEffects || {}) };
  if (mode === 'equipmentScore') {
    effects[statKey] = Number(effects[statKey] || 0) + Number(avatar.equipmentScoreBodyStatBonus || 0);
  }
  return effects;
}

export function restoreRareAvatarSetTarget(base = {}, current = {}, row = {}) {
  const replaced = new Set((row.targetAvatarSlots || []).map((slot) => slot.slotId));
  const baseById = new Map((base.slots || []).map((slot) => [slot.slotId, slot]));
  const slots = (current.slots || []).flatMap((slot) => {
    if (!replaced.has(slot.slotId)) return [structuredClone(slot)];
    const original = baseById.get(slot.slotId);
    const emblems = structuredClone(original?.emblems || [null, null]);
    for (const index of slot.simulatedEmblemSocketIndexes || []) emblems[index] = structuredClone(slot.emblems[index]);
    return original ? [{
      ...structuredClone(original),
      ...(slot.simulatedEmblems ? { emblems, simulatedEmblems: true, simulatedEmblemSocketIndexes: [...(slot.simulatedEmblemSocketIndexes || [])] } : {}),
    }] : [];
  });
  return { ...structuredClone(base), slots };
}

export function getRareAvatarSetInitialBufferChanges(row = {}) {
  if (row.kind !== 'rareAvatarSet') return {};
  const changes = { ...(row.bufferSimulatorChanges || {}) };
  const independent = new Set(row.bufferIndependentAvatarSlots || []);
  for (const [key, value] of Object.entries(row.removedEmblemStatsBySocket || {})) {
    changes.currentStatDelta = Number(changes.currentStatDelta || 0) - Number(value || 0);
    if (!independent.has(key.split(':')[0])) changes.switchingStatDelta = Number(changes.switchingStatDelta || 0) - Number(value || 0);
  }
  return changes;
}
