/**
 * Shared pure helpers for FlagPilot data normalization, diff calculation,
 * rule-based release risk assessment, and timestamp formatting.
 */

export const ENVIRONMENT_ORDER = ['development', 'staging', 'production'];

export const ENVIRONMENT_LABELS = {
  development: 'Development',
  staging: 'Staging',
  production: 'Production',
};

export function formatDateTime(isoString) {
  if (!isoString) return '—';
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date);
}

export function formatRelativeTime(isoString) {
  if (!isoString) return '';
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return '';
  const diffSeconds = Math.round((date.getTime() - Date.now()) / 1000);
  const absSeconds = Math.abs(diffSeconds);
  const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' });

  if (absSeconds < 60) return rtf.format(diffSeconds, 'second');
  const diffMinutes = Math.round(diffSeconds / 60);
  if (Math.abs(diffMinutes) < 60) return rtf.format(diffMinutes, 'minute');
  const diffHours = Math.round(diffMinutes / 60);
  if (Math.abs(diffHours) < 24) return rtf.format(diffHours, 'hour');
  const diffDays = Math.round(diffHours / 24);
  return rtf.format(diffDays, 'day');
}

export function getEnvState(flagItem, envId) {
  if (!flagItem) return { present: false, enabled: null, value: null };
  if (flagItem.environments?.[envId]) {
    return flagItem.environments[envId];
  }
  const keyMap = {
    development: { enabled: flagItem.dev_enabled, value: flagItem.dev_value },
    staging: { enabled: flagItem.staging_enabled, value: flagItem.staging_value },
    production: { enabled: flagItem.prod_enabled, value: flagItem.prod_value },
  };
  const fallback = keyMap[envId] || { enabled: null, value: null };
  return {
    present: fallback.enabled !== null && fallback.enabled !== undefined,
    enabled: fallback.enabled ?? null,
    value: fallback.value ?? null,
  };
}

/**
 * Computes normalized pairwise configuration diff between a source and target environment.
 */
export function computeEnvironmentDiff(comparisons = [], sourceEnv, targetEnv) {
  return comparisons.map((flag) => {
    const source = getEnvState(flag, sourceEnv);
    const target = getEnvState(flag, targetEnv);

    const reasons = [];
    let diffType = 'IN_SYNC';

    if (source.present && !target.present) {
      diffType = 'MISSING_IN_TARGET';
      reasons.push(`Exists in ${ENVIRONMENT_LABELS[sourceEnv]} but absent in ${ENVIRONMENT_LABELS[targetEnv]}`);
    } else if (!source.present && target.present) {
      diffType = 'ONLY_IN_TARGET';
      reasons.push(`Present in ${ENVIRONMENT_LABELS[targetEnv]} only`);
    } else if (!source.present && !target.present) {
      diffType = 'UNCONFIGURED';
    } else {
      if (source.enabled !== target.enabled) {
        diffType = 'STATE_CHANGED';
        reasons.push(
          `Toggle state differs: ${ENVIRONMENT_LABELS[sourceEnv]} is ${source.enabled ? 'ON' : 'OFF'}, ${ENVIRONMENT_LABELS[targetEnv]} is ${target.enabled ? 'ON' : 'OFF'}`
        );
      }
      const srcVal = source.value ?? '';
      const tgtVal = target.value ?? '';
      if (srcVal !== tgtVal) {
        if (diffType === 'IN_SYNC') diffType = 'VALUE_CHANGED';
        reasons.push(`Remote value differs (${srcVal || 'empty'} vs ${tgtVal || 'empty'})`);
      }
    }

    return {
      ...flag,
      source,
      target,
      diffType,
      hasDiff: diffType !== 'IN_SYNC' && diffType !== 'UNCONFIGURED',
      diffReasons: reasons,
    };
  });
}

/**
 * Deterministic rule-based release risk assessment grounded strictly in actual
 * retrieved Flagsmith states, mirroring backend safety_engine.py precedence:
 * HIGH (Prod ON while Staging OFF) > UNKNOWN (unreachable/incomplete) > MEDIUM > LOW.
 */
export function assessReleaseRisk({
  flagName,
  sourceEnv,
  targetEnv,
  proposedEnabled,
  proposedValue,
  comparisons = [],
  flagsmithReachable = false,
  fetchComplete = true,
}) {
  const factors = [];
  const liveFlag = comparisons.find((f) => f.flag_name === flagName);

  if (!flagsmithReachable || !fetchComplete) {
    factors.push({
      severity: 'medium',
      text: !flagsmithReachable
        ? 'Live Flagsmith state could not be verified (instance unreachable). Missing or unverified telemetry is never classified as safe.'
        : 'Environment fetch is incomplete across Flagsmith environments. Safety cannot be verified without complete data.',
    });
    return {
      level: 'UNKNOWN',
      factors,
      liveFlag: liveFlag || null,
    };
  }

  if (!liveFlag) {
    factors.push({
      severity: 'medium',
      text: `Flag "${flagName || 'unknown'}" was not found in Development, Staging, or Production (MEDIUM risk).`,
    });
    return {
      level: 'MEDIUM',
      factors,
      liveFlag: null,
    };
  }

  // Simulate post-release state on target environment
  const normalizedProposedVal = proposedValue && String(proposedValue).trim() !== '' ? String(proposedValue).trim() : null;
  const simulated = {};
  for (const envId of ENVIRONMENT_ORDER) {
    const base = getEnvState(liveFlag, envId);
    simulated[envId] =
      envId === targetEnv
        ? { present: true, enabled: Boolean(proposedEnabled), value: normalizedProposedVal }
        : { present: Boolean(base.present), enabled: base.enabled ?? null, value: base.value || null };
  }

  const dev = simulated.development;
  const stg = simulated.staging;
  const prd = simulated.production;

  const prodOnStagingOff = prd.present && prd.enabled === true && stg.present && stg.enabled === false;
  const prodOnDevOff = prd.present && prd.enabled === true && dev.present && dev.enabled === false;
  const missingEnvs = ENVIRONMENT_ORDER.filter((e) => !simulated[e].present);

  let level = 'LOW';

  if (prodOnStagingOff) {
    level = 'HIGH';
    factors.push({
      severity: 'high',
      text: 'Production would be ON while Staging is OFF — high release risk (PROD_ON_STAGING_OFF).',
    });
  }

  if (prodOnDevOff) {
    if (level !== 'HIGH') level = 'MEDIUM';
    factors.push({
      severity: 'medium',
      text: 'Production would be ON while Development is OFF (PROD_ON_DEV_OFF).',
    });
  }

  if (missingEnvs.length > 0) {
    if (level !== 'HIGH') level = 'MEDIUM';
    factors.push({
      severity: 'medium',
      text: `Flag remains missing in ${missingEnvs.map((e) => ENVIRONMENT_LABELS[e]).join(', ')}.`,
    });
  }

  const presentEnvs = ENVIRONMENT_ORDER.filter((e) => simulated[e].present);
  if (presentEnvs.length >= 2) {
    const enabledSet = new Set(presentEnvs.map((e) => simulated[e].enabled));
    if (enabledSet.size > 1 && !prodOnStagingOff && !prodOnDevOff) {
      if (level !== 'HIGH') level = 'MEDIUM';
      factors.push({
        severity: 'medium',
        text: `Enabled state would differ after release (${presentEnvs.map((e) => `${ENVIRONMENT_LABELS[e]}=${simulated[e].enabled ? 'ON' : 'OFF'}`).join(', ')}).`,
      });
    }
    const valueSet = new Set(presentEnvs.map((e) => simulated[e].value ?? null));
    if (valueSet.size > 1) {
      if (level !== 'HIGH') level = 'MEDIUM';
      factors.push({
        severity: 'medium',
        text: `Configuration values would differ after release (${presentEnvs.map((e) => `${ENVIRONMENT_LABELS[e]}=${simulated[e].value ?? 'empty'}`).join(', ')}).`,
      });
    }
  }

  if (targetEnv === 'production') {
    factors.push({
      severity: level === 'HIGH' ? 'high' : 'low',
      text: 'Targets Production environment — explicit human Production confirmation is enforced on approval.',
    });
  } else if (sourceEnv && targetEnv) {
    factors.push({
      severity: 'low',
      text: `Promoting from ${ENVIRONMENT_LABELS[sourceEnv] || sourceEnv} to ${ENVIRONMENT_LABELS[targetEnv] || targetEnv} via human approval gate.`,
    });
  }

  if (level === 'LOW') {
    factors.unshift({
      severity: 'low',
      text: 'All three environments would agree cleanly on enabled state and configuration value after release.',
    });
  }

  return {
    level,
    factors,
    liveFlag,
  };
}
