/** Device settings render only capabilities supplied by the registry-bound catalog. */
const GROUPS = {
  cleaning: ["Уборка", "mdi:broom"], power: ["Мощность и режимы", "mdi:fan"],
  carpet: ["Ковры", "mdi:rug"], ai: ["Распознавание и навигация", "mdi:robot-outline"],
  dock: ["Станция", "mdi:ev-station"], maintenance: ["Уход и обслуживание", "mdi:tools"],
  voice: ["Язык и озвучка", "mdi:account-voice"], maps: ["Карты", "mdi:map-outline"],
  general: ["Дополнительно", "mdi:tune"], other: ["Дополнительно", "mdi:tune"],
};

function switchCommand(_control, value) {
  if (typeof value !== "boolean") throw new Error("Выберите состояние настройки.");
  return { service: value ? "turn_on" : "turn_off", data: {} };
}

function selectCommand(control, value) {
  if (!(control.options ?? []).includes(value)) throw new Error("Выбранный вариант недоступен.");
  return { service: "select_option", data: { option: value } };
}

function numberCommand(control, value) {
  const numeric = Number(value);
  const bounded = Number.isFinite(control.min) && Number.isFinite(control.max);
  if (String(value ?? "").trim() === "" || !Number.isFinite(numeric) || !bounded ||
      numeric < control.min || numeric > control.max) {
    throw new Error("Значение выходит за доступный диапазон.");
  }
  return { service: "set_value", data: { value: numeric } };
}

function timeCommand(_control, value) {
  if (!/^([01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9])?$/.test(value ?? "")) {
    throw new Error("Укажите время.");
  }
  return { service: "set_value", data: { time: value } };
}

const COMMANDS = {
  switch: switchCommand, select: selectCommand, number: numberCommand, time: timeCommand,
  button: () => ({ service: "press", data: {} }),
};

export function controlCommand(control, value) {
  const id = control?.entity_id;
  if (typeof id !== "string" || !/^(switch|select|number|button|time)\.[a-z0-9_]+$/.test(id)) {
    throw new Error("Настройка больше недоступна.");
  }
  const domain = id.split(".")[0];
  if (control.kind !== domain) throw new Error("Настройка изменилась. Откройте её заново.");
  const command = COMMANDS[domain](control, value);
  return { domain, service: command.service, data: { entity_id: id, ...command.data } };
}

export function voicePackStatus(capability) {
  if (capability?.current_language) return "Текущий язык: " + capability.current_language;
  if (capability?.current_packet_id) return "Установлен пакет " + capability.current_packet_id;
  return "Текущий язык не передан пылесосом.";
}

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

/** This UI never installs a voice pack on open; submission is always explicit. */
export function voicePackRequest(capability, values) {
  if (!capability?.supported || !capability.service) throw new Error("Установка озвучки недоступна.");
  const sourceUrl = String(values.url ?? "").trim();
  let url;
  try { url = new URL(sourceUrl); } catch { throw new Error("Укажите полный адрес файла озвучки."); }
  if (url.protocol !== "https:" || url.username || url.password) {
    throw new Error("Укажите HTTPS адрес без пароля.");
  }
  if (!/^[a-fA-F0-9]{32}$/.test(values.checksum ?? "")) throw new Error("Укажите контрольную сумму MD5 из источника пакета.");
  const size = Number(values.size);
  const language = String(values.language ?? "").trim();
  if (!Number.isSafeInteger(size) || size <= 0 || size > (capability.max_size ?? 33554432)) {
    throw new Error("Размер пакета выходит за допустимый предел.");
  }
  if (!language || language.length > 64 || /[\r\n\u0000]/.test(language)) throw new Error("Укажите идентификатор озвучки из источника пакета.");
  return { url: sourceUrl, checksum: values.checksum.toLowerCase(), size, language };
}

export class VacuumControlSettings extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._pending = new Set();
    this._rows = new Map();
  }

  connectedCallback() { this._ensureDOM(); }
  disconnectedCallback() { this.close(); }

  update(robot, hass) {
    this._robot = robot;
    this._hass = hass;
    this._ensureDOM();
    if (this._els.dialog.open) this._render();
  }

  open(robot, hass) {
    this.update(robot, hass);
    if (!this._els.dialog.open) this._els.dialog.showModal();
    this._render();
    this._els.close.focus();
  }

  close() { if (this._els?.dialog.open) this._els.dialog.close(); }

  _ensureDOM() {
    if (this._els) return;
    this.shadowRoot.innerHTML = [
      "<style>",
      ":host{color:var(--primary-text-color,#19232f);font-family:inherit}*{box-sizing:border-box}[hidden]{display:none!important}",
      "dialog{padding:0;border:1px solid var(--divider-color,#dce4e7);border-radius:22px;color:inherit;background:var(--card-background-color,#fff);width:min(650px,calc(100vw - 16px));max-width:calc(100vw - 16px);max-height:calc(100dvh - 16px);margin:auto;overflow:hidden;box-shadow:0 16px 80px #0005}",
      "dialog::backdrop{background:#10212b88;backdrop-filter:blur(3px)}",
      ".shell{display:flex;flex-direction:column;max-height:calc(100dvh - 18px);min-width:0}.head{padding:16px 18px 12px;display:flex;align-items:center;gap:12px;flex:none}.title{flex:1;min-width:0}h2{margin:0;font-size:1.15rem}p{line-height:1.45}.subtitle{font-size:.8rem;color:var(--secondary-text-color,#657280);margin:4px 0 0}",
      "button,input,select{font:inherit;color:inherit}button{cursor:pointer}button:disabled,input:disabled,select:disabled{opacity:.45;cursor:default}",
      "button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid var(--primary-color,#168c9e);outline-offset:2px}",
      ".close{width:42px;height:42px;border:0;border-radius:12px;background:var(--secondary-background-color,#eef3f5);font-size:1.25rem}",
      ".body{padding:0 18px 20px;overflow:auto;overscroll-behavior:contain;min-height:0}.group{margin:8px 0 20px}h3{display:flex;align-items:center;gap:8px;font-size:.92rem;margin:0 0 7px}h3 ha-icon{color:var(--primary-color,#168c9e)}",
      ".row{display:flex;align-items:center;gap:12px;border-top:1px solid var(--divider-color,#e1e8eb);min-height:58px;padding:10px 0}.label{flex:1;min-width:0;font-size:.86rem;overflow-wrap:anywhere}.availability{font-size:.72rem;color:var(--secondary-text-color,#657280);margin-top:3px}",
      ".field{flex:none;max-width:53%;min-width:0}select,input[type=number],input[type=url],input[type=text],input[type=time]{border:1px solid var(--divider-color,#ccd8de);border-radius:10px;background:var(--card-background-color,#fff);padding:9px;min-height:40px;width:100%}",
      "input[type=checkbox]{appearance:none;width:44px;height:26px;border-radius:18px;background:#bac7cd;position:relative;cursor:pointer;flex:none}input[type=checkbox]::after{content:'';position:absolute;left:3px;top:3px;width:20px;height:20px;border-radius:50%;background:white;box-shadow:0 1px 4px #0003}input[type=checkbox]:checked{background:var(--primary-color,#168c9e)}input[type=checkbox]:checked::after{left:21px}",
      ".number-field{display:flex;align-items:center;gap:5px;width:132px;font-size:.75rem}.number-field input{width:88px}.action{border:1px solid var(--divider-color,#ccd8de);border-radius:10px;background:var(--secondary-background-color,#eef3f5);min-height:40px;padding:8px 11px;font-size:.8rem}",
      ".message{font-size:.82rem;line-height:1.45;background:var(--secondary-background-color,#eef3f5);padding:10px 12px;border-radius:11px;overflow-wrap:anywhere}.message[data-error=true]{color:var(--error-color,#b00020)}",
      ".voice-intro{font-size:.82rem;color:var(--secondary-text-color,#657280);margin:6px 0 12px}.voice-form{display:grid;gap:10px}.voice-form label{display:grid;gap:5px;font-size:.8rem}.voice-form .two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:10px}.primary{background:var(--primary-color,#168c9e);color:var(--text-primary-color,#fff);border:0;border-radius:11px;padding:12px;font-weight:600}.voice-source{font-size:.76rem;line-height:1.4;color:var(--secondary-text-color,#657280)}",
      "</style>",
      '<dialog id="dialog" aria-labelledby="title"><div class="shell"><header class="head"><div class="title"><h2 id="title">Настройки пылесоса</h2><p id="subtitle" class="subtitle"></p></div><button type="button" id="close" class="close" aria-label="Вернуться к карте">×</button></header>',
      '<div class="body"><div id="groups"></div><details class="group" id="voice-pack" hidden><summary>Своя озвучка</summary>',
      '<p id="voice-current" class="voice-intro"></p><p class="voice-source">Укажите адрес и идентификатор пакета, предназначенного для этой модели. Размер и контрольная сумма будут получены автоматически.</p>',
      '<form class="voice-form" id="voice-form"><label>Адрес пакета<input id="pack-url" type="url" inputmode="url" required placeholder="https://…"></label>',
      '<label>Идентификатор озвучки<input id="pack-language" type="text" required maxlength="64" autocomplete="off" placeholder="Из источника пакета"></label>',
      '<button id="prepare-voice" class="action" type="submit">Подготовить пакет</button></form>',
      '<div id="prepared-package" hidden><p id="package-name" class="voice-intro"></p><p id="package-hash" class="voice-source"></p><p class="voice-source">Размер и MD5 получены. Совместимость с моделью должен подтверждать источник пакета.</p><button id="install-voice" class="primary" type="button" disabled>Установить озвучку</button></div></details>',
      '<p id="empty" class="voice-intro" hidden>Настройки появятся после загрузки возможностей пылесоса.</p><div id="message" class="message" role="status" aria-live="polite" hidden></div>',
      '</div></div></dialog>',
    ].join("");
    this._els = Object.fromEntries([...this.shadowRoot.querySelectorAll("[id]")].map((element) => [element.id, element]));
    this._els.close.addEventListener("click", () => this.close());
    this._els.dialog.addEventListener("cancel", (event) => { event.preventDefault(); this.close(); });
    this._els["voice-form"].addEventListener("submit", (event) => {
      event.preventDefault(); this._prepareVoice();
    });
    this._els["install-voice"].addEventListener("click", () => this._installVoice());
    for (const id of ["pack-url", "pack-language"]) this._els[id].addEventListener("input", () => this._invalidateVoice());
  }

  _render() {
    const controls = this._robot?.controls ?? [];
    this._els.subtitle.textContent = this._robot?.name ?? "";
    const signature = JSON.stringify(controls.map(({ state, available, ...schema }) => schema));
    if (signature !== this._schemaSignature) {
      this._schemaSignature = signature;
      this._renderGroups(controls);
    }
    for (const control of controls) this._updateControl(control);
    this._renderVoice(controls.length > 0);
  }

  _renderGroups(controls) {
    this._rows.clear();
    this._els.groups.replaceChildren();
    for (const [key, [name, icon]] of Object.entries(GROUPS)) {
      const members = controls.filter((control) => (GROUPS[control.group] ? control.group : "other") === key);
      if (!members.length) continue;
      const group = node("section", undefined, "group");
      const heading = node("h3");
      const symbol = node("ha-icon"); symbol.setAttribute("icon", icon);
      heading.append(symbol, document.createTextNode(name));
      group.append(heading, ...members.map((control) => this._controlRow(control)));
      this._els.groups.append(group);
    }
  }

  _renderVoice(hasControls) {
    const voice = this._robot?.voice_pack;
    this._els["voice-pack"].hidden = !voice?.supported || voice.prepare_service !== "vacuum_voice.prepare_voice_pack";
    this._els["voice-current"].textContent = voicePackStatus(voice);
    this._els.empty.hidden = hasControls || Boolean(voice?.supported);
    if (this._preparedVoice?.robot_entity_id !== this._robot?.entity_id) this._invalidateVoice();
    this._updateVoiceControls();
    if (this._hass?.user?.is_admin === false) {
      this._els["voice-current"].textContent = "Установка своей озвучки доступна администратору.";
    }
  }

  _controlRow(control) {
    const row = node("div", undefined, "row");
    const description = node("div", undefined, "label");
    const name = node("div", control.name);
    const availability = node("div", undefined, "availability");
    description.append(name, availability);
    let input;
    let field;
    if (control.kind === "sensor") {
      input = node("span", "", "field"); field = input;
    } else if (control.kind === "time") {
      input = node("input"); input.type = "time"; input.step = "60";
      field = node("div", undefined, "field"); field.append(input);
      input.addEventListener("change", () => this._change(control, input.value));
    } else if (control.kind === "switch") {
      input = node("input"); input.type = "checkbox"; input.setAttribute("role", "switch");
      field = input;
      input.addEventListener("change", () => this._change(control, input.checked));
    } else if (control.kind === "select") {
      input = node("select");
      for (const value of control.options ?? []) {
        const option = node("option", this._optionLabel(control, value)); option.value = value; input.append(option);
      }
      field = node("div", undefined, "field"); field.append(input);
      input.addEventListener("change", () => this._change(control, input.value));
    } else if (control.kind === "number") {
      input = node("input"); input.type = "number"; input.inputMode = "decimal";
      input.min = String(control.min); input.max = String(control.max); input.step = String(control.step ?? 1);
      field = node("div", undefined, "field number-field");
      field.append(input, node("span", control.unit ?? ""));
      input.addEventListener("change", () => this._change(control, input.value));
    } else {
      input = node("button", "Выполнить", "action"); input.type = "button";
      field = input; input.addEventListener("click", () => this._change(control));
    }
    input.setAttribute("aria-label", control.name);
    if (["select", "number", "time"].includes(control.kind)) {
      input.addEventListener("blur", () => {
        const latest = this._robot?.controls?.find((entry) => entry.entity_id === control.entity_id);
        if (latest) this._updateControl(latest, false);
      });
    }
    row.append(description, field);
    this._rows.set(control.entity_id, { row, input, availability });
    return row;
  }

  _optionLabel(control, value) {
    const state = this._hass?.states?.[control.entity_id];
    if (!state || typeof this._hass?.formatEntityState !== "function") return value;
    return this._hass.formatEntityState(state, value) || value;
  }

  _updateOptionLabels(input, control) {
    if (control.kind !== "select") return;
    for (const option of input.options) option.textContent = this._optionLabel(control, option.value);
  }

  _controlState(control) {
    return this._hass?.states[control.entity_id]?.state ?? control.state;
  }

  _controlAvailable(control, state) {
    if (control.available === false || state === "unavailable") return false;
    return control.kind === "button" || !["unknown", undefined, null].includes(state);
  }

  _updateControl(control, preserveEdit = true) {
    const elements = this._rows.get(control.entity_id);
    if (!elements) return;
    const state = this._controlState(control);
    const available = this._controlAvailable(control, state);
    const pending = this._pending.has(control.entity_id);
    elements.input.disabled = !available || pending;
    elements.availability.textContent = pending ? "Применяется…" : !available ? "Сейчас недоступно" : "";
    elements.availability.hidden = available && !pending;
    this._updateOptionLabels(elements.input, control);
    const editing = ["select", "number", "time"].includes(control.kind) &&
      this.shadowRoot.activeElement === elements.input;
    if (preserveEdit && editing) return;
    this._displayControlValue(elements.input, control, state, available);
  }

  _displayControlValue(input, control, state, available) {
    if (control.kind === "switch") input.checked = state === "on";
    if (["select", "number", "time"].includes(control.kind)) input.value = state ?? "";
    if (control.kind === "sensor") {
      input.textContent = available ? String(state) + (control.unit ? " " + control.unit : "") : "—";
    }
  }

  async _change(control, value) {
    if (this._pending.has(control.entity_id)) return;
    const latest = this._robot?.controls?.find((entry) => entry.entity_id === control.entity_id);
    if (!latest || latest.available === false) return;
    if (latest.confirmation && !globalThis.confirm(latest.confirmation)) return;
    this._pending.add(control.entity_id);
    this._updateControl(latest);
    try {
      const command = controlCommand(latest, value);
      await this._hass.callService(command.domain, command.service, command.data);
      this._message("Команда отправлена. Состояние обновится от пылесоса.");
    } catch (error) { this._message(error.message || "Не удалось применить настройку.", true); }
    finally { this._pending.delete(control.entity_id); this._updateControl(latest); }
  }

  _invalidateVoice() {
    if (this._preparedVoice) this._message("Данные пакета изменились. Подготовьте пакет заново.");
    this._preparedVoice = undefined;
    this._els["prepared-package"].hidden = true;
    this._els["install-voice"].disabled = true;
  }

  _setPreparingVoice(preparing) {
    this._preparingVoice = preparing;
    this._updateVoiceControls();
  }

  _updateVoiceControls() {
    const busy = Boolean(this._preparingVoice || this._installingVoice);
    const allowed = Boolean(this._robot?.voice_pack?.supported) && this._hass?.user?.is_admin !== false;
    this._els["prepare-voice"].disabled = !allowed || busy;
    this._els["install-voice"].disabled = !allowed || busy || !this._preparedVoice;
    this._els["pack-url"].disabled = busy;
    this._els["pack-language"].disabled = busy;
  }

  async _prepareVoice() {
    if (this._preparingVoice || this._installingVoice || !this._robot?.voice_pack?.supported) return;
    const capability = this._robot.voice_pack;
    if (capability.prepare_service !== "vacuum_voice.prepare_voice_pack") return;
    const request = {
      robot_entity_id: this._robot.entity_id,
      url: this._els["pack-url"].value.trim(),
      lang_id: this._els["pack-language"].value.trim(),
    };
    this._invalidateVoice();
    this._setPreparingVoice(true);
    this._message("Получаем размер и контрольную сумму пакета…");
    try {
      const pack = await this._fetchPreparedVoice(request);
      this._acceptPreparedVoice(capability, request, pack);
      this._message("Пакет подготовлен. Нажмите «Установить озвучку», чтобы передать его пылесосу.");
    } catch (error) { this._message(error.message || "Не удалось подготовить пакет.", true); }
    finally { this._setPreparingVoice(false); }
  }

  async _fetchPreparedVoice(request) {
    const result = await this._hass.callWS({
      type: "call_service", domain: "vacuum_voice", service: "prepare_voice_pack",
      service_data: request, return_response: true,
    });
    const response = result?.response ?? result;
    if (!response?.ok || response.status !== "prepared" || !response.package) {
      throw new Error(response?.message || "Не удалось подготовить пакет.");
    }
    return response.package;
  }

  _acceptPreparedVoice(capability, request, pack) {
    if (request.robot_entity_id !== this._robot?.entity_id || !this._robot?.voice_pack?.supported) {
      throw new Error("Пылесос изменился. Подготовьте пакет заново.");
    }
    const value = voicePackRequest(capability, {
      url: pack.url, checksum: pack.md5, size: pack.size, language: pack.lang_id,
    });
    if (value.url !== request.url || value.language !== request.lang_id) {
      throw new Error("Данные пакета изменились. Подготовьте его заново.");
    }
    this._preparedVoice = {
      robot_entity_id: request.robot_entity_id,
      inputUrl: request.url, inputLanguage: request.lang_id, package: value,
    };
    this._els["package-name"].textContent = (pack.filename || "Пакет озвучки") +
      " · " + (value.size / 1024 / 1024).toFixed(2) + " МБ";
    this._els["package-hash"].textContent = "MD5: " + value.checksum;
    this._els["prepared-package"].hidden = false;
    this._updateVoiceControls();
  }

  async _installVoice() {
    if (this._installingVoice || !this._preparedVoice) return;
    const capability = this._robot?.voice_pack;
    const prepared = this._preparedVoice;
    try {
      if (!capability?.supported || capability.service !== "dreame_vacuum.vacuum_install_voice_pack" ||
          prepared.robot_entity_id !== this._robot.entity_id ||
          prepared.inputUrl !== this._els["pack-url"].value.trim() ||
          prepared.inputLanguage !== this._els["pack-language"].value.trim()) {
        throw new Error("Подготовьте пакет заново.");
      }
      this._installingVoice = true;
      this._updateVoiceControls();
      this._message("Отправляем запрос на установку озвучки…");
      const value = prepared.package;
      await this._hass.callService("dreame_vacuum", "vacuum_install_voice_pack", {
        entity_id: this._robot.entity_id, url: value.url, md5: value.checksum,
        size: value.size, lang_id: value.language,
      });
      this._invalidateVoice();
      this._message("Запрос на установку отправлен. Дождитесь результата от пылесоса.");
    } catch (error) { this._message(error.message || "Не удалось установить озвучку.", true); }
    finally {
      this._installingVoice = false;
      this._updateVoiceControls();
    }
  }

  _message(text, error = false) {
    this._els.message.textContent = text;
    this._els.message.dataset.error = String(error);
    this._els.message.hidden = !text;
  }
}

if (!customElements.get("vacuum-control-settings")) {
  customElements.define("vacuum-control-settings", VacuumControlSettings);
}
