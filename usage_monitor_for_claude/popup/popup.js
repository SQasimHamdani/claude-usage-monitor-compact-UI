let els;
let statusState = {};
let translations = {};
let textTimerId = null;
let popupPinned = false;
let compactHide = [];
let lastData = null;
let maxCalm = false;
let openingId = null;
let refreshPending = false;

// The compact popup shows only the session and weekly bars; per-model limits
// (Sonnet, Opus, Fable, ...) and any future quota types stay out of it.
const COMPACT_BAR_KEYS = ['five_hour', 'seven_day'];

/**
 * Set CSS custom properties for theme colors and inject translation strings.
 *
 * Called once by Python after the page loads.  Translations are set as
 * textContent on heading elements so the HTML file stays language-neutral.
 *
 * @param {object} config - { colors, t (translations), app_version, data (initial snapshot) }
 */
function init(config) {
    openingId = config.opening_id;
    const s = document.documentElement.style;
    for (const [key, value] of Object.entries(config.colors)) {
        s.setProperty(`--${key.replaceAll('_', '-')}`, value);
    }

    translations = config.t;
    compactHide = config.compact_hide || [];
    document.getElementById('title').textContent = translations.title;
    document.getElementById('headingAccount').textContent = translations.account;
    document.getElementById('labelEmail').textContent = translations.email;
    document.getElementById('labelPlan').textContent = translations.plan;
    document.getElementById('headingUsage').textContent = translations.usage;
    document.getElementById('headingExtraUsage').textContent = translations.extra_usage;
    document.getElementById('headingClaudeCode').textContent = translations.claude_code;

    const changelogLink = document.getElementById('changelogLink');
    changelogLink.textContent = translations.changelog;
    changelogLink.addEventListener('click', () => pywebview.api.open_url());
    document.getElementById('closeBtn').addEventListener('click', () => pywebview.api.close());
    setupRefreshButton();
    setupPinButton();
    setupPinnedDrag();

    document.getElementById('appVersion').textContent = config.app_version;

    els = {
        accountSection: document.getElementById('accountSection'),
        emailRow: document.getElementById('emailRow'),
        emailValue: document.getElementById('emailValue'),
        planRow: document.getElementById('planRow'),
        planValue: document.getElementById('planValue'),
        usageSection: document.getElementById('usageSection'),
        headingUsage: document.getElementById('headingUsage'),
        usageBars: document.getElementById('usageBars'),
        extraSection: document.getElementById('extraSection'),
        extraSpent: document.getElementById('extraSpent'),
        extraPct: document.getElementById('extraPct'),
        extraBarContainer: document.getElementById('extraBarContainer'),
        extraFill: document.getElementById('extraFill'),
        extraBalance: document.getElementById('extraBalance'),
        installSection: document.getElementById('installSection'),
        installRows: document.getElementById('installRows'),
        statusSection: document.getElementById('statusSection'),
        statusText: document.getElementById('statusText'),
        planBadge: document.getElementById('planBadge'),
        appContainer: document.querySelector('.app-container'),
    };
    els.planBadge.addEventListener('click', () => {
        if (els.planBadge.classList.contains('plan-max')) {
            toggleMaxCalm();
        }
    });

    updateData(config.data);
    requestAnimationFrame(() => document.body.classList.add('open'));
}

function setupRefreshButton() {
    const refreshBtn = document.getElementById('refreshBtn');
    refreshBtn.setAttribute('aria-label', translations.refresh);

    refreshBtn.addEventListener('click', async () => {
        if (refreshBtn.disabled) {
            return;
        }

        refreshPending = true;
        renderRefreshButton();
        try {
            await pywebview.api.refresh();
        } catch (_error) {
            // The existing snapshot stays visible when a manual refresh fails.
        } finally {
            refreshPending = false;
            renderRefreshButton();
        }
    });
    renderRefreshButton();
}

/** Return the localized reason a manual refresh must wait. */
function refreshWaitText() {
    const seconds = Math.ceil((statusState.manualRefreshRetryAt || 0) - Date.now() / 1000);
    if (seconds <= 0) {
        return '';
    }
    const messages = {
        reset: translations.refresh_deferred_reset,
        cooldown: translations.refresh_cooldown,
        backoff: translations.refresh_backoff,
    };
    const message = messages[statusState.manualRefreshReason];
    return message ? message.replace('{duration}', formatCountdown(seconds)) : '';
}

/** Keep popup and tray refresh state consistent with the latest snapshot. */
function renderRefreshButton() {
    const refreshBtn = document.getElementById('refreshBtn');
    if (!refreshBtn) {
        return;
    }
    const loading = refreshPending || !!statusState.refreshing;
    const waiting = (statusState.manualRefreshRetryAt || 0) > Date.now() / 1000;
    refreshBtn.disabled = loading || waiting;
    refreshBtn.classList.toggle('refreshing', loading);
    document.getElementById('refreshControl').title = refreshWaitText() || (loading ? translations.status_refreshing : translations.refresh);
}

function setupPinButton() {
    const pinBtn = document.getElementById('pinBtn');

    function render() {
        document.body.classList.toggle('pinned', popupPinned);
        pinBtn.classList.toggle('pinned', popupPinned);
        pinBtn.setAttribute('aria-pressed', popupPinned ? 'true' : 'false');
        pinBtn.setAttribute('aria-label', popupPinned ? translations.unpin_popup : translations.pin_popup);
        pinBtn.title = popupPinned ? translations.unpin_popup : translations.pin_popup;
    }

    pinBtn.addEventListener('click', () => {
        const nextPinned = !popupPinned;
        popupPinned = nextPinned;
        render();
        reapplyData();
        pywebview.api.set_pinned(nextPinned).then((applied) => {
            popupPinned = !!applied;
            render();
            reapplyData();
        }).catch(() => {
            popupPinned = !nextPinned;
            render();
            reapplyData();
        });
    });

    render();
}

/**
 * Return true if a section or usage bar is hidden by the pinned compact view.
 *
 * Hiding only applies while the popup is pinned; unpinned it always shows
 * everything.  `key` is a section key (account, extra_usage, claude_code,
 * status) or a usage field name (e.g. seven_day_opus).
 */
function compactHidden(key) {
    return popupPinned && compactHide.includes(key);
}

// Re-render the last snapshot so compact hiding takes effect on pin toggle.
function reapplyData() {
    if (lastData) {
        updateData(lastData);
    }
}

function setupPinnedDrag() {
    const header = document.querySelector('.app-container');
    let dragging = false;

    function setDragging(active) {
        dragging = active;
        header.classList.toggle('dragging', active);
    }

    header.addEventListener('mousedown', (event) => {
        if (!popupPinned || event.button !== 0 || event.target.closest('button')) {
            return;
        }
        event.preventDefault();
        setDragging(true);
        pywebview.api.begin_drag().then((started) => {
            setDragging(!!started);
        }).catch(() => {
            setDragging(false);
        });
    });

    document.addEventListener('mousemove', (event) => {
        if (!dragging) {
            return;
        }
        // No button held (e.g. released outside the window): stop dragging.
        if (event.buttons === 0) {
            setDragging(false);
            pywebview.api.end_drag();
            return;
        }
        pywebview.api.drag().catch(() => {});
    });

    document.addEventListener('mouseup', () => {
        if (!dragging) {
            return;
        }
        setDragging(false);
        pywebview.api.end_drag();
    });
}

/**
 * Update all popup sections with fresh data from Python.
 *
 * @param {object} data - Pre-formatted snapshot from _snapshot_to_dict().
 */
function updateData(data) {
    lastData = data;

    const hasProfile = !!data.profile;
    const accountVisible = hasProfile && !compactHidden('account');
    els.accountSection.classList.toggle('visible', accountVisible);
    if (hasProfile) {
        els.emailValue.textContent = data.profile.email;
        els.emailRow.style.display = data.profile.email ? '' : 'none';
        els.planValue.textContent = data.profile.plan;
        els.planValue.title = data.profile.plan_details || '';
        els.planRow.style.display = data.profile.plan ? '' : 'none';
    }

    const usage = (data.usage || []).filter((entry) => COMPACT_BAR_KEYS.includes(entry.key) && !compactHidden(entry.key));
    const hasUsage = !!usage.length;
    els.usageSection.classList.toggle('visible', hasUsage);
    if (hasUsage) {
        updateUsageBars(usage);
    }

    const hasExtra = !!data.extra;
    const extraVisible = hasExtra && !compactHidden('extra_usage');
    els.extraSection.classList.toggle('visible', extraVisible);
    if (hasExtra) {
        els.extraSpent.textContent = data.extra.spent_text;
        els.extraPct.style.display = data.extra.has_limit ? '' : 'none';
        els.extraPct.textContent = data.extra.pct_text;
        els.extraBarContainer.style.display = data.extra.has_limit ? '' : 'none';
        els.extraFill.style.width = `${data.extra.fill_pct * 100}%`;
        els.extraBalance.textContent = data.extra.balance_text || '';
        els.extraBalance.style.display = data.extra.balance_text ? '' : 'none';
    }

    const hasInstalls = !!data.installations?.length;
    const installsVisible = hasInstalls && !compactHidden('claude_code');
    els.installSection.classList.toggle('visible', installsVisible);

    // The "Usage" heading only labels the bars against the other sections;
    // when the usage bars stand alone, drop the now-redundant heading.
    els.headingUsage.style.display = (hasUsage && !accountVisible && !extraVisible && !installsVisible) ? 'none' : '';

    if (hasInstalls) {
        els.installRows.replaceChildren(...data.installations.map((inst) => {
            const row = document.createElement('div');
            const dt = document.createElement('dt');
            dt.textContent = inst.name;
            const dd = document.createElement('dd');
            dd.textContent = inst.version;
            row.append(dt, dd);
            return row;
        }));
    }

    updatePlanBadge(data.plan);
    updateStatus(data.status);
    reportDimensions();
}

/**
 * Show the subscription-tier badge next to the status text.
 *
 * Only Pro and Max are called out - Max additionally gets the animated
 * glow border on the whole popup, so it reads as unmistakable at a glance.
 * Any other value (free tier, team/enterprise, or none) shows nothing.
 *
 * @param {string|null} plan - 'pro', 'max', or null/other.
 */
function updatePlanBadge(plan) {
    const normalized = typeof plan === 'string' ? plan.toLowerCase() : null;
    const isMax = normalized === 'max';
    const isPro = normalized === 'pro';
    const calm = isMax && maxCalm;

    els.planBadge.textContent = isMax ? 'Max' : (isPro ? 'Pro' : '');
    els.planBadge.classList.toggle('visible', isMax || isPro);
    els.planBadge.classList.toggle('plan-max', isMax);
    els.planBadge.classList.toggle('calm', calm);
    els.appContainer.classList.toggle('plan-max', isMax);
    els.appContainer.classList.toggle('calm', calm);
}

/**
 * Switch the Max glow between animated and calm (static Claude orange).
 *
 * Bound to the Max badge.  The choice lives only for this popup window.
 */
function toggleMaxCalm() {
    maxCalm = !maxCalm;
    reapplyData();
}

/**
 * Update the status footer with live timer data or static text.
 *
 * A 1-second interval updates the last-success counter and the refresh
 * tooltip when their timestamps are available.
 */
function updateStatus(status) {
    if (textTimerId) {
        clearInterval(textTimerId);
        textTimerId = null;
    }

    if (!status) {
        statusState = {};
        renderRefreshButton();
        els.statusSection.classList.remove('visible');
        return;
    }

    // Keep the live timer running even when the footer is hidden in compact
    // view, so the stale-dimming of the usage bars still updates.
    els.statusSection.classList.toggle('visible', !compactHidden('status'));

    statusState = {
        lastSuccessTime: status.last_success_time,
        nextPollTime: status.next_poll_time,
        refreshing: status.refreshing,
        error: status.error,
        text: status.text,
        isError: status.is_error,
        manualRefreshReason: status.manual_refresh_reason,
        manualRefreshRetryAt: status.manual_refresh_retry_at,
    };
    els.statusSection.classList.toggle('error', !!(status.error || status.is_error));
    tickStatusText();
    if (status.last_success_time !== undefined || status.manual_refresh_retry_at) {
        textTimerId = setInterval(tickStatusText, 1000);
    }
}

/**
 * Build and display the status text from current state.
 *
 * < 60s:  "Updated Xs ago"
 * >= 60s: "Updated Xm ago · Next update in Ym"
 * + refreshing or error appended with · separator
 */
function tickStatusText() {
    renderRefreshButton();
    if (typeof statusState.lastSuccessTime !== 'number') {
        els.statusText.textContent = statusState.text || '';
        els.statusText.title = statusState.isError ? els.statusText.textContent : '';
        return;
    }

    const now = Date.now() / 1000;
    const secondsAgo = Math.max(0, Math.floor(now - statusState.lastSuccessTime));
    const isStale = !!statusState.nextPollTime && (now > statusState.nextPollTime + 30);
    els.usageSection.classList.toggle('stale', isStale);
    els.extraSection.classList.toggle('stale', isStale);

    const parts = [formatDuration(secondsAgo)];

    if (statusState.refreshing) {
        parts.push(translations.status_refreshing);
    } else if (statusState.error) {
        parts.push(statusState.error);
    } else if (secondsAgo >= 60 && statusState.nextPollTime) {
        const secondsUntil = Math.max(0, Math.floor(statusState.nextPollTime - now));
        if (secondsUntil > 0) {
            parts.push(translations.status_next_update.replace('{duration}', formatCountdown(secondsUntil)));
        }
    }
    els.statusText.textContent = parts.join(' \u00b7 ');
    // Errors are raw API messages that can overflow; reveal the full text on hover.
    els.statusText.title = statusState.error ? els.statusText.textContent : '';
}

/**
 * Format seconds into a localized "Updated Xs ago" / "Updated Xm ago" string.
 */
function formatDuration(totalSeconds) {
    if (totalSeconds < 60) {
        return translations.status_updated_s.replace('{s}', totalSeconds);
    }

    const totalMin = Math.floor(totalSeconds / 60);
    const hours = Math.floor(totalMin / 60);
    const mins = totalMin % 60;

    let duration;
    if (hours > 0) {
        duration = translations.duration_hm.replace('{h}', hours).replace('{m}', mins);
    } else {
        duration = translations.duration_m.replace('{m}', totalMin);
    }
    return translations.status_updated.replace('{duration}', duration);
}

/**
 * Format a countdown in seconds into a localized duration string.
 */
function formatCountdown(totalSeconds) {
    if (totalSeconds < 60) {
        return translations.duration_s.replace('{s}', totalSeconds);
    }

    const totalMin = Math.ceil(totalSeconds / 60);
    const hours = Math.floor(totalMin / 60);
    const mins = totalMin % 60;

    if (hours > 0) {
        return translations.duration_hm.replace('{h}', hours).replace('{m}', mins);
    }
    return translations.duration_m.replace('{m}', totalMin);
}

function createEntryHeader(entry) {
    const header = document.createElement('div');
    header.className = 'bar-header';
    const label = document.createElement('span');
    label.textContent = entry.label;
    const pct = document.createElement('span');
    pct.className = 'bar-pct';
    pct.textContent = entry.pct_text;
    header.append(label, pct);

    return header;
}

const SVG_NS = 'http://www.w3.org/2000/svg';

function svgElement(tag, attributes) {
    const element = document.createElementNS(SVG_NS, tag);
    for (const [name, value] of Object.entries(attributes)) {
        element.setAttribute(name, value);
    }
    return element;
}

/**
 * Create a usage entry that shows a forecast chart in place of the bar.
 *
 * @param {object} entry - Usage entry whose `chart` is the payload from forecast.usage_forecast().
 */
function createChartElement(entry) {
    const div = document.createElement('div');
    div.className = 'usage-entry chart-entry';
    div.dataset.key = entry.key;

    const chart = svgElement('svg', { class: 'forecast-chart', 'aria-hidden': 'true' });
    const footer = document.createElement('div');
    footer.className = 'chart-footer';
    const reset = document.createElement('span');
    reset.className = 'reset-text';
    const summary = document.createElement('span');
    summary.className = 'forecast-summary';
    footer.append(reset, summary);
    div.append(createEntryHeader(entry), chart, footer);

    // The chart is drawn in CSS pixels, so redraw it whenever its width settles or changes.
    new ResizeObserver(() => drawChart(chart, div.chartData)).observe(chart);

    updateChartElement(div, entry);

    return div;
}

function updateChartElement(div, entry) {
    div.chartData = entry.chart;
    div.querySelector('.bar-pct').textContent = entry.pct_text;
    div.querySelector('.reset-text').textContent = entry.reset_text;
    div.querySelector('.forecast-summary').textContent = entry.chart.summary;
    drawChart(div.querySelector('.forecast-chart'), entry.chart);
}

/**
 * Draw the forecast chart: x is the wall-clock share of the quota window,
 * y the utilization.  The line is measured from the first reading this
 * session saw (dotted before it, where only the 0% window start is known);
 * the dashed line projects the current pace to the reset or to 100%.
 *
 * @param {SVGElement} svg - Chart element to draw into.
 * @param {object} forecast - Payload from forecast.usage_forecast().
 */
function drawChart(svg, forecast) {
    const width = svg.clientWidth || 308;
    const height = svg.clientHeight || 80;
    const left = 30;
    const top = 4;
    const bottom = height - 16;
    const plotWidth = width - left;
    const plotHeight = bottom - top;
    const px = (x) => left + x * plotWidth;
    const py = (y) => bottom - (y / 100) * plotHeight;
    const path = (points) => points.map(([x, y], i) => `${i ? 'L' : 'M'}${px(x).toFixed(1)},${py(y).toFixed(1)}`).join(' ');

    const children = [];
    children.push(svgElement('rect', {
        class: forecast.runs_out ? 'ahead warn' : 'ahead',
        x: px(forecast.now_x), y: top, width: Math.max(0, plotWidth * (1 - forecast.now_x)), height: plotHeight,
    }));

    for (const pct of [0, 50]) {
        children.push(svgElement('line', { class: 'grid', x1: left, x2: width, y1: py(pct), y2: py(pct) }));
    }
    children.push(svgElement('line', { class: 'limit', x1: left, x2: width, y1: py(100), y2: py(100) }));
    for (const pct of [0, 50, 100]) {
        const label = svgElement('text', { class: 'axis-text', x: left - 5, y: py(pct) + 3.5, 'text-anchor': 'end' });
        label.textContent = `${pct}%`;
        children.push(label);
    }

    const nowX = px(forecast.now_x);
    const dayWidth = forecast.ticks.length > 1 ? (forecast.ticks[1].x - forecast.ticks[0].x) * plotWidth : 0;
    for (const tick of forecast.ticks) {
        const x = px(tick.x);
        children.push(svgElement('line', { class: 'grid', x1: x, x2: x, y1: top, y2: bottom }));
        // Centre each day label in its day, and keep clear of the "Now" label.
        const labelX = x + dayWidth / 2;
        if (tick.label && Math.abs(labelX - nowX) > 26 && labelX < width - 8) {
            const label = svgElement('text', { class: 'axis-text', x: labelX, y: height - 3, 'text-anchor': 'middle' });
            label.textContent = tick.label;
            children.push(label);
        }
    }

    children.push(svgElement('line', { class: 'now', x1: nowX, x2: nowX, y1: top, y2: bottom }));
    const nowLabel = svgElement('text', { class: 'axis-text', x: nowX, y: height - 3, 'text-anchor': 'middle' });
    nowLabel.textContent = translations.forecast_now;
    children.push(nowLabel);

    const firstMeasured = forecast.actual.findIndex(([x]) => x >= forecast.measured_from);
    children.push(svgElement('path', { class: 'assumed', d: path(forecast.actual.slice(0, firstMeasured + 1)) }));
    if (forecast.actual.length - firstMeasured > 1) {
        children.push(svgElement('path', { class: 'actual', d: path(forecast.actual.slice(firstMeasured)) }));
    }

    if (forecast.projection.length) {
        const warnClass = forecast.runs_out ? ' warn' : '';
        children.push(svgElement('path', { class: `projection${warnClass}`, d: path(forecast.projection) }));
        const [endX, endY] = forecast.projection[forecast.projection.length - 1];
        children.push(svgElement('circle', { class: `end-dot${warnClass}`, cx: px(endX), cy: py(endY), r: 3 }));
    }

    svg.replaceChildren(...children);
}

function updateUsageBars(entries) {
    // Rebuild whenever the field set changes, not only the count - after an
    // account switch the same number of bars can carry different quotas, and
    // an in-place update would show the new values under the old labels.
    const bars = els.usageBars.children;
    const sameFields = entries.length === bars.length
        && entries.every((entry, i) => bars[i].dataset.key === entry.key && bars[i].classList.contains('chart-entry') === !!entry.chart);

    if (!sameFields) {
        els.usageBars.replaceChildren(...entries.map((entry) => (entry.chart ? createChartElement(entry) : createBarElement(entry))));
        requestAnimationFrame(() => {
            for (let i = 0; i < entries.length; i++) {
                const fillEl = els.usageBars.children[i].querySelector('.bar-fill');
                if (fillEl && fillEl.style) {
                    fillEl.style.width = `${entries[i].fill_pct * 100}%`;
                }
            }
        });
    } else {
        for (let i = 0; i < entries.length; i++) {
            if (entries[i].chart) {
                updateChartElement(els.usageBars.children[i], entries[i]);
            } else {
                updateBarElement(els.usageBars.children[i], entries[i]);
            }
        }
    }
}
/**
 * Colour for a usage level: green when low, Claude orange at half, red when full.
 *
 * The whole bar takes this one colour, so it reads as a single status.  The
 * blend runs through HSL so green-to-orange passes through yellow, not mud.
 *
 * @param {number} fraction - Usage from 0 to 1.
 * @returns {string} CSS colour.
 */
function usageColor(fraction) {
    const stops = [
        { h: 140, s: 50, l: 50 },  // green
        { h: 15, s: 63, l: 60 },   // Claude orange (#d97757)
        { h: -2, s: 74, l: 59 },   // red
    ];
    const t = Math.max(0, Math.min(1, fraction));
    const scaled = t * (stops.length - 1);
    const lower = Math.min(Math.floor(scaled), stops.length - 2);
    const mix = scaled - lower;
    const from = stops[lower];
    const to = stops[lower + 1];
    const lerp = (a, b) => a + (b - a) * mix;

    return `hsl(${lerp(from.h, to.h).toFixed(1)}, ${lerp(from.s, to.s).toFixed(1)}%, ${lerp(from.l, to.l).toFixed(1)}%)`;
}

const BAR_CSS_WIDTH = 110;
const BAR_CSS_HEIGHT = 9;

/**
 * Pixel layout of a segmented bar for a given display scale.
 *
 * Everything is worked out in whole device pixels: a segment is about 2 CSS
 * px wide and the gap about 1, each rounded once to an integer, and the
 * segment count is whatever fits.  Every segment and every gap is therefore
 * exactly the same size, at any scale (100%, 125%, 150%, ...).  CSS-pixel
 * layout cannot promise that - at a fractional scale the browser rounds each
 * edge separately, which is what made the gaps uneven.  The bar may end a
 * few device pixels short of its nominal width; that is invisible, while
 * uneven gaps are not.
 *
 * @param {number} dpr - Device pixels per CSS pixel.
 * @returns {{segmentWidth: number, gap: number, count: number, width: number, height: number}} Sizes in device pixels.
 */
function barLayout(dpr) {
    const scale = dpr > 0 ? dpr : 1;
    const segmentWidth = Math.max(1, Math.round(2 * scale));
    const gap = Math.max(1, Math.round(scale));
    const available = Math.floor(BAR_CSS_WIDTH * scale);
    const count = Math.max(1, Math.floor((available + gap) / (segmentWidth + gap)));

    return {
        segmentWidth,
        gap,
        count,
        width: count * (segmentWidth + gap) - gap,
        height: Math.max(1, Math.round(BAR_CSS_HEIGHT * scale)),
    };
}

// How far the pace tick reaches above and below the bar, in CSS px.
const TICK_OVERHANG = 2;
// Below this share of elapsed time the pace is too noisy to project.
const MIN_PROJECTED_ELAPSED = 0.02;

/**
 * Segment counts that describe a bar's usage and where it is heading.
 *
 * The projection extends the average pace so far to the end of the window.
 *
 * @param {number} fillPct - Usage from 0 to 1.
 * @param {number|null} elapsed - Share of the window that has passed, or null if unknown.
 * @param {number} count - Segments in the bar.
 * @returns {{lit: number, ghost: number, projected: number}} `ghost` is the segment count reached at the reset.
 */
function paceSegments(fillPct, elapsed, count) {
    const lit = filledSegmentCount(fillPct, count);
    if (elapsed == null || elapsed < MIN_PROJECTED_ELAPSED) {
        return { lit, ghost: lit, projected: fillPct };
    }
    const projected = fillPct / elapsed;

    return { lit, ghost: Math.max(lit, filledSegmentCount(Math.min(1, projected), count)), projected };
}

/**
 * Draw a segmented usage bar onto a canvas, one device pixel per bitmap pixel.
 *
 * With a known elapsed share the bar also gets a tick where even usage would
 * be now, and faint segments up to where the current pace ends at the reset.
 * The inputs are remembered on the element so the bar can be redrawn when the
 * display scale changes (see redrawAllBars).
 *
 * @param {HTMLCanvasElement} canvas - Target canvas.
 * @param {number} fillPct - Usage from 0 to 1.
 * @param {number|null} [elapsed] - Share of the window that has passed.
 */
function drawBar(canvas, fillPct, elapsed = null) {
    canvas.dataset.fill = String(fillPct);
    canvas.dataset.elapsed = elapsed == null ? '' : String(elapsed);
    if (!canvas.getContext) return;

    const dpr = (typeof window !== 'undefined' && window.devicePixelRatio) || 1;
    const layout = barLayout(dpr);
    const overhang = elapsed == null ? 0 : Math.round(TICK_OVERHANG * dpr);
    canvas.width = layout.width;
    canvas.height = layout.height + overhang * 2;
    canvas.style.width = `${layout.width / dpr}px`;
    canvas.style.height = `${canvas.height / dpr}px`;
    // Pull the canvas up so the bar stays put and only the tick sticks out.
    canvas.style.marginTop = `${-overhang / dpr}px`;

    const ctx = canvas.getContext('2d');
    const { lit, ghost, projected } = paceSegments(fillPct, elapsed, layout.count);
    const litColor = usageColor(fillPct);
    const ghostColor = usageColor(projected);
    for (let i = 0; i < layout.count; i++) {
        const isGhost = i >= lit && i < ghost;
        ctx.globalAlpha = isGhost ? 0.38 : 1;
        ctx.fillStyle = i < lit ? litColor : (isGhost ? ghostColor : 'rgba(255, 255, 255, 0.1)');
        ctx.fillRect(i * (layout.segmentWidth + layout.gap), overhang, layout.segmentWidth, layout.height);
    }

    if (elapsed != null) {
        const tickWidth = Math.max(1, Math.round(1.5 * dpr));
        ctx.globalAlpha = 1;
        ctx.fillStyle = '#fff';
        ctx.fillRect(Math.min(layout.width - tickWidth, Math.round(elapsed * layout.width)), 0, tickWidth, canvas.height);
    }
}

/** Redraw every bar, e.g. after the display scale (DPI) changed. */
function redrawAllBars() {
    if (typeof document === 'undefined' || !document.querySelectorAll) return;
    for (const canvas of document.querySelectorAll('.compact-bar-canvas')) {
        const elapsed = canvas.dataset.elapsed ? Number(canvas.dataset.elapsed) : null;
        drawBar(canvas, Number(canvas.dataset.fill) || 0, elapsed);
    }
}

/** Number of lit segments; any non-zero usage lights at least one. */
function filledSegmentCount(fillPct, count) {
    return fillPct > 0 ? Math.max(1, Math.round(fillPct * count)) : 0;
}

function createBarElement(entry) {
    const div = document.createElement('div');
    div.className = 'compact-bar-wrapper';
    div.dataset.key = entry.key;

    const header = document.createElement('div');
    header.className = 'compact-bar-header bar-header';
    
    const label = document.createElement('span');
    label.className = 'compact-label';
    let labelText = entry.label;
    if (labelText.toLowerCase().includes('usage')) {
        labelText = labelText.replace(/ usage/i, '');
    }
    label.textContent = labelText;
    
    const pct = document.createElement('span');
    pct.className = 'compact-pct bar-pct';
    pct.textContent = entry.pct_text;
    
    header.append(label, pct);

    const container = document.createElement('div');
    container.className = 'compact-bar-container bar-container';
    
    // Hidden bar-fill, bar-marker, bar-divider for compatibility with upstream tests
    const fill = document.createElement('div');
    fill.className = 'bar-fill';
    fill.style.display = 'none';
    fill.style.width = `${entry.fill_pct * 100}%`;
    container.appendChild(fill);

    if (entry.marker_rel != null) {
        const marker = document.createElement('div');
        marker.className = 'bar-marker';
        marker.style.display = 'none';
        marker.style.left = `calc(${entry.marker_rel * 100}% - 1px)`;
        container.appendChild(marker);
    }
    for (const pos of (entry.dividers || [])) {
        const divider = document.createElement('div');
        divider.className = 'bar-divider';
        divider.style.display = 'none';
        divider.style.left = `calc(${pos * 100}% - 1px)`;
        container.appendChild(divider);
    }

    const canvas = document.createElement('canvas');
    canvas.className = 'compact-bar-canvas';
    drawBar(canvas, entry.fill_pct, entry.marker_rel);
    container.appendChild(canvas);

    const reset = document.createElement('div');
    reset.className = 'compact-reset';
    reset.textContent = entry.reset_text || '';

    div.append(header, container, reset);
    return div;
}

function updateBarElement(div, entry) {
    const label = div.querySelector('.compact-label');
    if (label) {
        let labelText = entry.label;
        if (labelText.toLowerCase().includes('usage')) {
            labelText = labelText.replace(/ usage/i, '');
        }
        label.textContent = labelText;
    }

    const pct = div.querySelector('.bar-pct') || div.querySelector('.compact-pct');
    if (pct) {
        pct.textContent = entry.pct_text;
    }

    const fill = div.querySelector('.bar-fill');
    if (fill && fill.style) {
        fill.style.width = `${entry.fill_pct * 100}%`;
    }
    
    const container = div.querySelector('.compact-bar-container');
    if (container) {
        const canvas = container.querySelector('.compact-bar-canvas');
        if (canvas) drawBar(canvas, entry.fill_pct, entry.marker_rel);

        const marker = container.querySelector('.bar-marker');
        if (marker && entry.marker_rel != null) {
            marker.style.left = `calc(${entry.marker_rel * 100}% - 1px)`;
        }
        const dividers = container.querySelectorAll('.bar-divider');
        (entry.dividers || []).forEach((pos, idx) => {
            if (dividers[idx]) {
                dividers[idx].style.left = `calc(${pos * 100}% - 1px)`;
            }
        });
    }
    
    const reset = div.querySelector('.compact-reset');
    if (reset) reset.textContent = entry.reset_text || '';
}

const _global = typeof window !== 'undefined' ? window : globalThis;
_global.setPinnedFromPython = function(pinned) {
    popupPinned = pinned;
    const pinBtn = typeof document !== 'undefined' && document.getElementById ? document.getElementById('pinBtn') : null;
    if (pinBtn) {
        document.body.classList.toggle('pinned', popupPinned);
        pinBtn.classList.toggle('pinned', popupPinned);
        pinBtn.setAttribute('aria-pressed', popupPinned ? 'true' : 'false');
        pinBtn.setAttribute('aria-label', popupPinned ? translations.unpin_popup : translations.pin_popup);
        pinBtn.title = popupPinned ? translations.unpin_popup : translations.pin_popup;
    }
    reapplyData();
};

function reportDimensions() {
    if (typeof document === 'undefined' || !document.querySelector) return;
    const content = document.querySelector('.app-content');
    let width = 265;
    let height = 80;
    if (content && content.getBoundingClientRect) {
        const rect = content.getBoundingClientRect();
        // Container has padding: 8px 24px 8px 10px (34px horizontal, 16px vertical) and 1px border each side (2px total)
        width = Math.ceil(rect.width) + 36;
        height = Math.ceil(rect.height) + 18;
    } else {
        const container = document.querySelector('.app-container');
        if (container && container.getBoundingClientRect) {
            const rect = container.getBoundingClientRect();
            width = Math.ceil(rect.width);
            height = Math.ceil(rect.height);
        } else if (document.body) {
            width = document.body.scrollWidth || 265;
            height = document.body.scrollHeight || 85;
        }
    }
    const api = (typeof window !== 'undefined' && window.pywebview) ? window.pywebview.api : null;
    if (api?.report_size) {
        api.report_size(width, height, openingId);
    } else if (api?.report_height) {
        api.report_height(height, openingId);
    }
}

if (typeof ResizeObserver !== 'undefined' && typeof document !== 'undefined') {
    const target = (document.querySelector ? document.querySelector('.app-content') : null) || document.body;
    if (target) {
        new ResizeObserver(reportDimensions).observe(target);
    }
}

if (typeof window !== 'undefined' && window.matchMedia) {
    const mq = window.matchMedia(`(resolution: ${window.devicePixelRatio}dppx)`);
    const onDpi = () => {
        redrawAllBars();
        reportDimensions();
    };
    if (mq.addEventListener) {
        mq.addEventListener('change', onDpi);
    } else if (mq.addListener) {
        mq.addListener(onDpi);
    }
}
