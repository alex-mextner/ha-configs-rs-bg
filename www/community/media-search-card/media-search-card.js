(() => {
  const escape = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
  const response = (value) => value?.response ?? value;
  const size = (bytes) => Number.isFinite(Number(bytes)) && Number(bytes) > 0 ? `${(Number(bytes) / 1073741824).toLocaleString("ru-RU", { maximumFractionDigits: 2 })} ГБ` : "Размер неизвестен";
  const messages = {
    media_input_required: "Введите название или вставьте ссылку.",
    media_input_invalid: "Проверьте ссылку или название.",
    media_request_expired: "Предпросмотр устарел. Проверьте ссылку ещё раз.",
    video_unsupported: "Не удалось получить видео с этой страницы.",
    video_no_formats: "На странице не найдены доступные варианты видео.",
    video_size_limit: "Этот вариант превышает ограничение размера.",
    insufficient_space: "На диске недостаточно свободного места.",
    download_queue_full: "Очередь заполнена. Подождите завершения загрузок.",
  };
  const errorText = (value, fallback) => messages[value?.error_code] || value?.message || value?.error || fallback;
  const validEntry = (config) => typeof config?.entry_id === "string" && config.entry_id.length > 0;
  const refreshDownloads = () => window.dispatchEvent(new CustomEvent("transmission-refresh"));

  function inputKind(value) {
    const text = value.trim();
    if (/^magnet:/i.test(text)) return "Magnet-ссылка";
    const schemeless = /^(www\.|(?:m\.|music\.)?youtube\.com\/|youtu\.be\/|rutracker\.org\/)/i.test(text);
    if (!schemeless && !/^https?:\/\//i.test(text)) {
      return /^[A-Za-z][A-Za-z0-9+.-]*:\/\//.test(text) || /^[\\/]/.test(text) ? "Ссылка" : "Фильм или сериал";
    }
    try {
      const url = new URL(schemeless ? `https://${text}` : text);
      if (!["https:", "http:"].includes(url.protocol)) return "Ссылка";
      if (/(^|\.)rutracker\.org$/i.test(url.hostname)) return "RuTracker";
      if (/(^|\.)youtube\.com$/i.test(url.hostname) || url.hostname === "youtu.be") return "YouTube";
      return /\.torrent$/i.test(url.pathname) ? "Torrent-файл" : "Видео по ссылке";
    } catch {
      return "Ссылка";
    }
  }

  const styles = `<style>
    :host{display:block;min-width:0}*{box-sizing:border-box}
    .body{padding:18px;display:grid;gap:14px;color:var(--primary-text-color)}
    h2,h3,p{margin:0}h2{font-size:19px;font-weight:600}h3{font-size:16px;line-height:1.4;overflow-wrap:anywhere}
    form{display:grid;gap:10px}.input-row{display:flex;gap:8px;align-items:stretch}
    input,select{font:inherit;color:var(--primary-text-color);background:var(--card-background-color);border:1px solid var(--divider-color);border-radius:10px}
    input{min-width:0;width:100%;padding:12px;font-size:16px}select{max-width:100%;min-height:40px;padding:0 10px}
    input:focus-visible,select:focus-visible,button:focus-visible{outline:2px solid var(--primary-color);outline-offset:2px}
    button{min-height:42px;padding:0 14px;border:1px solid var(--divider-color);border-radius:10px;background:var(--secondary-background-color);color:var(--primary-text-color);font:inherit;font-weight:600;cursor:pointer}
    button.primary{background:var(--primary-color);color:var(--text-primary-color,#fff);border-color:var(--primary-color)}
    button:disabled{opacity:.5;cursor:default}.subrow,.actions,.meta{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
    .subrow{justify-content:space-between}.muted,.meta{font-size:13px;color:var(--secondary-text-color);line-height:1.5}
    .source{display:inline-flex;padding:3px 9px;border-radius:999px;background:var(--secondary-background-color);font-size:12px}
    .status{font-size:14px;line-height:1.45;overflow-wrap:anywhere}.status:empty{display:none}.status.error{color:var(--error-color,#b3261e)}.status.ok{color:var(--success-color,#0b8043)}
    .preview{display:grid;gap:12px;border-top:1px solid var(--divider-color);padding-top:14px}.preview:empty{display:none}
    .format-row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.format-row select{flex:1;min-width:0}.empty{font-size:14px;color:var(--secondary-text-color)}
    .jobs{display:grid;gap:12px}.job{display:grid;gap:8px;padding-top:12px;border-top:1px solid var(--divider-color)}
    .job:first-child{padding-top:0;border:0}.job-top{display:flex;align-items:flex-start;justify-content:space-between;gap:12px}
    .job-title{font-size:15px;line-height:1.4;overflow-wrap:anywhere;min-width:0}.job button{flex-shrink:0}
    progress{width:100%;height:7px;accent-color:var(--primary-color)}.job-error{font-size:13px;color:var(--error-color,#b3261e)}
    @media(max-width:420px){.body{padding:14px}.input-row{flex-wrap:wrap}.input-row input{flex:1 1 100%}.input-row button{flex:1}.subrow{align-items:flex-start}.format-row{align-items:stretch}.format-row select{flex-basis:100%}}
  </style>`;

  class MediaSearchCard extends HTMLElement {
    setConfig(config) {
      const previous = this.config?.entry_id;
      this.config = { media_type: "both", ...config };
      if (previous !== undefined && previous !== this.config.entry_id) { this._invalidate(); this._announceInput("draft"); }
      this._render();
      this._updateInput();
    }

    set hass(hass) { this._hass = hass; this._render(); this._updateInput(); }
    connectedCallback() { this._render(); this._updateInput(); }
    disconnectedCallback() { this._invalidate(); }
    getCardSize() { return this._preview ? 5 : 3; }

    _render() {
      if (!this.shadowRoot) this.attachShadow({ mode: "open" });
      if (this._rendered || !this.config) return;
      this.shadowRoot.innerHTML = `${styles}<ha-card><div class="body">
        <h2>Поиск и загрузка</h2>
        <form>
          <div class="input-row">
            <input id="query" type="text" aria-label="Название фильма, сериала или ссылка" placeholder="Название, YouTube, ссылка или magnet…" maxlength="8192" autocomplete="off" autocapitalize="off" spellcheck="false">
            <button id="submit" class="primary" type="submit">Найти</button>
          </div>
          <div class="subrow">
            <span id="kind" class="muted">Фильм или сериал</span>
            <select id="mediaType" aria-label="Что искать"><option value="both">Фильмы и сериалы</option><option value="movies">Фильмы</option><option value="series">Сериалы</option></select>
          </div>
          <div class="muted">По умолчанию: 1080p · до 10 ГБ</div>
        </form>
        <div id="status" class="status" role="status" aria-live="polite"></div>
        <div id="preview" class="preview"></div>
      </div></ha-card>`;
      this.shadowRoot.querySelector("form").addEventListener("submit", (event) => { event.preventDefault(); void this._submit(); });
      this._element("query").addEventListener("input", () => { this._invalidate(); this._announceInput("draft"); this._updateInput(); });
      this._element("mediaType").addEventListener("change", () => { this._invalidate(); this._announceInput("draft"); this._updateInput(); });
      this._element("preview").addEventListener("click", (event) => this._previewClick(event));
      this._element("preview").addEventListener("change", (event) => {
        if (event.target.id === "format") {
          this._selectedFormat = event.target.value;
          this._element("format-note").textContent = this._formatNote();
        } else if (event.target.id === "saveAs") this._selectedMediaType = event.target.value;
      });
      this._element("mediaType").value = ["both", "movies", "series"].includes(this.config.media_type) ? this.config.media_type : "both";
      this._rendered = true;
      this._updateInput();
    }

    _element(id) { return this.shadowRoot?.getElementById(id); }
    _capture() { return { generation: this._generation || 0, entry: this.config.entry_id }; }
    _current(captured) { return captured.generation === (this._generation || 0) && captured.entry === this.config.entry_id; }
    _status(kind, message) { const node = this._element("status"); if (node) { node.className = `status ${kind}`; node.textContent = String(message || ""); } }

    _invalidate() {
      this._generation = (this._generation || 0) + 1;
      this._busy = false;
      this._preview = null;
      this._selectedFormat = "";
      this._selectedMediaType = "video";
      this._showOther = false;
      if (this._element("preview")) this._element("preview").replaceChildren();
      this._status("", "");
    }

    _updateInput() {
      if (!this._rendered) return;
      const value = this._element("query").value.trim();
      const kind = inputKind(value);
      this._element("kind").textContent = kind;
      this._element("mediaType").hidden = kind !== "Фильм или сериал";
      this._element("submit").textContent = this._busy ? "Проверяю…" : kind === "Фильм или сериал" ? "Найти" : "Проверить";
      this._element("submit").disabled = !!this._busy || !this._hass || !value || !validEntry(this.config);
      if (!validEntry(this.config)) this._status("error", "Загрузка не настроена: выберите Transmission для этой панели.");
    }

    async _call(service, data) {
      const value = response(await this._hass.callService("rutracker_transmission", service, data, undefined, true, true));
      if (!value || typeof value !== "object") throw new Error("Сервис не вернул результат.");
      if (value.ok === false) throw new Error(errorText(value, "Не удалось выполнить запрос."));
      return value;
    }

    _announceInput(mode, query = "") {
      window.dispatchEvent(new CustomEvent("media-input-start", { detail: {
        entity: this.config.results_entity || "sensor.ruttracker_search_results", mode, query,
      } }));
    }

    async _submit() {
      const input = this._element("query")?.value.trim();
      if (!input || this._busy || !this._hass || !validEntry(this.config)) return;
      this._invalidate();
      const captured = this._capture();
      this._announceInput(inputKind(input) === "Фильм или сериал" ? "search" : "link", input);
      this._busy = true; this._updateInput();
      this._status("info", inputKind(input) === "Фильм или сериал" ? "Ищу варианты…" : "Проверяю ссылку…");
      try {
        const value = await this._call("resolve_input", {
          input, entry_id: captured.entry, media_type: this._element("mediaType").value,
          prefer_1080p: true, max_size_bytes: 10737418240,
        });
        if (!this._current(captured)) return;
        this._acceptPreview(value);
      } catch (error) {
        if (this._current(captured)) this._status("error", error.message || "Не удалось выполнить запрос.");
      } finally {
        if (this._current(captured)) { this._busy = false; this._updateInput(); this._renderPreview(); }
      }
    }

    _acceptPreview(value) {
      if (value.kind === "search") {
        this._status(value.status === "error" ? "error" : "ok", value.message || "Результаты поиска ниже.");
        return;
      }
      if (!["torrent", "video"].includes(value.kind) || typeof value.request_id !== "string" || !value.request_id) throw new Error("Не удалось подготовить загрузку.");
      this._preview = value;
      this._selectedMediaType = ["video", "movies", "series"].includes(value.media_type) ? value.media_type : "video";
      if (this._selectedMediaType === "series" && !value.series_available) this._selectedMediaType = "video";
      this._showOther = false;
      this._renderPreview();
      this._status("info", value.message || "Проверьте вариант и нажмите «Скачать».");
    }

    _formats() {
      const rows = Array.isArray(this._preview?.formats) ? this._preview.formats : [];
      return rows.filter((row) => row && typeof row === "object" && typeof row.format_id === "string" && row.format_id && (this._showOther || row.preferred === true));
    }

    _formatControls() {
      const formats = this._formats();
      if (!formats.some((row) => row.format_id === this._selectedFormat)) this._selectedFormat = formats[0]?.format_id || "";
      return `<div class="format-row">
        ${formats.length ? `<select id="format" aria-label="Качество видео"${this._busy ? " disabled" : ""}>${formats.map((row) => `<option value="${escape(row.format_id)}"${row.format_id === this._selectedFormat ? " selected" : ""}>${escape(row.label || `${row.height || "?"}p · ${size(row.filesize)}`)}</option>`).join("")}</select>` : '<span class="empty">Вариантов 1080p до 10 ГБ нет.</span>'}
        <button type="button" data-action="variants" aria-pressed="${!!this._showOther}"${this._busy ? " disabled" : ""}>${this._showOther ? "1080p до 10 ГБ" : "Другие варианты"}</button>
      </div>`;
    }

    _categoryControls() {
      return `<label class="format-row"><span class="muted">Сохранить как</span>
        <select id="saveAs" aria-label="Сохранить как"${this._busy ? " disabled" : ""}>
          ${[["video", "Видео"], ["movies", "Фильм"], ["series", this._preview.series_available ? "Сериал" : "Сериал — нет номера серии"]].map(([value, label]) => `<option value="${value}"${this._selectedMediaType === value ? " selected" : ""}${value === "series" && !this._preview.series_available ? " disabled" : ""}>${label}</option>`).join("")}
        </select></label>`;
    }

    _formatNote() {
      const selected = this._formats().find((row) => row.format_id === this._selectedFormat);
      return selected && !(Number(selected.filesize) > 0) ? "Размер неизвестен. Загрузка ограничена 10 ГБ." : "";
    }

    _renderPreview() {
      const value = this._preview;
      if (!value) return;
      const source = value.provider || (value.kind === "torrent" ? "Торрент" : "Видео");
      this._element("preview").innerHTML = `<h3>${escape(value.title || "Загрузка по ссылке")}</h3>
        <div class="meta"><span class="source">${escape(source)}</span>${value.kind === "torrent" ? `<span>${escape(size(value.size_bytes))}</span>` : ""}</div>
        ${value.kind === "video" ? this._formatControls() + `<div id="format-note" class="muted">${escape(this._formatNote())}</div>` + this._categoryControls() : ""}
        <div class="actions"><button type="button" class="primary" data-action="download"${this._busy || (value.kind === "video" && !this._selectedFormat) ? " disabled" : ""}>${this._busy ? "Добавляю…" : "Скачать"}</button></div>`;
    }

    _previewClick(event) {
      const button = event.target.closest("button[data-action]");
      if (!button || button.disabled || !this._preview) return;
      if (button.dataset.action === "variants") {
        this._showOther = !this._showOther;
        this._renderPreview();
        this._element("preview").querySelector('[data-action="variants"]')?.focus();
      } else if (button.dataset.action === "download") void this._download();
    }

    _downloadFields(video) {
      if (!video) return { paused: false };
      return { format_id: this._selectedFormat, media_type: this._selectedMediaType, allow_other: this._showOther && this._formats().find((row) => row.format_id === this._selectedFormat)?.preferred !== true };
    }

    async _download() {
      if (!this._preview || this._busy || !validEntry(this.config)) return;
      const prepared = this._preview;
      if (prepared.kind === "video" && !this._formats().some((row) => row.format_id === this._selectedFormat)) return;
      const captured = this._capture();
      this._busy = true; this._updateInput(); this._renderPreview();
      this._status("info", "Добавляю в загрузки…");
      try {
        const video = prepared.kind === "video";
        const value = await this._call(video ? "download_video" : "add_prepared_torrent", {
          request_id: prepared.request_id, entry_id: captured.entry,
          ...this._downloadFields(video),
        });
        refreshDownloads();
        if (!this._current(captured)) return;
        this._preview = null; this._element("preview").replaceChildren();
        this._status(value.warning ? "info" : "ok", value.warning || value.message || `Добавлено: ${value.title || prepared.title || "загрузка"}`);
      } catch (error) {
        if (this._current(captured)) this._status("error", error.message || "Не удалось добавить загрузку.");
      } finally {
        if (this._current(captured)) { this._busy = false; this._updateInput(); this._renderPreview(); }
      }
    }
  }

  const states = {
    queued: "В очереди", downloading: "Скачивается", merging: "Подготовка файла",
    completed: "Готово", cancelled: "Отменено", error: "Ошибка",
  };
  const activeState = (state) => ["queued", "downloading", "merging"].includes(state);

  class MediaVideoDownloadsCard extends HTMLElement {
    setConfig(config) {
      const previous = this.config?.entry_id;
      this.config = { refresh_interval: 10000, ...config };
      if (previous !== undefined && previous !== this.config.entry_id) {
        this._generation = (this._generation || 0) + 1; this._jobs = []; this._error = ""; this._loaded = false; this._initialAttempted = false;
      }
      this._render();
      if (this._connected && this._hass) void this._refresh();
    }
    set hass(hass) { this._hass = hass; this._render(); if (this._connected && !this._initialAttempted) void this._refresh(); }
    getCardSize() { return Math.max(2, Math.min(8, (this._jobs?.length || 0) + 1)); }

    connectedCallback() {
      this._connected = true;
      this._initialAttempted = false;
      this._refreshListener ||= () => { void this._refresh(true); };
      window.addEventListener("transmission-refresh", this._refreshListener);
      this._render();
      if (this._hass) void this._refresh();
    }

    disconnectedCallback() {
      this._connected = false;
      this._generation = (this._generation || 0) + 1;
      clearTimeout(this._timer);
      window.removeEventListener("transmission-refresh", this._refreshListener);
    }

    _schedule() {
      clearTimeout(this._timer);
      if (this._connected) this._timer = setTimeout(() => { void this._refresh(); }, Math.max(5000, Number(this.config.refresh_interval) || 10000));
    }

    async _refresh(force = false) {
      if (!this._connected || !this._hass || !validEntry(this.config)) return;
      const entry = this.config.entry_id;
      const generation = this._generation || 0;
      if (this._request?.entry === entry && this._request.generation === generation) {
        if (force) this._request.followup = true;
        return this._request.promise;
      }
      this._initialAttempted = true;
      const request = { entry, generation };
      this._request = request;
      request.promise = this._readJobs(request);
      return request.promise;
    }

    async _readJobs(request) {
      try {
        const value = response(await this._hass.callService("rutracker_transmission", "get_video_downloads", { entry_id: request.entry }, undefined, true, true));
        if (!this._owns(request)) return;
        if (!value || value.ok === false || !Array.isArray(value.jobs)) throw new Error(errorText(value, "Не удалось обновить загрузки."));
        this._jobs = value.jobs.filter((job) => job && typeof job === "object" && typeof job.id === "string" && job.id && states[job.state]).slice(0, 100);
        this._loaded = true; this._error = "";
      } catch (error) {
        if (this._owns(request)) this._error = error.message || "Не удалось обновить загрузки.";
      } finally {
        if (this._request === request) {
          this._request = null;
          this._render();
          if (request.followup && this._owns(request)) void this._refresh();
          else this._schedule();
        }
      }
    }

    _owns(request) { return this._connected && request.entry === this.config.entry_id && request.generation === (this._generation || 0); }

    _render() {
      if (!this.shadowRoot) {
        this.attachShadow({ mode: "open" });
        this.shadowRoot.addEventListener("click", (event) => {
          const button = event.target.closest("button[data-job]");
          if (button && !button.disabled) void this._cancel(button.dataset.job);
        });
      }
      const jobs = this._jobs || [];
      const markup = `${styles}<ha-card><div class="body"><h2>Видео по ссылкам</h2>
        ${this._error ? `<div class="status error" role="status">${escape(this._error)}</div>` : ""}
        <div class="jobs">${jobs.length ? jobs.map((job) => this._job(job)).join("") : '<div class="empty">Загрузки с YouTube и других сайтов появятся здесь.</div>'}</div>
      </div></ha-card>`;
      if (this._markup === markup) return;
      const focus = this.shadowRoot.activeElement?.dataset?.job;
      this.shadowRoot.innerHTML = markup; this._markup = markup;
      if (focus) Array.from(this.shadowRoot.querySelectorAll("button[data-job]")).find((node) => node.dataset.job === focus && !node.disabled)?.focus({ preventScroll: true });
    }

    _cancelKey(id, scope = { entry: this.config.entry_id, generation: this._generation || 0 }) { return JSON.stringify([scope.entry, scope.generation, id]); }

    _jobCancel(job) {
      return activeState(job.state) ? `<button data-job="${escape(job.id)}"${this._cancelling?.has(this._cancelKey(job.id)) ? " disabled" : ""} aria-label="Отменить загрузку: ${escape(job.title || "Видео")}">${this._cancelling?.has(this._cancelKey(job.id)) ? "Отменяю…" : "Отменить"}</button>` : "";
    }

    _job(job) {
      const percent = Math.max(0, Math.min(100, Number(job.progress) || 0));
      const indexing = job.state === "completed" && job.library_status === "pending";
      const indexingFailed = job.state === "completed" && job.library_status === "error";
      const label = indexing || indexingFailed ? "Скачано" : states[job.state];
      return `<div class="job"><div class="job-top"><div class="job-title">${escape(job.title || "Видео")}</div>
        ${this._jobCancel(job)}</div>
        <div class="meta"><span>${label}</span>${activeState(job.state) ? `<span>${Math.round(percent)}%</span>` : ""}<span>${escape(size(job.total_bytes || job.downloaded_bytes))}</span></div>
        ${indexing ? '<div class="muted" role="status">Добавляется в Kodi…</div>' : ""}
        ${indexingFailed ? `<div class="job-error" role="status">Не удалось добавить в Kodi.${job.library_error ? ` ${escape(job.library_error)}` : ""}</div>` : ""}
        ${activeState(job.state) ? `<progress max="100" value="${percent}" aria-label="Загружено ${Math.round(percent)}%"></progress>` : ""}
        ${job.state === "error" ? `<div class="job-error">${escape(errorText(job, "Загрузка не завершена."))}</div>` : ""}</div>`;
    }

    async _cancel(id) {
      const job = this._jobs?.find((item) => item.id === id);
      if (!job || !activeState(job.state) || this._cancelling?.has(this._cancelKey(id)) || !validEntry(this.config)) return;
      const captured = { entry: this.config.entry_id, generation: this._generation || 0 };
      const key = this._cancelKey(id, captured);
      this._cancelling ||= new Set(); this._cancelling.add(key); this._render();
      try {
        const value = response(await this._hass.callService("rutracker_transmission", "cancel_video", { job_id: id, entry_id: captured.entry }, undefined, true, true));
        if (!value || value.ok === false) throw new Error(errorText(value, "Не удалось отменить загрузку."));
        if (this._owns(captured)) this._error = "";
      } catch (error) {
        if (this._owns(captured)) this._error = error.message || "Не удалось отменить загрузку.";
      } finally {
        this._cancelling.delete(key);
        if (this._owns(captured)) { this._render(); await this._refresh(true); }
      }
    }
  }

  if (!customElements.get("media-search-card")) customElements.define("media-search-card", MediaSearchCard);
  if (!customElements.get("media-video-downloads-card")) customElements.define("media-video-downloads-card", MediaVideoDownloadsCard);
})();