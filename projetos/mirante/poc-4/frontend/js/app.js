/**
 * ECS Container Dashboard — main script
 *
 * Responsibilities:
 *   - Fetch container info from GET /api/info on page load
 *   - Populate the dashboard cards with the response data
 *   - Handle loading state (skeleton), error state, and retry logic
 *   - No external dependencies — vanilla JS (ES2020+)
 */

'use strict';

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

/** Backend endpoint. When served by Nginx, /api proxies to the backend. */
const API_INFO_URL = '/api/info';

/** Timeout for the fetch request (milliseconds). */
const FETCH_TIMEOUT_MS = 8000;

/** Sentinel value returned by the backend when data is unavailable. */
const NOT_AVAILABLE = 'Not Available';

// ---------------------------------------------------------------------------
// DOM references — resolved once at startup
// ---------------------------------------------------------------------------

const dom = {
  skeleton:        document.getElementById('skeleton'),
  dashboard:       document.getElementById('dashboard'),
  errorBanner:     document.getElementById('error-banner'),
  errorMessage:    document.getElementById('error-message'),
  retryBtn:        document.getElementById('retry-btn'),
  statusDot:       document.getElementById('status-dot'),
  statusText:      document.getElementById('status-text'),
  envBadge:        document.getElementById('env-badge'),
  footerYear:      document.getElementById('footer-year'),

  // Card values
  valApplication:  document.getElementById('val-application'),
  valHostname:     document.getElementById('val-hostname'),
  valContainerId:  document.getElementById('val-container-id'),
  valImage:        document.getElementById('val-image'),
  valImageTag:     document.getElementById('val-image-tag'),
  valPythonVersion:document.getElementById('val-python-version'),
  valCpu:          document.getElementById('val-cpu'),
  valMemory:       document.getElementById('val-memory'),
  valTaskFamily:   document.getElementById('val-task-family'),
  valRegion:       document.getElementById('val-region'),
  valAz:           document.getElementById('val-az'),
  valExecEnv:      document.getElementById('val-exec-env'),
  valCurrentTime:  document.getElementById('val-current-time'),
  valEnvironment:  document.getElementById('val-environment'),
  valLastRefreshed:document.getElementById('val-last-refreshed'),
};

// ---------------------------------------------------------------------------
// State helpers
// ---------------------------------------------------------------------------

/**
 * Show the loading skeleton and hide everything else.
 */
function showLoading() {
  setStatus('connecting', 'Connecting…');
  dom.skeleton.hidden = false;
  dom.skeleton.removeAttribute('aria-hidden');
  dom.dashboard.hidden = true;
  dom.errorBanner.hidden = true;
}

/**
 * Show the populated dashboard and hide skeleton / error.
 */
function showDashboard() {
  dom.skeleton.hidden = true;
  dom.skeleton.setAttribute('aria-hidden', 'true');
  dom.dashboard.hidden = false;
  dom.errorBanner.hidden = true;
}

/**
 * Show the error banner with a message, hide skeleton and dashboard.
 * @param {string} message — human-readable error description
 */
function showError(message) {
  setStatus('error', 'Offline');
  dom.skeleton.hidden = true;
  dom.skeleton.setAttribute('aria-hidden', 'true');
  dom.errorMessage.textContent = message;
  dom.errorBanner.hidden = false;
  // Keep dashboard visible if it was already populated (stale data).
}

/**
 * Update the connection status indicator in the header.
 * @param {'connecting'|'ok'|'error'} state
 * @param {string} label
 */
function setStatus(state, label) {
  dom.statusDot.className = `status-dot status-dot--${state}`;
  dom.statusText.textContent = label;
}

// ---------------------------------------------------------------------------
// Data fetching
// ---------------------------------------------------------------------------

/**
 * Fetch JSON from the given URL with a timeout.
 * Throws on network error, non-2xx status, or timeout.
 *
 * @param {string} url
 * @returns {Promise<object>}
 */
async function fetchJson(url) {
  const controller = new AbortController();
  const timerId = setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);

  try {
    const response = await fetch(url, { signal: controller.signal });

    if (!response.ok) {
      throw new Error(`Server returned ${response.status} ${response.statusText}`);
    }

    return await response.json();
  } catch (err) {
    if (err.name === 'AbortError') {
      throw new Error(`Request timed out after ${FETCH_TIMEOUT_MS / 1000}s`);
    }
    throw err;
  } finally {
    clearTimeout(timerId);
  }
}

// ---------------------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------------------

/**
 * Write a value into a card element.
 * Applies the --na modifier class when the value equals the NOT_AVAILABLE sentinel.
 *
 * @param {HTMLElement|null} el
 * @param {string|number|null|undefined} value
 */
function setCard(el, value) {
  if (!el) return;

  const text = (value !== null && value !== undefined && value !== '')
    ? String(value)
    : NOT_AVAILABLE;

  el.textContent = text;

  if (text === NOT_AVAILABLE) {
    el.classList.add('card__value--na');
  } else {
    el.classList.remove('card__value--na');
  }

  // For truncated cards also set the title attribute for tooltip on hover.
  if (el.classList.contains('card__value--truncate')) {
    el.setAttribute('title', text);
  }
}

/**
 * Format an ISO date-time string into a human-friendly local representation.
 * Returns the original string if parsing fails.
 *
 * @param {string} isoString
 * @returns {string}
 */
function formatDateTime(isoString) {
  if (!isoString || isoString === NOT_AVAILABLE) return NOT_AVAILABLE;
  try {
    const date = new Date(isoString);
    return new Intl.DateTimeFormat(navigator.language, {
      dateStyle: 'medium',
      timeStyle: 'long',
    }).format(date);
  } catch {
    return isoString;
  }
}

/**
 * Update the environment badge in the header.
 * @param {string} env
 */
function updateEnvBadge(env) {
  const normalised = (env || '').toLowerCase();
  dom.envBadge.textContent = normalised || '—';
  dom.envBadge.className = `badge badge--${normalised}`;
}

/**
 * Populate all dashboard cards with data from the API response.
 * @param {object} data — the raw JSON from /api/info
 */
function renderDashboard(data) {
  setCard(dom.valApplication,   data.application);
  setCard(dom.valHostname,      data.hostname);
  setCard(dom.valContainerId,   data.container_id);
  setCard(dom.valImage,         data.image);
  setCard(dom.valImageTag,      data.image_tag);
  setCard(dom.valPythonVersion, data.python_version);
  setCard(dom.valCpu,           data.cpu);
  setCard(dom.valMemory,        data.memory);
  setCard(dom.valTaskFamily,    data.task_family);
  setCard(dom.valRegion,        data.region);
  setCard(dom.valAz,            data.availability_zone);
  setCard(dom.valExecEnv,       data.execution_environment);
  setCard(dom.valCurrentTime,   formatDateTime(data.current_time));
  setCard(dom.valEnvironment,   data.environment);
  setCard(dom.valLastRefreshed, formatDateTime(new Date().toISOString()));

  updateEnvBadge(data.environment);
}

// ---------------------------------------------------------------------------
// Main load function
// ---------------------------------------------------------------------------

/**
 * Fetch container info and render the dashboard.
 * Safe to call multiple times (e.g., on retry).
 */
async function loadContainerInfo() {
  showLoading();

  try {
    const data = await fetchJson(API_INFO_URL);
    renderDashboard(data);
    showDashboard();
    setStatus('ok', 'Connected');
  } catch (err) {
    console.error('[dashboard] Failed to load container info:', err);
    showError(`Could not reach the backend API. ${err.message}`);
  }
}

// ---------------------------------------------------------------------------
// Initialisation
// ---------------------------------------------------------------------------

function init() {
  // Set footer year
  if (dom.footerYear) {
    dom.footerYear.textContent = new Date().getFullYear();
  }

  // Wire up retry button
  if (dom.retryBtn) {
    dom.retryBtn.addEventListener('click', () => loadContainerInfo());
  }

  // Initial data load
  loadContainerInfo();
}

// Run after the DOM is ready
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', init);
} else {
  init();
}
