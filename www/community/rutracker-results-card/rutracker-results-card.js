const trEscape = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
})[char]);

const trEscapeAttr = (value) => trEscape(value).replace(/`/g, "&#96;");
const trResponse = (value) => value?.response ?? value;
const trPublicUrl = (value) => {
  try {
    const url = new URL(String(value || ""));
    return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password ? url.href : "";
  } catch {
    return "";
  }
};
const trTorrentHash = (value) => /^[0-9a-f]{40}$/i.test(String(value || "")) ? String(value).toLowerCase() : "";
const trIsTrackerTopic = (value) => {
  try {
    const url = new URL(value);
    const topics = url.searchParams.getAll("t");
    return ["http:", "https:"].includes(url.protocol)
      && ["rutracker.org", "www.rutracker.org"].includes(url.hostname)
      && !url.username && !url.password && !url.port
      && ["/forum/viewtopic.php", "/forum/dl.php"].includes(url.pathname)
      && topics.length === 1 && /^[0-9]+$/.test(topics[0]);
  } catch {
    return false;
  }
};

const trOptional = (value) => {
  const text = String(value ?? "").trim();
  return ["", "unknown", "unavailable", "none", "None"].includes(text) ? "" : text;
};

const trRenderedMarkup = new WeakMap();

function trSetMarkup(root, markup) {
  if (trRenderedMarkup.get(root) === markup) return;
  const key = root.activeElement?.dataset?.focusKey;
  root.innerHTML = markup;
  trRenderedMarkup.set(root, markup);
  if (!key) return;
  const target = Array.from(root.querySelectorAll("button[data-focus-key]")).find(
    (button) => button.dataset.focusKey === key && !button.disabled && !button.hidden,
  );
  target?.focus({ preventScroll: true });
}

function trSourceRecovery(response) {
  const receipt = response?.source_recovery;
  if (receipt?.version !== 1 || typeof receipt?.source?.hash !== "string") return null;
  return { receipt: JSON.parse(JSON.stringify(receipt)), retryable: response.source_recovery_retryable === true };
}

class RuTrackerResultsCard extends HTMLElement {
  setConfig(config) {
    const previous = this.config?.entity;
    this.config = {
      entity: "sensor.ruttracker_search_results",
      select_entity: "select.rutracker_org_search_result",
      result_input: "input_text.rutracker_result_id",
      add_service: "rutracker_transmission.add",
      download_path_entity: "input_text.transmission_download_path",
      labels_entity: "input_text.transmission_labels",
      ...config,
    };
    if (previous !== undefined && previous !== this.config.entity) this._inputOwner = null;
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  connectedCallback() {
    this._ensureRoot();
    this._inputListener ||= (event) => {
      if (event.detail?.entity !== this.config?.entity) return;
      this._inputOwner = { ...event.detail, before: this._resultData().attrs.searched_at };
      this._render();
    };
    window.addEventListener("media-input-start", this._inputListener);
  }

  disconnectedCallback() {
    window.removeEventListener("media-input-start", this._inputListener);
  }

  _matchesInput(attrs) {
    const owner = this._inputOwner;
    if (!owner) return true;
    return owner.mode === "search" && attrs.query === owner.query
      && !!attrs.searched_at && attrs.searched_at !== owner.before;
  }

  getCardSize() {
    return 5;
  }

  _ensureRoot() {
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (event) => this._handleClick(event));
    }
  }

  _render() {
    this._ensureRoot();
    if (!this._hass || !this.config) return;

    const { attrs, preferred, alternatives, notes, status } = this._resultData();
    const visible = this._matchesInput(attrs);
    if (this.style) this.style.display = visible ? "" : "none";
    if (!visible) return;
    const feedbackGeneration = JSON.stringify([this.config.entity, attrs.searched_at, attrs.query]);
    if (this._feedbackGeneration !== feedbackGeneration) {
      this._feedbackGeneration = feedbackGeneration;
      this._feedbackBySelection = new Map();
    }
    if (this._query !== attrs.query) {
      this._query = attrs.query;
      this._showAll = false;
    }
    const results = this._showAll ? [...preferred, ...alternatives] : preferred;
    trSetMarkup(this.shadowRoot, `
      ${this._styles()}
      <ha-card header="Результаты поиска">
        <div class="body">
          ${this._renderSummary(attrs, status, results.length)}
          ${this._renderFilters(alternatives.length)}
          ${this._renderResults(results, attrs.selected_result_id, status, alternatives.length)}
          ${notes.length ? `<div class="notes">${notes.slice(0, 6).map((note) => `<div>${trEscape(note)}</div>`).join("")}</div>` : ""}
        </div>
      </ha-card>
    `);
  }

  _resultData() {
    const state = this._hass.states[this.config.entity];
    const attrs = state?.attributes || {};
    return {
      attrs,
      preferred: Array.isArray(attrs.results) ? attrs.results : [],
      alternatives: Array.isArray(attrs.alternatives) ? attrs.alternatives : [],
      notes: Array.isArray(attrs.notes) ? attrs.notes : [],
      status: attrs.status || state?.state || "idle",
    };
  }

  _renderSummary(attrs, status, count) {
    const current = Number(attrs.progress_current || 0);
    const total = Number(attrs.progress_total || 0);
    const percent = total > 0 ? Math.max(0, Math.min(100, Math.round((current / total) * 100))) : 0;
    const running = status === "running";
    const fallback = running ? "Проверяю кандидатов..." : `Найдено: ${count}`;
    return `<div class="summary">
      <div class="status"><span class="pill ${this._statusClass(status)}">${this._statusText(status)}</span><span>${trEscape(attrs.message || fallback)}</span></div>
      ${running && total > 0 ? `<div class="progress" title="${current}/${total}"><span style="width:${percent}%"></span></div>` : ""}
    </div>`;
  }

  _renderFilters(count) {
    const { attrs } = this._resultData();
    const focusKey = trEscapeAttr(JSON.stringify(["variants", this.config.entity, attrs.query, attrs.searched_at]));
    return `<div class="filter">
      <span>${this._showAll ? "Все варианты · размер всей раздачи" : "1080p · до 10 ГБ за всю раздачу"}</span>
      <button data-action="variants" data-focus-key="${focusKey}" aria-pressed="${!!this._showAll}"${count ? "" : " disabled"}>${this._showAll ? "Только 1080p до 10 ГБ" : `Другие варианты (${count})`}</button>
    </div>`;
  }

  _renderResults(results, selectedId, status, alternativeCount) {
    if (results.length) return `<div class="results">${results.map((item) => this._renderResult(item, selectedId, status)).join("")}</div>`;
    return `<div class="empty">${this._emptyMessage(status, alternativeCount)}</div>`;
  }

  _emptyMessage(status, alternativeCount) {
    if (status === "running") return "Идет поиск...";
    if (alternativeCount) return "Подходящих вариантов нет. Откройте другие варианты выше.";
    if (status === "error") return "Поиск не выполнен.";
    return "Пока нет результатов.";
  }

  _styles() {
    return `
      <style>
        :host{display:block}.body{padding:0 16px 16px}.summary{display:grid;gap:8px;padding-bottom:14px}.status{display:flex;gap:8px;align-items:center;flex-wrap:wrap;font-size:14px}
        .pill{display:inline-flex;align-items:center;min-height:24px;padding:0 9px;border-radius:999px;font-size:12px;font-weight:700;background:var(--secondary-background-color);color:var(--secondary-text-color)}
        .pill.ready{color:var(--success-color,#0b8043);background:color-mix(in srgb,var(--success-color,#0b8043) 14%,transparent)}.pill.disabled{color:var(--error-color,#b3261e);background:color-mix(in srgb,var(--error-color,#b3261e) 14%,transparent)}.pill.running{color:var(--info-color,#1769aa);background:color-mix(in srgb,var(--info-color,#1769aa) 14%,transparent)}
        .filter{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;padding-bottom:12px;color:var(--secondary-text-color);font-size:13px}.progress{height:6px;overflow:hidden;border-radius:999px;background:var(--divider-color)}.progress>span{display:block;height:100%;border-radius:inherit;background:var(--primary-color);transition:width 180ms ease}
        .empty{padding:22px 0;color:var(--secondary-text-color);text-align:center}.results{display:grid;gap:10px}.result{display:grid;gap:10px;padding:12px;border:1px solid var(--divider-color);border-radius:8px;background:var(--card-background-color)}.result.selected{border-color:var(--primary-color);box-shadow:inset 3px 0 0 var(--primary-color)}
        .top{display:flex;gap:8px;align-items:flex-start;justify-content:space-between}.title{min-width:0;color:var(--primary-text-color);font-size:15px;font-weight:650;line-height:1.25;text-decoration:none;overflow-wrap:anywhere}.title:hover{text-decoration:underline}
        .meta{display:flex;gap:8px;flex-wrap:wrap;color:var(--secondary-text-color);font-size:13px;line-height:1.35}.reason{color:var(--error-color,#b3261e);font-size:13px;overflow-wrap:anywhere}.feedback{padding:8px 10px;border-radius:6px;font-size:13px;overflow-wrap:anywhere}.feedback.ok{color:var(--success-color,#0b8043);background:color-mix(in srgb,var(--success-color,#0b8043) 12%,transparent)}.feedback.error{color:var(--error-color,#b3261e);background:color-mix(in srgb,var(--error-color,#b3261e) 12%,transparent)}.feedback.info{color:var(--info-color,#1769aa);background:color-mix(in srgb,var(--info-color,#1769aa) 12%,transparent)}
        .actions{display:flex;gap:8px;flex-wrap:wrap}button{min-height:36px;padding:0 12px;border:1px solid var(--divider-color);border-radius:6px;background:var(--secondary-background-color);color:var(--primary-text-color);font:inherit;font-weight:600;cursor:pointer}button.primary{border-color:var(--primary-color);background:var(--primary-color);color:var(--text-primary-color)}button:disabled{cursor:not-allowed;opacity:.45}.notes{display:grid;gap:5px;margin-top:12px;color:var(--secondary-text-color);font-size:12px;overflow-wrap:anywhere}
        @media(max-width:520px){.body{padding:0 12px 12px}.top{display:grid}.actions button{flex:1 1 120px}}
      </style>
    `;
  }

  _renderResult(item, selectedId, status) {
    const { id, topicId, title, url } = this._resultIdentity(item);
    const downloadable = item.downloadable !== false;
    const selected = id && id === selectedId;
    const reason = String(item.disabled_reason || "").trim();
    const stamp = this._captureSelection(id)?.stamp;
    const busy = this._pendingDownloads?.has(stamp) === true;
    const feedback = this._resultFeedback(id);
    const meta = this._resultMeta(item, id, topicId);
    return `
      <div class="result ${selected ? "selected" : ""}">
        <div class="top">
          ${url ? `<a class="title" href="${trEscapeAttr(url)}" target="_blank" rel="noreferrer">${trEscape(title)}</a>` : `<span class="title">${trEscape(title)}</span>`}
          <span class="pill ${downloadable ? "ready" : "disabled"}">${downloadable ? "Ссылка доступна" : "Недоступно"}</span>
        </div>
        <div class="meta">${meta.map((value) => `<span>${trEscape(value)}</span>`).join("")}</div>
        ${reason ? `<div class="reason">${trEscape(reason)}</div>` : ""}
        ${feedback ? `<div class="feedback ${trEscapeAttr(feedback.kind)}">${trEscape(feedback.message)}</div>` : ""}
        ${this._resultActions(id, downloadable, selected, busy, this._resultsReady(status))}
      </div>
    `;
  }

  _resultIdentity(item) {
    const id = String(item.id || (item.topic_id ? `rt-${item.topic_id}` : ""));
    const topicId = String(item.topic_id || "").trim();
    return {
      id, topicId,
      title: String(item.title || (topicId ? `RuTracker.org topic ${topicId}` : id)),
      url: trPublicUrl(item.url || (topicId ? `https://rutracker.org/forum/viewtopic.php?t=${topicId}` : "")),
    };
  }

  _resultMeta(item, id, topicId) {
    return [
      topicId ? `ID ${topicId}` : id, this._forumText(item), this._seedText(item),
      item.size ? `${String(item.size)} · вся раздача` : "Размер неизвестен",
      /^(tpb|thepiratebay|the pirate bay)$/i.test(String(item.provider || item.source || "")) ? "The Pirate Bay" : "RuTracker",
    ].filter(Boolean);
  }

  _resultActions(id, downloadable, selected, busy, ready) {
    const recovery = this._resultFeedback(id)?.recovery;
    const stamp = this._captureSelection(id)?.stamp;
    const focusKey = (action) => trEscapeAttr(JSON.stringify([action, stamp]));
    return `<div class="actions">
      <button data-action="select" data-focus-key="${focusKey("select")}" data-id="${trEscapeAttr(id)}"${ready && id && !busy ? "" : " disabled"}>${selected ? "Выбрано" : "Выбрать"}</button>
      <button class="primary" data-action="download" data-focus-key="${focusKey("download")}" data-id="${trEscapeAttr(id)}"${ready && downloadable && id && !busy ? "" : " disabled"}>${busy ? "Добавляю..." : "Скачать"}</button>
      ${recovery?.retryable ? `<button data-action="retry-source" data-focus-key="${focusKey("retry-source")}" data-id="${trEscapeAttr(id)}"${ready && !busy ? "" : " disabled"}>${busy ? "Настраиваю..." : "Повторить настройку очереди"}</button>` : ""}
    </div>`;
  }

  _forumText(item) {
    const name = String(item.forum_name || "").trim();
    const id = item.forum_id === undefined || item.forum_id === null ? "" : String(item.forum_id);
    return name && id ? `${name} (${id})` : name || (id ? `forum ${id}` : "");
  }

  _seedText(item) {
    return `${item.seeders ?? "?"} seeds / ${item.leechers ?? "?"} peers`;
  }

  _statusText(status) {
    if (status === "running") return "Поиск";
    if (status === "done") return "Готово";
    if (status === "error") return "Ошибка";
    return "Ожидание";
  }

  _statusClass(status) {
    if (status === "running") return "running";
    if (status === "error") return "disabled";
    return "ready";
  }

  async _handleClick(event) {
    const button = event.target.closest("button[data-action]");
    if (!button || button.disabled) return;
    if (button.dataset.action === "variants") {
      this._showAll = !this._showAll;
      this._render();
      return;
    }
    const id = button.dataset.id;
    if (!id || !this._availableResult(id) || this._pendingDownloads?.has(id)) return;
    button.disabled = true;
    try {
      if (button.dataset.action === "select") await this._selectResult(id);
      if (button.dataset.action === "download") await this._downloadResult(id);
      if (button.dataset.action === "retry-source") await this._retrySourceRegistration(id);
    } finally {
      button.disabled = false;
    }
  }

  async _selectResult(id) {
    if (!this._availableResult(id)) return;
    const calls = [];
    if (this.config.result_input) {
      calls.push(this._hass.callService("input_text", "set_value", {
        entity_id: this.config.result_input,
        value: id,
      }));
    }
    const selectState = this.config.select_entity ? this._hass.states[this.config.select_entity] : undefined;
    const option = (selectState?.attributes?.options || []).find((value) => String(value).startsWith(`${id} |`));
    if (this.config.select_entity && option) {
      calls.push(this._hass.callService("select", "select_option", {
        entity_id: this.config.select_entity,
        option,
      }));
    }
    await Promise.all(calls);
  }

  _captureSelection(id) {
    const item = this._availableResult(id);
    if (!item) return undefined;
    const { attrs } = this._resultData();
    const data = {
      result_id: id,
      search_timestamp: String(attrs.searched_at || ""),
      release_token: String(item.release_token || ""),
    };
    return {
      data, title: String(item.title || ""),
      stamp: JSON.stringify([this.config.entity, this.config.add_service, attrs.query,
        data, item.title, item.size, item.downloadable]),
    };
  }

  async _downloadResult(id) {
    const item = this._availableResult(id);
    if (!item || item.downloadable === false) return;
    const selection = this._captureSelection(id);
    if (this._pendingDownloads?.has(selection.stamp)) return;
    this._pendingDownloads ??= new Set();
    this._pendingDownloads.add(selection.stamp);
    this._setResultFeedback(selection, "info", "Отправляю в Transmission...");
    this._render();
    try {
      if (!selection.data.search_timestamp || !selection.data.release_token) {
        throw new Error("Обновите поиск и выберите раздачу снова.");
      }
      await this._selectResult(id);
      if (selection.stamp !== this._captureSelection(id)?.stamp) {
        throw new Error("Результаты поиска изменились. Выберите раздачу снова.");
      }
      await this._submitSelection(id, selection);
    } catch (error) {
      this._setResultFeedback(selection, "error", error?.message || String(error));
    } finally {
      this._pendingDownloads.delete(selection.stamp);
      this._render();
    }
  }

  async _submitSelection(id, selection) {
    const [domain, ...parts] = (this.config.add_service || "rutracker_transmission.add").split(".");
    const service = parts.join(".");
    const nativeAdd = domain === "rutracker_transmission";
    const wantsResponse = nativeAdd || (domain === "script" && service === "rutracker_add_selected");
    const data = wantsResponse ? { ...selection.data } : { result_id: id };
    if (nativeAdd) {
      data.download_dir = this._stateValue(this.config.download_path_entity);
      data.labels = this._stateValue(this.config.labels_entity);
      data.paused = false;
    }
    const response = trResponse(await this._hass.callService(domain, service, data, undefined, true, wantsResponse));
    this._showDownloadResponse(selection, response, wantsResponse);
  }

  _showDownloadResponse(selection, response, wantsResponse) {
    if (!wantsResponse) {
      this._setResultFeedback(selection, "info", "Команда отправлена сценарию. Добавление раздачи не подтверждено.");
      return;
    }
    if (response?.ok !== true) {
      this._setResultFeedback(selection, "error", response?.error || "Transmission не подтвердил добавление раздачи.");
      return;
    }
    const title = response.title || selection.title;
    const added = title ? "Добавлено: " + title : "Добавлено в Transmission.";
    this._setResultFeedback(selection, response.warning ? "info" : "ok", response.warning || added, this._sourceRecovery(response));
    window.dispatchEvent(new CustomEvent("transmission-refresh"));
  }

  _sourceRecovery(response) {
    return trSourceRecovery(response);
  }

  async _retrySourceRegistration(id) {
    const selection = this._captureSelection(id);
    if (!selection) return;
    const recovery = this._resultFeedback(id)?.recovery;
    if (!recovery?.retryable || this._pendingDownloads?.has(selection.stamp)) return;
    this._pendingDownloads ??= new Set();
    this._pendingDownloads.add(selection.stamp);
    this._setResultFeedback(selection, "info", "Повторяю настройку очереди...", recovery);
    this._render();
    try {
      const response = trResponse(await this._hass.callService(
        "rutracker_transmission", "retry_source_registration",
        { receipt: JSON.parse(JSON.stringify(recovery.receipt)) }, undefined, true, true,
      ));
      this._showSourceRetryResponse(selection, response, recovery);
    } catch (error) {
      this._setResultFeedback(selection, "error", error?.message || String(error), { ...recovery, retryable: false });
    } finally {
      this._pendingDownloads.delete(selection.stamp);
      this._render();
    }
  }

  _showSourceRetryResponse(selection, response, previous) {
    if (response?.ok === true) {
      this._setResultFeedback(selection, "ok", "Настройка очереди принята.", null);
      window.dispatchEvent(new CustomEvent("transmission-refresh"));
      return;
    }
    const returned = this._sourceRecovery(response);
    const same = returned && JSON.stringify(returned.receipt) === JSON.stringify(previous.receipt);
    const recovery = { ...previous, retryable: same && returned.retryable === true };
    this._setResultFeedback(selection, "error", response?.warning || response?.error || "Настройка очереди не подтверждена.", recovery);
  }

  _resultFeedback(id) {
    return this._feedbackBySelection?.get(this._captureSelection(id)?.stamp);
  }

  _setResultFeedback(selection, kind, message, recovery) {
    if (selection.stamp !== this._captureSelection(selection.data.result_id)?.stamp) return;
    const { attrs } = this._resultData();
    const generation = JSON.stringify([this.config.entity, attrs.searched_at, attrs.query]);
    if (this._feedbackGeneration !== generation) this._feedbackBySelection = new Map();
    this._feedbackGeneration = generation;
    this._feedbackBySelection ??= new Map();
    const retained = recovery === undefined ? this._feedbackBySelection.get(selection.stamp)?.recovery : recovery;
    this._feedbackBySelection.set(selection.stamp, { kind, message, recovery: retained });
  }

  _resultsReady(status) {
    const { attrs } = this._resultData();
    return this._matchesInput(attrs) && (status === "done" || (status === "error" && attrs.partial_results === true));
  }

  _availableResult(id) {
    const { status, preferred, alternatives } = this._resultData();
    if (!this._resultsReady(status)) return undefined;
    return [...preferred, ...alternatives].find((item) => this._resultIdentity(item).id === id);
  }

  _stateValue(entityId) {
    return trOptional(this._hass.states[entityId]?.state || "");
  }

  _resultTitle(id) {
    const attrs = this._hass.states[this.config.entity]?.attributes || {};
    const results = [...(attrs.results || []), ...(attrs.alternatives || [])];
    const item = Array.isArray(results) ? results.find((result) => String(result.id) === id) : undefined;
    return item?.title ? String(item.title) : "";
  }
}

const TR_FORM_STYLES = `
      <style>
        :host{display:block}.body{display:grid;gap:12px;padding:0 16px 16px}label{display:grid;gap:5px;color:var(--secondary-text-color);font-size:13px;font-weight:500}input,select{width:100%;box-sizing:border-box;min-height:42px;border:1px solid var(--divider-color);border-radius:6px;padding:0 10px;background:var(--card-background-color);color:var(--primary-text-color);font:inherit}input:focus,select:focus{outline:2px solid color-mix(in srgb,var(--primary-color) 45%,transparent);border-color:var(--primary-color)}.row{display:grid;grid-template-columns:1fr 160px;gap:10px}.actions{display:flex;gap:8px;flex-wrap:wrap}button{min-height:38px;padding:0 14px;border:1px solid var(--divider-color);border-radius:6px;background:var(--secondary-background-color);color:var(--primary-text-color);font:inherit;font-weight:650;cursor:pointer}button.primary{border-color:var(--primary-color);background:var(--primary-color);color:var(--text-primary-color)}button:disabled{cursor:not-allowed;opacity:.55}.status{min-height:20px;padding:8px 10px;border-radius:6px;color:var(--secondary-text-color);background:var(--secondary-background-color);font-size:13px;overflow-wrap:anywhere}.status.ok{color:var(--success-color,#0b8043);background:color-mix(in srgb,var(--success-color,#0b8043) 12%,transparent)}.status.error{color:var(--error-color,#b3261e);background:color-mix(in srgb,var(--error-color,#b3261e) 12%,transparent)}.status.info{color:var(--info-color,#1769aa);background:color-mix(in srgb,var(--info-color,#1769aa) 12%,transparent)}@media(max-width:520px){.body{padding:0 12px 12px}.row{grid-template-columns:1fr}.actions button{flex:1 1 130px}}
      </style>
    `;

class TransmissionFormCard extends HTMLElement {
  _stateValue(entityId) {
    return trOptional(this._hass.states[entityId]?.state || "");
  }

  _field(id) {
    return this.shadowRoot.getElementById(id)?.value || "";
  }

  _setField(id, value) {
    const input = this.shadowRoot.getElementById(id);
    if (input) input.value = value || "";
  }

  _setStatus(kind, message) {
    const status = this.shadowRoot.getElementById("status");
    if (status) {
      status.className = `status ${kind}`;
      status.textContent = message;
    }
  }
}

class RuTrackerSearchCard extends TransmissionFormCard {
  setConfig(config) {
    this.config = {
      query_entity: "input_text.rutracker_search_query",
      media_type_entity: "input_select.rutracker_media_type",
      default_media_type: "series",
      max_results: 8,
      verify_mode: "quick",
      verify_limit: 5,
      verify_timeout: 25,
      min_seeders: 1,
      ...config,
    };
    this._hydrateValues();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
    this._hydrateValues();
  }

  connectedCallback() {
    this._ensureRoot();
  }

  getCardSize() {
    return 3;
  }

  _ensureRoot() {
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (event) => this._handleClick(event));
      for (const name of ["input", "change"]) {
        this.shadowRoot.addEventListener(name, (event) => {
          const binding = this._hydratedBindings?.[event.target.id];
          if (binding) binding.edited = true;
        });
      }
    }
  }

  _render() {
    this._ensureRoot();
    if (!this._hass || !this.config || this._rendered) return;
    this.shadowRoot.innerHTML = `
      ${TR_FORM_STYLES}
      <ha-card header="Поиск фильмов и сериалов">
        <div class="body">
          <div class="row search-row">
            <label>Название<input id="query" maxlength="255" autocomplete="off"></label>
            <label>Тип<select id="mediaType"><option value="series">Сериалы</option><option value="movies">Фильмы</option><option value="both">Всё</option></select></label>
          </div>
          <div id="status" class="status">Готово.</div>
          <div class="actions"><button id="search" class="primary" data-action="search">Искать</button></div>
        </div>
      </ha-card>
    `;
    this._rendered = true;
  }


  _hydrateValues() {
    if (!this._rendered || !this.shadowRoot || !this._hass || !this.config) return;
    const bindings = [
      ["query", this.config.query_entity, ""],
      ["mediaType", this.config.media_type_entity, this.config.default_media_type || "series"],
    ];
    this._hydratedBindings ||= {};
    for (const binding of bindings) this._hydrateField(...binding);
  }

  _hydrateField(field, entityId, fallback) {
    const key = JSON.stringify([entityId, fallback]);
    let binding = this._hydratedBindings[field];
    if (binding?.key !== key) {
      binding = {key, ready: false, edited: false};
      this._hydratedBindings[field] = binding;
      this._setField(field, fallback);
    }
    if (binding.ready || binding.edited) return;
    const state = this._hass.states[entityId]?.state;
    if (entityId && (typeof state !== "string" || ["unknown", "unavailable"].includes(state))) return;
    this._setField(field, this._stateValue(entityId) || fallback);
    binding.ready = true;
  }

  async _handleClick(event) {
    const button = event.target.closest("button[data-action='search']");
    if (!button || button.disabled) return;
    const query = this._field("query").trim();
    const mediaType = this._field("mediaType") || this.config.default_media_type || "series";
    if (!query) {
      this._setStatus("error", "Введите название.");
      return;
    }
    button.disabled = true;
    this._setStatus("info", "Ищу и проверяю раздачи...");
    try {
      await Promise.all([
        this._setTextHelper(this.config.query_entity, query),
        this._setSelectHelper(this.config.media_type_entity, mediaType),
      ]);
      const response = trResponse(await this._hass.callService(
        "rutracker_transmission", "search", this._searchParameters(query, mediaType), undefined, true, true,
      ));
      this._showSearchResponse(response);
    } catch (error) {
      this._setStatus("error", error?.message || String(error));
    } finally {
      button.disabled = false;
    }
  }

  _searchParameters(query, mediaType) {
    return {
      query, media_type: mediaType,
      max_results: Number(this.config.max_results || 8),
      verify_mode: this.config.verify_mode || "quick",
      verify_limit: Number(this.config.verify_limit ?? 5),
      verify_timeout: Number(this.config.verify_timeout ?? 25),
      min_seeders: Number(this.config.min_seeders ?? 1),
    };
  }

  _showSearchResponse(response) {
    if (response?.superseded) {
      this._setStatus("info", "Выполнен более новый поиск.");
      return;
    }
    if (!response || !Array.isArray(response.results)) throw new Error("Сервис поиска не вернул результат.");
    this._setStatus(response.status === "error" ? "error" : "ok", response.message || `Найдено: ${response.results.length}`);
  }

  async _setTextHelper(entityId, value) {
    if (entityId) await this._hass.callService("input_text", "set_value", { entity_id: entityId, value });
  }

  async _setSelectHelper(entityId, option) {
    if (entityId) await this._hass.callService("input_select", "select_option", { entity_id: entityId, option });
  }


}

class TransmissionAddCard extends TransmissionFormCard {
  setConfig(config) {
    const previous = this.config;
    this.config = {
      torrent_entity: "input_text.transmission_torrent",
      labels_entity: "input_text.transmission_labels",
      download_path_entity: "input_text.transmission_download_path",
      default_download_path: "/home/ultra/Downloads",
      ...config,
    };
    if (!previous || previous.torrent_entity !== this.config.torrent_entity) {
      this._invalidateSourceRecovery();
      if (previous && this.shadowRoot) this._setStatus("info", "Поле раздачи изменено.");
    }
    this._hydrateValues();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
    this._hydrateValues();
  }

  connectedCallback() {
    this._ensureRoot();
  }

  getCardSize() {
    return 4;
  }

  _ensureRoot() {
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (event) => this._handleClick(event));
      for (const name of ["input", "change"]) {
        this.shadowRoot.addEventListener(name, (event) => {
          if (event.target?.tagName !== "INPUT") return;
          this._markFieldEdited(event.target.id);
          if (event.target.id === "torrent") {
            this._invalidateSourceRecovery();
            this._setStatus("info", "Поле раздачи изменено.");
          }
        });
      }
    }
  }

  _markFieldEdited(field) {
    const binding = this._hydratedBindings?.[field];
    if (binding) binding.edited = true;
  }

  _render() {
    this._ensureRoot();
    if (!this._hass || !this.config || this._rendered) return;
    this.shadowRoot.innerHTML = `
      ${TR_FORM_STYLES}
      <ha-card header="Add Torrent">
        <div class="body">
          <label>URL or magnet<input id="torrent" autocomplete="off" inputmode="url"></label>
          <div class="row"><label>Labels<input id="labels" autocomplete="off"></label><label>Download path<input id="downloadPath" autocomplete="off"></label></div>
          <div id="status" class="status">Готово.</div>
          <div class="actions"><button id="add" class="primary" data-action="add">Добавить</button><button data-action="clear">Очистить</button><button id="sourceRetry" data-action="retry-source" hidden>Повторить настройку очереди</button></div>
        </div>
      </ha-card>
    `;
    this._rendered = true;
  }

  _hydrateValues() {
    if (!this._rendered || !this.shadowRoot || !this._hass || !this.config) return;
    const bindings = [
      ["torrent", this.config.torrent_entity, ""],
      ["labels", this.config.labels_entity, ""],
      ["downloadPath", this.config.download_path_entity, this.config.default_download_path || ""],
    ];
    this._hydratedBindings ||= {};
    for (const binding of bindings) this._hydrateField(...binding);
  }

  _hydrateField(field, entityId, fallback) {
    const key = JSON.stringify([entityId, fallback]);
    let binding = this._hydratedBindings[field];
    if (binding?.key !== key) {
      binding = {key, ready: false, edited: false};
      this._hydratedBindings[field] = binding;
      this._setField(field, fallback);
    }
    if (binding.ready || binding.edited) return;
    const state = this._hass.states[entityId]?.state;
    if (entityId && (typeof state !== "string" || ["unknown", "unavailable"].includes(state))) return;
    this._setField(field, this._stateValue(entityId) || fallback);
    binding.ready = true;
  }

  async _handleClick(event) {
    const button = event.target.closest("button[data-action]");
    if (!button || button.disabled) return;
    if (button.dataset.action === "clear") {
      this._invalidateSourceRecovery();
      this._markFieldEdited("torrent");
      this._setField("torrent", "");
      this._setStatus("info", "Поле очищено.");
      await this._setHelper(this.config.torrent_entity, "");
      return;
    }
    if (button.dataset.action === "add") await this._addTorrent(button);
    if (button.dataset.action === "retry-source") await this._retrySourceRegistration();
  }

  async _addTorrent(button) {
    if (this._addPending || this._sourceRetryPending) return;
    const torrent = this._field("torrent").trim();
    const torrentEntity = this.config.torrent_entity;
    const labels = trOptional(this._field("labels"));
    const downloadPath = this._field("downloadPath").trim() || this.config.default_download_path || "";
    if (!torrent) {
      this._setStatus("error", "Вставьте URL или magnet.");
      return;
    }
    if (downloadPath && !downloadPath.startsWith("/")) {
      this._setStatus("error", "Download path должен быть абсолютным.");
      return;
    }
    this._invalidateSourceRecovery();
    const generation = this._submissionGeneration;
    this._addPending = true;
    button.disabled = true;
    this._setStatus("info", "Отправляю в Transmission...");
    try {
      await Promise.all([
        this._setHelper(torrentEntity, torrent),
        this._setHelper(this.config.labels_entity, labels),
        this._setHelper(this.config.download_path_entity, downloadPath),
      ]);
      await this._sendTorrent(torrent, labels, downloadPath, generation);
      this._clearSubmittedTorrent(torrent, torrentEntity, generation);
      window.dispatchEvent(new CustomEvent("transmission-refresh"));
    } catch (error) {
      if (generation === this._submissionGeneration) this._setStatus("error", error?.message || String(error));
    } finally {
      this._addPending = false;
      button.disabled = false;
      this._renderSourceRecovery();
    }
  }

  _clearSubmittedTorrent(torrent, entityId, generation) {
    if (generation !== this._submissionGeneration
      || entityId !== this.config.torrent_entity || this._field("torrent").trim() !== torrent) return;
    this._markFieldEdited("torrent");
    this._setField("torrent", "");
  }

  async _sendTorrent(torrent, labels, downloadPath, generation = this._submissionGeneration) {
    if (trIsTrackerTopic(torrent)) {
      const response = trResponse(await this._hass.callService("rutracker_transmission", "add", {
        magnet: torrent, download_dir: downloadPath, labels, paused: false,
      }, undefined, true, true));
      this._showAddedTopic(response, generation);
      return;
    }
    await this._hass.callService("script", "transmission_add_torrent", { torrent, labels, download_path: downloadPath });
    if (generation === this._submissionGeneration) this._setStatus("ok", "Запрос отправлен в Transmission.");
  }

  _showAddedTopic(response, generation = this._submissionGeneration) {
    if (response?.ok !== true) throw new Error(response?.error || "Transmission не подтвердил добавление раздачи.");
    if (generation !== this._submissionGeneration) return;
    this._manualRecovery = trSourceRecovery(response);
    const name = response.title || (response.topic_id ? `RuTracker.org topic ${response.topic_id}` : "");
    const message = name ? `Добавлено: ${name}` : "Добавлено в Transmission.";
    this._setStatus(response.warning ? "info" : "ok", response.warning || message);
    this._renderSourceRecovery();
  }

  _invalidateSourceRecovery() {
    this._submissionGeneration = (this._submissionGeneration || 0) + 1;
    this._manualRecovery = null;
    this._renderSourceRecovery();
  }

  _renderSourceRecovery() {
    const retry = this.shadowRoot?.getElementById("sourceRetry");
    const pending = Boolean(this._addPending || this._sourceRetryPending);
    if (retry) {
      retry.hidden = this._manualRecovery?.retryable !== true;
      retry.disabled = pending;
    }
    const add = this.shadowRoot?.getElementById("add");
    if (add) add.disabled = pending;
  }

  async _retrySourceRegistration() {
    const recovery = this._manualRecovery;
    if (!recovery?.retryable || this._addPending || this._sourceRetryPending) return;
    const generation = this._submissionGeneration;
    this._sourceRetryPending = true;
    this._setStatus("info", "Повторяю настройку очереди...");
    this._renderSourceRecovery();
    try {
      const response = trResponse(await this._hass.callService(
        "rutracker_transmission", "retry_source_registration",
        { receipt: JSON.parse(JSON.stringify(recovery.receipt)) }, undefined, true, true,
      ));
      if (generation === this._submissionGeneration && this._manualRecovery === recovery) {
        this._showSourceRetryResponse(response, recovery);
      }
    } catch (error) {
      if (generation === this._submissionGeneration && this._manualRecovery === recovery) {
        this._manualRecovery = { ...recovery, retryable: false };
        this._setStatus("error", error?.message || String(error));
      }
    } finally {
      this._sourceRetryPending = false;
      this._renderSourceRecovery();
    }
  }

  _showSourceRetryResponse(response, previous) {
    if (response?.ok === true) {
      this._manualRecovery = null;
      this._setStatus("ok", "Настройка очереди принята.");
      window.dispatchEvent(new CustomEvent("transmission-refresh"));
      return;
    }
    const returned = trSourceRecovery(response);
    const same = returned && JSON.stringify(returned.receipt) === JSON.stringify(previous.receipt);
    this._manualRecovery = { ...previous, retryable: same && returned.retryable === true };
    this._setStatus("error", response?.warning || response?.error || "Настройка очереди не подтверждена.");
  }

  async _setHelper(entityId, value) {
    if (!entityId) return false;
    const maximum = Number(this._hass.states?.[entityId]?.attributes?.max ?? 255);
    // Helper persistence must not prevent adding a valid longer magnet or path.
    // The service below receives the full field value directly.
    if (String(value).length > maximum) return false;
    await this._hass.callService("input_text", "set_value", { entity_id: entityId, value });
    return true;
  }


}

class TransmissionTorrentsCard extends HTMLElement {
  setConfig(config) {
    const previousEntry = this.config?.entry_id;
    const previousInterval = this.config?.refresh_interval;
    this.config = {
      entry_id: "01KVG98KSDY89B6XZBTXCGA56V",
      total_entity: "sensor.transmission_total_torrents",
      status_entity: "sensor.transmission_status",
      download_speed_entity: "sensor.transmission_download_speed",
      upload_speed_entity: "sensor.transmission_upload_speed",
      error_entity: "sensor.transmission_torrent_errors",
      play_service: "script.transmission_play_torrent",
      refresh_interval: 15000,
      ...config,
    };
    if (previousEntry !== this.config.entry_id) this._resetEntrySnapshot();
    if (previousInterval !== this.config.refresh_interval && this.isConnected) {
      this._restartRefreshInterval();
      this._scheduleRefresh(0, true);
    }
  }

  _resetEntrySnapshot() {
    this._snapshotReady = false;
    this._playbackSupported = false;
    this._serviceTorrents = [];
    this._snapshotEntry = undefined;
    this._lastRefresh = 0;
    this._refreshGeneration = (this._refreshGeneration || 0) + 1;
    this._refreshQueued = !!this._refreshing;
    this._actionErrors = new Map();
    this._message = "";
    this._render();
    this._scheduleRefresh(0, true);
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
    this._scheduleRefresh(this._lastRefresh ? 5000 : 0);
  }

  connectedCallback() {
    this._ensureRoot();
    this._onRefresh = () => this._refreshTorrents(true);
    window.addEventListener("transmission-refresh", this._onRefresh);
    this._restartRefreshInterval();
    this._scheduleRefresh(0, true);
  }

  _restartRefreshInterval() {
    if (this._interval) window.clearInterval(this._interval);
    this._interval = window.setInterval(() => this._refreshTorrents(false), Number(this.config?.refresh_interval || 15000));
  }

  disconnectedCallback() {
    if (this._interval) window.clearInterval(this._interval);
    if (this._refreshTimer) window.clearTimeout(this._refreshTimer);
    if (this._onRefresh) window.removeEventListener("transmission-refresh", this._onRefresh);
    this._interval = undefined;
    this._refreshTimer = undefined;
    this._onRefresh = undefined;
    this._refreshGeneration = (this._refreshGeneration || 0) + 1;
    this._snapshotReady = false;
  }

  getCardSize() {
    return 5;
  }

  _ensureRoot() {
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (event) => this._handleClick(event));
    }
  }

  _scheduleRefresh(delay, force = false) {
    if (!this.isConnected) return;
    if (force && this._refreshTimer) {
      window.clearTimeout(this._refreshTimer);
      this._refreshTimer = undefined;
    }
    if (this._refreshTimer) return;
    this._refreshTimer = window.setTimeout(() => {
      this._refreshTimer = undefined;
      this._refreshTorrents(force);
    }, delay);
  }

  async _refreshTorrents(force) {
    if (!this._hass || !this.config?.entry_id) return;
    if (force) {
      this._refreshGeneration = (this._refreshGeneration || 0) + 1;
      this._refreshQueued = true;
      this._snapshotReady = false;
      this._render();
    }
    if (this._refreshing) return this._refreshPromise;
    const now = Date.now();
    if (!force && this._lastRefresh && now - this._lastRefresh < 7000) return;
    this._refreshing = true;
    this._refreshPromise = this._drainRefresh();
    return this._refreshPromise;
  }

  async _drainRefresh() {
    try {
      do {
        this._refreshQueued = false;
        await this._fetchTorrentSnapshot();
      } while (this._refreshQueued);
    } finally {
      this._refreshing = false;
      this._refreshPromise = undefined;
      this._render();
    }
  }

  async _fetchTorrentSnapshot() {
    const entryId = this.config.entry_id;
    const generation = this._refreshGeneration || 0;
    const current = () => entryId === this.config.entry_id
      && generation === (this._refreshGeneration || 0);
    try {
      const result = await this._hass.callService("rutracker_transmission", "get_torrents", {
        entry_id: entryId,
      }, undefined, false, true);
      if (!current()) return;
      const response = trResponse(result);
      const returned = response?.torrents || {};
      this._playbackSupported = response?.playback_supported === true;
      this._serviceTorrents = Array.isArray(returned) ? returned : Object.entries(returned).map(([name, data]) => ({ ...data, name: data.name || name }));
      this._pruneActionErrors();
      this._lastRefresh = Date.now();
      this._snapshotReady = true;
      this._snapshotEntry = entryId;
      this._message = "";
    } catch (error) {
      if (!current()) return;
      this._snapshotReady = false;
      this._message = this._friendlyError(error);
      this._scheduleRefresh(12000);
    }
  }

  _pruneActionErrors() {
    const hashes = new Set(this._serviceTorrents.map(
      (torrent) => trTorrentHash(torrent.hash_string || torrent.hashString || torrent.hash),
    ));
    for (const hash of this._actionErrors?.keys() || []) {
      if (!hashes.has(hash)) this._actionErrors.delete(hash);
    }
  }

  _transmissionReady() {
    return this._snapshotReady === true && this._snapshotEntry === this.config.entry_id;
  }

  _render() {
    this._ensureRoot();
    if (!this._hass || !this.config) return;
    const torrents = this._torrents();
    const status = this._state(this.config.status_entity) || "unknown";
    const down = this._speed(this.config.download_speed_entity);
    const up = this._speed(this.config.upload_speed_entity);
    const transferState = this._transferState(torrents, status);
    const progress = this._progressSummary(torrents);
    const zeroSpeedNote = this._zeroSpeedNote(torrents);
    const errorSummary = this._errorSummary();
    trSetMarkup(this.shadowRoot, `
      <style>
        :host{display:block}.body{display:grid;gap:12px;padding:0 16px 16px}.summary{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}.metric{min-width:0;padding:10px;border:1px solid var(--divider-color);border-radius:8px;background:var(--secondary-background-color)}.label{color:var(--secondary-text-color);font-size:12px}.value{margin-top:4px;color:var(--primary-text-color);font-size:16px;font-weight:650;overflow-wrap:anywhere}.message{padding:8px 10px;border-radius:6px;color:var(--error-color,#b3261e);background:color-mix(in srgb,var(--error-color,#b3261e) 12%,transparent);font-size:13px}.note{padding:8px 10px;border-radius:6px;color:var(--primary-text-color);background:color-mix(in srgb,var(--primary-color) 10%,transparent);font-size:13px}.empty{padding:20px 0;color:var(--secondary-text-color);text-align:center}.list{display:grid;gap:10px}.torrent{display:grid;gap:10px;padding:12px;border:1px solid var(--divider-color);border-radius:8px;background:var(--card-background-color)}.torrent.has-error{border-color:color-mix(in srgb,var(--error-color,#b3261e) 70%,var(--divider-color))}.top{display:flex;gap:8px;justify-content:space-between;align-items:flex-start}.name{min-width:0;color:var(--primary-text-color);font-size:15px;font-weight:650;line-height:1.25;overflow-wrap:anywhere}.pill{flex:0 0 auto;display:inline-flex;align-items:center;min-height:24px;padding:0 9px;border-radius:999px;font-size:12px;font-weight:700;color:var(--secondary-text-color);background:var(--secondary-background-color)}.pill.active{color:var(--success-color,#0b8043);background:color-mix(in srgb,var(--success-color,#0b8043) 14%,transparent)}.pill.error{color:var(--error-color,#b3261e);background:color-mix(in srgb,var(--error-color,#b3261e) 14%,transparent)}.torrent-error{padding:8px 10px;border-radius:6px;color:var(--error-color,#b3261e);background:color-mix(in srgb,var(--error-color,#b3261e) 12%,transparent);font-size:13px;overflow-wrap:anywhere}.bar{height:7px;overflow:hidden;border-radius:999px;background:var(--divider-color)}.bar>span{display:block;height:100%;width:var(--pct);border-radius:inherit;background:var(--primary-color);transition:width 180ms ease}.meta{display:flex;gap:8px;flex-wrap:wrap;color:var(--secondary-text-color);font-size:13px;line-height:1.35}.actions{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}button{min-height:36px;border:1px solid var(--divider-color);border-radius:6px;padding:0 8px;background:var(--secondary-background-color);color:var(--primary-text-color);font:inherit;font-size:13px;font-weight:650;cursor:pointer}button.primary{border-color:var(--primary-color);background:var(--primary-color);color:var(--text-primary-color)}button.danger{color:var(--error-color,#b3261e)}button:disabled{cursor:not-allowed;opacity:.55}@media(max-width:560px){.body{padding:0 12px 12px}.summary{grid-template-columns:1fr}.top{display:grid}.actions{grid-template-columns:1fr}}
      </style>
      <ha-card header="Torrents">
        <div class="body">
          <div class="summary">
            <div class="metric"><div class="label">Передача</div><div class="value">${trEscape(transferState)}</div></div>
            <div class="metric"><div class="label">Прогресс</div><div class="value">${trEscape(progress)}</div></div>
            <div class="metric"><div class="label">Скорость</div><div class="value">↓ ${trEscape(down)} · ↑ ${trEscape(up)}</div></div>
          </div>
          ${errorSummary ? `<div class="message">${trEscape(errorSummary)}</div>` : ""}
          ${zeroSpeedNote ? `<div class="note">${trEscape(zeroSpeedNote)}</div>` : ""}
          ${this._message ? `<div class="message">${trEscape(this._message)}</div>` : ""}
          ${torrents.length && this._snapshotReady && !this._playbackSupported ? `<div class="note">Воспроизведение доступно только для Transmission на медиасервере.</div>` : ""}
          ${Array.from(this._actionErrors?.values() || []).map((error) => `<div class="message">${trEscape(error.name)}: ${trEscape(error.message)}</div>`).join("")}
          ${torrents.length ? `<div class="list">${torrents.map((torrent) => this._renderTorrent(torrent)).join("")}</div>` : `<div class="empty">${this._refreshing ? "Обновляю..." : "Нет торрентов."}</div>`}
        </div>
      </ha-card>
    `);
  }

  _transferState(torrents, daemonStatus) {
    const down = this._speedValue(this.config.download_speed_entity);
    const up = this._speedValue(this.config.upload_speed_entity);
    const incomplete = torrents.filter((torrent) => this._percent(torrent.percent_done ?? torrent.percentDone) < 99.995);
    if (down > 0 || up > 0) return down > 0 ? "Качается" : "Раздается";
    if (incomplete.length > 0) return "Не качается";
    if (torrents.length > 0) return "Завершено";
    return daemonStatus;
  }

  _progressSummary(torrents) {
    if (!torrents.length) return "0 торрентов";
    const percentages = torrents.map((torrent) => this._percent(torrent.percent_done ?? torrent.percentDone));
    const incomplete = percentages.filter((pct) => pct < 99.995);
    if (incomplete.length) {
      const best = Math.max(...incomplete);
      return `${best.toFixed(2)}% · ${incomplete.length} не завершен`;
    }
    return "100% · завершено";
  }

  _zeroSpeedNote(torrents) {
    const down = this._speedValue(this.config.download_speed_entity);
    const up = this._speedValue(this.config.upload_speed_entity);
    if (down > 0 || up > 0) return "";
    const incomplete = torrents
      .map((torrent) => ({
        pct: this._percent(torrent.percent_done ?? torrent.percentDone),
        status: this._statusText(torrent.status || "unknown"),
      }))
      .filter((torrent) => torrent.pct > 0 && torrent.pct < 99.995);
    if (!incomplete.length) return "";
    const best = incomplete.reduce((max, torrent) => Math.max(max, torrent.pct), 0);
    const statuses = [...new Set(incomplete.map((torrent) => torrent.status))].join(", ");
    return `Скачано ${best.toFixed(2)}% ранее. Сейчас скорость 0, статус: ${statuses}.`;
  }

  _renderTorrent(torrent) {
    const id = String(torrent.id ?? "");
    const name = String(torrent.name || "Torrent");
    const status = String(torrent.status || "unknown");
    const pct = this._percent(torrent.percent_done ?? torrent.percentDone);
    const downloadDir = String(torrent.download_dir || torrent.downloadDir || "");
    const errorText = this._torrentError(torrent);
    return `
      <div class="torrent ${errorText ? "has-error" : ""}">
        <div class="top"><div class="name">${trEscape(name)}</div>${this._renderTorrentStatus(status, errorText)}</div>
        <div class="bar" style="--pct:${pct}%;"><span></span></div>
        <div class="meta">${this._torrentMeta(torrent, pct, downloadDir).map(value => `<span>${trEscape(value)}</span>`).join("")}</div>
        ${errorText ? `<div class="torrent-error">Transmission: ${trEscape(errorText)}</div>` : ""}
        ${this._torrentActions(id, name, downloadDir, status, trTorrentHash(torrent.hash_string || torrent.hashString || torrent.hash))}
      </div>
    `;
  }

  _renderTorrentStatus(status, errorText) {
    const active = !this._isStoppedStatus(status);
    const className = errorText ? "error" : active ? "active" : "";
    const label = errorText ? "Ошибка" : this._statusText(status);
    return `<span class="pill ${className}">${trEscape(label)}</span>`;
  }

  _torrentMeta(torrent, pct, downloadDir) {
    const eta = [null, undefined, "None"].includes(torrent.eta) ? "ETA unknown" : `ETA ${torrent.eta}`;
    const ratio = torrent.ratio === undefined || torrent.ratio === null ? "" : `Ratio ${torrent.ratio}`;
    const labels = Array.isArray(torrent.labels) && torrent.labels.length ? `Labels ${torrent.labels.join(", ")}` : "";
    return [`${pct.toFixed(2)}%`, eta, ratio, downloadDir, labels].filter(Boolean);
  }

  _torrentActions(id, name, downloadDir, status, torrentHash) {
    const focusKey = (action) => trEscapeAttr(JSON.stringify([this.config.entry_id, torrentHash, id, action]));
    const stopped = this._isStoppedStatus(status);
    const action = stopped ? "start" : "stop";
    const label = stopped ? "Начать закачку" : "Остановить закачку";
    const disabled = id && this._canAct(torrentHash) && !this._pendingActions?.has(torrentHash) ? "" : " disabled";
    const playDisabled = disabled || !this._canPlay(torrentHash) || this._playPending ? " disabled" : "";
    return `<div class="actions">
      <button class="primary" data-action="play" data-focus-key="${focusKey("play")}" data-id="${trEscapeAttr(id)}" data-hash="${trEscapeAttr(torrentHash)}" data-name="${trEscapeAttr(name)}" data-download-dir="${trEscapeAttr(downloadDir)}"${playDisabled}>Играть</button>
      <button data-action="${action}" data-focus-key="${focusKey(action)}" data-id="${trEscapeAttr(id)}" data-hash="${trEscapeAttr(torrentHash)}" data-name="${trEscapeAttr(name)}"${disabled}>${label}</button>
      <button class="danger" data-action="remove" data-focus-key="${focusKey("remove")}" data-id="${trEscapeAttr(id)}" data-hash="${trEscapeAttr(torrentHash)}" data-name="${trEscapeAttr(name)}"${disabled}>Удалить</button>
    </div>`;
  }

  _beginTorrentAction(button) {
    if (!button || button.disabled) return undefined;
    const id = button.dataset.id;
    const infohash = trTorrentHash(button.dataset.hash);
    if (!id || !this._canAct(infohash) || this._pendingActions?.has(infohash)) return undefined;
    const action = button.dataset.action;
    if (action === "play" && (!this._canPlay(infohash) || this._playPending)) return undefined;
    const playRequest = action === "play" ? {} : undefined;
    if (playRequest) this._playPending = playRequest;
    this._pendingActions ??= new Set();
    this._pendingActions.add(infohash);
    this._actionErrors ??= new Map();
    this._actionErrors.delete(infohash);
    const entryId = this.config.entry_id;
    button.disabled = true;
    this._render();
    return { id, infohash, action, playRequest, entryId };
  }

  _finishTorrentAction(button, request) {
    this._pendingActions.delete(request.infohash);
    if (request.playRequest && this._playPending === request.playRequest) this._playPending = undefined;
    button.disabled = false;
    this._render();
  }

  async _handleClick(event) {
    const button = event.target.closest("button[data-action]");
    const request = this._beginTorrentAction(button);
    if (!request) return;
    try {
      const { id, infohash, action, entryId } = request;
      if (["start", "stop", "remove"].includes(action)) {
        if (!this._confirmTorrentRemoval(button, id)) return;
        const result = trResponse(await this._hass.callService("rutracker_transmission", "torrent_action", {
          entry_id: entryId, torrent_hash: infohash, action,
        }, undefined, true, true));
        this._requireTorrentActionConfirmation(result);
      } else if (action === "play") {
        await this._playTorrent(id, button.dataset);
      }
      if (request.entryId !== this.config.entry_id) return;
      this._actionErrors.delete(request.infohash);
      await this._refreshTorrents(true);
    } catch (error) {
      if (request.entryId !== this.config.entry_id) return;
      this._actionErrors.set(request.infohash, {
        name: button.dataset.name || request.id,
        message: error?.message || String(error),
      });
      this._render();
    } finally {
      this._finishTorrentAction(button, request);
    }
  }

  _confirmTorrentRemoval(button, id) {
    return button.dataset.action !== "remove"
      || window.confirm(`Удалить торрент "${button.dataset.name || id}"? Файлы не удаляются.`);
  }

  _requireTorrentActionConfirmation(result) {
    if (result?.ok !== true) throw new Error(result?.error || "Transmission не подтвердил действие.");
  }

  _canAct(infohash) {
    const ttl = Math.max(30000, Number(this.config.refresh_interval || 15000) * 2);
    return !!trTorrentHash(infohash) && this._snapshotReady === true
      && this._snapshotEntry === this.config.entry_id && this._transmissionReady() && Date.now() - this._lastRefresh <= ttl;
  }

  _canPlay(infohash) {
    return this._playbackSupported === true && this._canAct(infohash);
  }

  async _playTorrent(id, dataset) {
    const infohash = trTorrentHash(dataset.hash);
    if (!this._canPlay(infohash)) return;
    await this._callScript(this.config.play_service, {
      id,
      name: dataset.name || "",
      download_dir: dataset.downloadDir || "",
      media_type: "auto",
      torrent_hash: infohash,
    });
  }

  async _callScript(serviceName, data) {
    const [domain, ...parts] = String(serviceName || "").split(".");
    const service = parts.join(".");
    if (!domain || !service) throw new Error("Invalid play_service config");
    await this._hass.callService(domain, service, data);
  }

  _torrents() {
    if (Array.isArray(this._serviceTorrents)) return this._mergeTorrentErrors(this._serviceTorrents);
    const info = this._hass.states[this.config.total_entity]?.attributes?.torrent_info || {};
    return this._mergeTorrentErrors(Object.entries(info).map(([name, data]) => ({ name, ...data })));
  }

  _mergeTorrentErrors(torrents) {
    const errors = this._torrentErrors();
    if (!errors.length) return torrents;
    return torrents.map((torrent) => {
      // The native RPC snapshot's error is authoritative, including an empty one.
      if (Object.prototype.hasOwnProperty.call(torrent, "error_string")) return torrent;
      const infohash = trTorrentHash(torrent.hash_string || torrent.hashString || torrent.hash);
      const match = infohash && errors.find((error) => {
        const errorHash = trTorrentHash(error.hash_string || error.hashString || error.hash);
        return errorHash === infohash;
      });
      return match ? { ...torrent, transmission_error: match.error_string || match.error || match.probe_error || "" } : torrent;
    });
  }

  _torrentErrors() {
    const state = this._hass?.states?.[this.config.error_entity];
    const errors = state?.attributes?.errors;
    return Array.isArray(errors) ? errors : [];
  }

  _torrentError(torrent) {
    return String(torrent.transmission_error || torrent.error_string || torrent.errorString || "").trim();
  }

  _errorSummary() {
    const state = this._hass?.states?.[this.config.error_entity];
    const probeError = state?.attributes?.probe_error;
    if (probeError) return `Не могу прочитать ошибки Transmission: ${probeError}`;
    const count = Number(state?.state || 0);
    if (Number.isFinite(count) && count > 0) return `Transmission сообщает об ошибках: ${count}`;
    return "";
  }

  _state(entityId) {
    return trOptional(this._hass.states[entityId]?.state || "");
  }

  _speed(entityId) {
    const value = this._speedValue(entityId);
    const unit = this._hass.states[entityId]?.attributes?.unit_of_measurement || "MB/s";
    return `${Number.isFinite(value) ? value.toFixed(2) : "0.00"} ${unit}`;
  }

  _speedValue(entityId) {
    const value = Number(this._hass.states[entityId]?.state);
    return Number.isFinite(value) ? value : 0;
  }

  _percent(value) {
    if (typeof value === "number") return Math.max(0, Math.min(100, value > 1 ? value : value * 100));
    const number = Number(String(value || "0").replace("%", ""));
    return Number.isFinite(number) ? Math.max(0, Math.min(100, number)) : 0;
  }

  _statusText(status) {
    const normalized = String(status).toLowerCase();
    if (normalized === "0") return "Пауза";
    if (normalized === "4") return "Качается";
    if (normalized === "6") return "Раздается";
    if (normalized === "downloading") return "Качается";
    if (normalized === "seeding") return "Раздается";
    if (normalized === "stopped" || normalized === "paused") return "Пауза";
    if (normalized === "error") return "Ошибка";
    if (normalized === "checking") return "Проверка";
    return status;
  }

  _isStoppedStatus(status) {
    const normalized = String(status).toLowerCase();
    return normalized === "0" || normalized === "stopped" || normalized === "paused";
  }

  _friendlyError(error) {
    const message = error?.message || String(error);
    if (/not loaded/i.test(message)) {
      return "Transmission еще загружается, повторю автоматически.";
    }
    return message;
  }

}

if (!customElements.get("rutracker-results-card")) customElements.define("rutracker-results-card", RuTrackerResultsCard);
if (!customElements.get("rutracker-search-card")) customElements.define("rutracker-search-card", RuTrackerSearchCard);
if (!customElements.get("transmission-add-card")) customElements.define("transmission-add-card", TransmissionAddCard);
if (!customElements.get("transmission-torrents-card")) customElements.define("transmission-torrents-card", TransmissionTorrentsCard);
