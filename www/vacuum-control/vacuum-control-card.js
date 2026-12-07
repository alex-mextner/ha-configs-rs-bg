import {
  MODES, MAX_TASKS, SUCTION_LABELS, floorLabel, modeAvailable, mapIdentity, draftTarget,
  targetIsFresh, launchTasks, insertDraft, moveDraft, insertionIndex,
  fitMapRect, mapPoint, clampView, startPinch, updatePinch, zoneToMap, zoneToVacuum,
} from "./vacuum-control-model.js?v=20261205.1";
import {
  loadGeometry, roomPath, roomAtPoint, calibrationFromGeometry,
} from "./vacuum-map-geometry.js?v=20261205.1";
import "./vacuum-control-settings.js?v=20261205.1";

const VACUUM_STATES = {
  cleaning: "Убирает", docked: "На базе", idle: "Готов к уборке",
  paused: "Пауза", returning: "Возвращается на базу",
  error: "Требуется внимание", unavailable: "Нет связи", unknown: "Нет данных",
};
const QUEUE_STATES = {
  idle: "Нет активного плана", running: "Выполняется",
  dispatching: "Запускается", starting: "Ожидается начало уборки",
  awaiting_history: "Ожидается результат уборки",
  awaiting_ready: "Пылесос готовится к следующему шагу",
  waiting_for_history: "Ожидается результат уборки",
  halted: "План приостановлен", paused: "План приостановлен",
  cancelled: "План отменён", completed: "План выполнен",
  rejected: "План не запущен", unconfirmed: "Результат не подтверждён",
};
const TERMINAL_QUEUE_STATES = new Set(["halted", "cancelled", "completed", "rejected", "unconfirmed"]);
const SVG_NS = "http://www.w3.org/2000/svg";
let entrySequence = 0;

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function svgNode(tag, attributes = {}) {
  const element = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, String(value));
  return element;
}

function button(text, action, className = "") {
  const element = node("button", text, className);
  element.type = "button";
  element.addEventListener("click", action);
  return element;
}

function point(event) { return { x: event.clientX, y: event.clientY }; }
function closeEnough(a, b) { return Math.hypot(a.x - b.x, a.y - b.y) < 8; }

function newZoneId() {
  const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16));
  return "zone-" + Array.from(bytes, (value) => value.toString(16).padStart(2, "0")).join("");
}

export class VacuumControlCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._draft = [];
    this._zoneSequence = 0;
    this._robots = [];
    this._busy = false;
    this._pointers = new Map();
    this._view = { x: 0, y: 0, scale: 1 };
    this._contextRevision = 0;
  }

  static getStubConfig(hass) {
    const robots = hass?.states?.["sensor.vacuum_voice"]?.attributes?.robots;
    const entity = (Array.isArray(robots) ? robots : [])
      .find((robot) => /^vacuum\.[a-z0-9_]+$/.test(robot?.entity_id))?.entity_id;
    return { type: "custom:vacuum-control-card", ...(entity ? { entity } : {}) };
  }

  setConfig(config) {
    if (config.entity && !/^(vacuum|sensor)\.[a-z0-9_]+$/.test(config.entity)) {
      throw new Error("Укажите entity пылесоса.");
    }
    if (config.robot_entity_id && !/^vacuum\.[a-z0-9_]+$/.test(config.robot_entity_id)) {
      throw new Error("robot_entity_id должен указывать на пылесос.");
    }
    const catalog = config.catalog_entity ??
      (config.entity?.startsWith("sensor.") ? config.entity : "sensor.vacuum_voice");
    if (!/^sensor\.[a-z0-9_]+$/.test(catalog)) throw new Error("Укажите датчик каталога уборки.");
    this._config = { ...config, catalog_entity: catalog };
    this._selected = config.entity?.startsWith("vacuum.") ? config.entity : config.robot_entity_id;
    this._ensureDOM();
    this._update();
  }

  set hass(value) { this._hass = value; this._update(); }

  connectedCallback() {
    this._ensureDOM();
    this._update();
  }

  disconnectedCallback() {
    this._close();
    this._resizeObserver?.disconnect();
    this._resizeObserver = undefined;
  }

  getCardSize() { return 1; }
  getGridOptions() { return { columns: 6, rows: "auto", min_columns: 3 }; }

  _ensureDOM() {
    if (this._els) return;
    this.shadowRoot.innerHTML = [
      "<style>",
      ":host{display:block;min-width:0;color:var(--primary-text-color,#19232f);font-family:inherit}",
      "*{box-sizing:border-box} [hidden]{display:none!important}",
      "ha-card{display:block;overflow:hidden;border-radius:16px}",
      "button,select{font:inherit;color:inherit}button{cursor:pointer}",
      "button:disabled,select:disabled{opacity:.45;cursor:default}",
      "button:focus-visible,select:focus-visible,[tabindex]:focus-visible{outline:3px solid var(--primary-color,#168c9e);outline-offset:2px}",
      ".compact{border:0;background:var(--card-background-color,#fff);color:inherit;display:flex;align-items:center;gap:12px;text-align:left;padding:14px 16px;width:100%;min-height:80px}",
      ".vacuum-icon{display:grid;place-items:center;width:44px;height:44px;flex:none;border-radius:14px;background:var(--secondary-background-color,#eef5f6);color:var(--primary-color,#168c9e)}",
      ".compact-copy{flex:1;min-width:0}.compact-name{display:block;font-size:1rem;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
      ".compact-state{display:block;font-size:.82rem;margin-top:4px;color:var(--secondary-text-color,#657280);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
      ".chevron{font-size:1.6rem;color:var(--secondary-text-color,#657280)}",
      "dialog{padding:0;border:1px solid var(--divider-color,#dce4e7);border-radius:22px;color:inherit;background:var(--card-background-color,#fff);width:min(820px,calc(100vw - 16px));max-width:calc(100vw - 16px);max-height:calc(100dvh - 16px);margin:auto;overflow:hidden;box-shadow:0 16px 80px #0005}",
      "dialog::backdrop{background:#10212b88;backdrop-filter:blur(3px)}",
      ".shell{display:flex;flex-direction:column;max-height:calc(100dvh - 18px);min-width:0}",
      ".popup-head{display:flex;gap:12px;align-items:center;padding:16px 18px 10px;flex:none}",
      ".popup-title{flex:1;min-width:0}.popup-title h2{font-size:1.15rem;line-height:1.25;margin:0;overflow-wrap:anywhere}",
      ".subtle{font-size:.8rem;color:var(--secondary-text-color,#657280);line-height:1.4;margin:4px 0 0}",
      ".icon-button{width:42px;min-width:42px;height:42px;padding:8px;border:0;border-radius:12px;background:var(--secondary-background-color,#eff3f5);font-size:1.2rem}",
      ".workspace{overflow:auto;overscroll-behavior:contain;padding:0 16px 12px;min-height:0;min-width:0}",
      ".map-column,.plan-column{min-width:0}.map-top{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:4px 0 8px}",
      ".floor{font-size:.86rem;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
      "select{max-width:100%;border:1px solid var(--divider-color,#dce4e7);border-radius:10px;background:var(--card-background-color,#fff);padding:8px;min-height:40px}",
      ".map-actions{display:flex;gap:6px;flex:none}.small-button{min-height:38px;padding:7px 10px;border:1px solid var(--divider-color,#dce4e7);background:var(--card-background-color,#fff);border-radius:10px;font-size:.82rem}",
      ".map-frame{position:relative;overflow:hidden;border-radius:16px;background:var(--secondary-background-color,#eef3f5);height:clamp(230px,37dvh,350px);min-width:0}",
      "#map-svg{display:block;width:100%;height:100%;touch-action:none;user-select:none;-webkit-user-select:none}",
      ".map-floor{fill:var(--card-background-color,#fff)}.map-wall{fill:var(--secondary-text-color,#657280);opacity:.3}",
      ".room-shape{fill:#64a9b522;stroke:#6c929b;stroke-width:1;vector-effect:non-scaling-stroke;cursor:pointer;transition:fill .12s}",
      ".room-shape[data-selected=true]{fill:#168c9e66;stroke:var(--primary-color,#168c9e);stroke-width:2}",
      ".map-label{font-weight:550;fill:var(--primary-text-color,#19232f);paint-order:stroke;stroke:var(--card-background-color,#fff);stroke-width:2px;vector-effect:non-scaling-stroke;stroke-linejoin:round;pointer-events:none;text-anchor:middle;dominant-baseline:middle}",
      ".zone-shape{fill:#e7a43430;stroke:#d28a0c;stroke-width:2;stroke-dasharray:5 3;vector-effect:non-scaling-stroke;cursor:move}",
      ".active-zone-shape{fill:#168c9e1a;stroke:var(--primary-color,#168c9e);stroke-width:2;stroke-dasharray:3 3;vector-effect:non-scaling-stroke;pointer-events:none}",
      ".zone-handle{fill:var(--card-background-color,#fff);stroke:#c47f0b;stroke-width:2;vector-effect:non-scaling-stroke;cursor:nwse-resize}",
      ".zone-label{fill:var(--primary-text-color,#19232f);font-weight:600;pointer-events:none;paint-order:stroke;stroke:var(--card-background-color,#fff);stroke-width:3px;text-anchor:middle}",
      ".map-note{position:absolute;inset:0;display:flex;flex-direction:column;gap:12px;align-items:center;justify-content:center;padding:24px;text-align:center;font-size:.88rem;line-height:1.5}",
      ".gesture-hint{font-size:.74rem;color:var(--secondary-text-color,#657280);margin:7px 1px 12px;line-height:1.35}",
      ".plan-head{display:flex;align-items:center;gap:8px;margin:3px 0 7px}.plan-head h3{font-size:.95rem;margin:0;flex:1}.count{font-size:.75rem;font-weight:400;color:var(--secondary-text-color,#657280)}",
      ".text-button{border:0;background:none;padding:6px 0;font-size:.79rem;color:var(--secondary-text-color,#657280)}",
      ".draft{list-style:none;margin:0;padding:0;min-height:58px;border-radius:12px;position:relative}",
      ".draft:empty{border:1px dashed var(--divider-color,#ccd9df)}",
      ".step{display:flex;align-items:center;gap:8px;min-height:52px;margin:3px 0;padding:5px 4px;border:2px solid transparent;border-radius:11px;background:var(--secondary-background-color,#f1f5f6);position:relative}",
      ".step[data-dragging=true]{opacity:.45}.step[data-drop-before=true]{border-top-color:var(--primary-color,#168c9e)}",
      ".draft[data-drop-end=true]{border-bottom:3px solid var(--primary-color,#168c9e)}",
      ".handle{touch-action:none;user-select:none;cursor:grab;border:0;background:none;color:var(--secondary-text-color,#657280);padding:6px 5px;min-height:38px;font-size:1.1rem;flex:none}",
      ".number{width:22px;height:22px;border-radius:50%;background:var(--card-background-color,#fff);font-size:.75rem;display:grid;place-items:center;flex:none}",
      ".step-copy{flex:1;min-width:0;font-size:.88rem;overflow-wrap:anywhere}.step-sub{font-size:.72rem;color:var(--secondary-text-color,#657280);margin-top:2px}.stale{color:var(--error-color,#b00020)}",
      ".remove{border:0;background:none;min-width:38px;min-height:38px;color:var(--secondary-text-color,#657280);font-size:1.2rem}",
      ".empty-plan{font-size:.82rem;line-height:1.45;color:var(--secondary-text-color,#657280);margin:8px 0}",
      ".message{font-size:.82rem;line-height:1.45;padding:10px 12px;border-radius:10px;margin:10px 0 0;background:var(--secondary-background-color,#f1f5f6);overflow-wrap:anywhere}.message[data-error=true]{color:var(--error-color,#b00020)}",
      ".active{margin-top:12px;border-top:1px solid var(--divider-color,#dce4e7);padding-top:10px;font-size:.82rem}.active summary{cursor:pointer;font-weight:550}.active ol{padding-left:24px;line-height:1.6}",
      ".footer{flex:none;position:sticky;bottom:0;border-top:1px solid var(--divider-color,#dce4e7);background:var(--card-background-color,#fff);padding:12px 16px max(12px,env(safe-area-inset-bottom));min-width:0}",
      ".power{display:flex;align-items:center;gap:10px;font-size:.82rem;margin-bottom:9px}.power label{flex:1}.power select{width:62%;min-width:0}",
      ".launches{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:8px}.launch{display:flex;justify-content:center;align-items:center;gap:7px;min-height:46px;border-radius:12px;padding:10px 6px;border:1px solid var(--primary-color,#168c9e);font-weight:600;font-size:.88rem;background:var(--card-background-color,#fff);color:var(--primary-color,#168c9e)}",
      ".launch.wet{background:var(--primary-color,#168c9e);color:var(--text-primary-color,#fff)}.mode-note{font-size:.74rem;line-height:1.35;color:var(--secondary-text-color,#657280);margin:7px 0 0}",
      ".wet-requirement{display:flex;align-items:center;gap:12px;padding:10px 12px;margin:0 0 10px;border:1px solid var(--divider-color,#b8d9df);border-radius:14px;background:color-mix(in srgb,var(--primary-color,#168c9e) 12%,var(--card-background-color,#fff));grid-column:1/-1}.wet-requirement svg{width:90px;height:60px;flex:none}.wet-requirement p{font-size:.8rem;line-height:1.4;margin:0}.wet-requirement small{display:block;font-size:.73rem;color:var(--secondary-text-color,#657280);margin-top:3px}",
      ".drag-label{position:fixed;z-index:10;pointer-events:none;padding:9px 13px;border-radius:12px;background:var(--primary-color,#168c9e);color:white;font-size:.85rem;box-shadow:0 6px 20px #0003;max-width:200px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}",
      "@media(min-width:700px){.workspace{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(230px,1fr);column-gap:18px}.map-frame{height:390px}.plan-column{padding-top:5px}.footer{display:grid;grid-template-columns:minmax(180px,.8fr) minmax(260px,1fr);gap:12px;align-items:center}.power{margin:0}.mode-note{grid-column:1/-1;margin:0}.message,.active{grid-column:1/-1}}",
      "@media(prefers-reduced-motion:reduce){.room-shape{transition:none}}",
      "</style>",
      '<ha-card><button class="compact" id="open" type="button" aria-haspopup="dialog">',
      '<span class="vacuum-icon"><ha-icon icon="mdi:robot-vacuum"></ha-icon></span>',
      '<span class="compact-copy"><span class="compact-name" id="card-title">Пылесос</span><span class="compact-state" id="card-state">Загрузка…</span></span>',
      '<span class="chevron" aria-hidden="true">›</span></button></ha-card>',
      '<dialog id="dialog" aria-labelledby="popup-title"><div class="shell">',
      '<header class="popup-head"><div class="popup-title"><h2 id="popup-title">Пылесос</h2><p class="subtle" id="device-state"></p></div>',
      '<button class="icon-button" id="settings" type="button" aria-label="Настройки пылесоса"><ha-icon icon="mdi:cog-outline"></ha-icon></button><button class="icon-button" id="close" type="button" aria-label="Закрыть">×</button></header>',
      '<div class="workspace" id="workspace">',
      '<section class="map-column" aria-label="Карта уборки"><div class="map-top">',
      '<span class="floor" id="floor"></span><select id="floor-select" aria-label="Карта и этаж" hidden></select>',
      '<div class="map-actions"><button class="small-button" id="reset-view" type="button" aria-label="Показать всю карту">⤢</button>',
      '<button class="small-button" id="add-zone" type="button">＋ Зона</button></div></div>',
      '<div class="map-frame" id="map-frame"><svg id="map-svg" xmlns="http://www.w3.org/2000/svg" role="group" aria-label="Нажмите комнату или перетащите её в порядок уборки">',
      '<g id="floor-layer"></g><g id="room-layer"></g><g id="label-layer"></g><g id="zone-layer"></g></svg>',
      '<div class="map-note" id="map-note"><span id="map-message">Карта загружается…</span><button id="retry-map" class="small-button" type="button" hidden>Повторить</button></div></div>',
      '<p class="gesture-hint">Касание — добавить комнату. Два пальца — масштаб и перемещение.</p></section>',
      '<section class="plan-column" aria-labelledby="plan-title"><div class="plan-head"><h3 id="plan-title">Порядок уборки <span class="count" id="count"></span></h3><button class="text-button" id="clear" type="button">Очистить</button></div>',
      '<ol class="draft" id="draft" aria-label="Порядок уборки"></ol><p class="empty-plan" id="draft-note">План пуст — будет убран весь текущий этаж. Добавьте комнаты касанием карты.</p></section>',
      '<div id="message" class="message" role="status" aria-live="polite" hidden></div>',
      '<details id="active-section" class="active" hidden><summary id="queue-state" aria-live="polite">Текущий план</summary><ol id="active"></ol>',
      '<button class="small-button" id="cancel" type="button"></button><p class="subtle" id="cancel-note"></p></details>',
      '</div>',
      '<footer class="footer"><div id="wet-requirement" class="wet-requirement" hidden><svg viewBox="0 0 108 70" role="img" aria-label="Пылесос и две съёмные моющие насадки"><defs><linearGradient id="robot-shade" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#fff"/><stop offset="1" stop-color="#dce8eb"/></linearGradient></defs><ellipse cx="31" cy="60" rx="25" ry="4" fill="#bcced5" opacity=".4"/><circle cx="31" cy="32" r="27" fill="url(#robot-shade)" stroke="#acbec6" stroke-width="1.5"/><path d="M8 37h46" fill="none" stroke="#a6bcc4" stroke-width="1.5"/><circle cx="31" cy="22" r="8" fill="#d7e4e8" stroke="#a2b9c2"/><circle cx="31" cy="22" r="4" fill="#f7fafb"/><rect x="27" y="8" width="8" height="3" rx="1.5" fill="#849ca6"/><path d="m49 51 10 7m-47-7-9 7" stroke="#a9bec7" stroke-width="2" stroke-linecap="round"/><g fill="#bee4e8" stroke="#65a6b1" stroke-width="1.5"><circle cx="79" cy="22" r="13"/><circle cx="89" cy="51" r="13"/></g><g fill="none" stroke="#8abcc5" stroke-width="1" stroke-dasharray="2 2"><circle cx="79" cy="22" r="8"/><circle cx="89" cy="51" r="8"/></g></svg><p>Для влажной уборки установите моющие насадки<small>Сейчас доступна сухая уборка.</small></p></div><div class="power"><label for="suction">Мощность</label><select id="suction"></select></div>',
      '<div class="launches"><button class="launch" id="dry" type="button"><ha-icon icon="mdi:vacuum-outline"></ha-icon>Сухая</button>',
      '<button class="launch wet" id="wet" type="button"><ha-icon icon="mdi:water-outline"></ha-icon>Влажная</button></div><p id="mode-note" class="mode-note" hidden></p></footer>',
      '<div id="drag-label" class="drag-label" hidden></div></div></dialog><vacuum-control-settings id="settings-panel"></vacuum-control-settings>',
    ].join("");
    this._els = Object.fromEntries([...this.shadowRoot.querySelectorAll("[id]")]
      .map((element) => [element.id, element]));
    this._els.open.addEventListener("click", () => this._open());
    this._els.close.addEventListener("click", () => this._close());
    this._els.settings.addEventListener("click", () => this._els["settings-panel"].open(this._robot(), this._hass));
    this._els.dialog.addEventListener("cancel", (event) => { event.preventDefault(); this._close(); });
    this._els.dialog.addEventListener("click", (event) => {
      if (event.target === this._els.dialog) {
        const rect = this._els.dialog.getBoundingClientRect();
        if (event.clientX < rect.left || event.clientX > rect.right ||
            event.clientY < rect.top || event.clientY > rect.bottom) this._close();
      }
    });
    this._els.dry.addEventListener("click", () => this._submit("vacuum_only"));
    this._els.wet.addEventListener("click", () => this._submit("vacuum_and_mop"));
    this._els.clear.addEventListener("click", () => this._clearDraft());
    this._els.cancel.addEventListener("click", () => this._cancel());
    this._els.suction.addEventListener("change", () => { this._suction = this._els.suction.value; });
    this._els["add-zone"].addEventListener("click", () => this._addZone());
    this._els["reset-view"].addEventListener("click", () => {
      this._cancelGestures();
      this._view = { x: 0, y: 0, scale: 1 }; this._applyView();
    });
    this._els["retry-map"].addEventListener("click", () => {
      this._geometryKey = undefined; this._loadMap();
    });
    this._els["map-svg"].addEventListener("pointerdown", (event) => this._mapDown(event));
    this._els["map-svg"].addEventListener("pointermove", (event) => this._mapMove(event));
    this._els["map-svg"].addEventListener("pointerup", (event) => this._mapUp(event));
    this._els["map-svg"].addEventListener("pointercancel", (event) => this._mapUp(event, true));
    this._els["map-svg"].addEventListener("lostpointercapture", (event) => {
      if (this._pointers.has(event.pointerId)) this._mapUp(event, true);
    });
    this._els["map-svg"].addEventListener("wheel", (event) => this._wheel(event), { passive: false });
  }

  _robot() { return this._robots.find((robot) => robot.entity_id === this._selected); }
  _hasService(service) { return Boolean(this._hass?.services?.vacuum_voice?.[service]); }

  _update() {
    if (!this._els || !this._hass || !this._config) return;
    this._sensor = this._hass.states[this._config.catalog_entity];
    const available = this._sensor && !["unavailable", "unknown"].includes(this._sensor.state);
    this._robots = available && Array.isArray(this._sensor.attributes.robots)
      ? this._sensor.attributes.robots : [];
    // Legacy single-robot cards bind once. A later catalog update cannot switch the robot.
    if (!this._selected && this._robots.length === 1) this._selected = this._robots[0].entity_id;
    this._syncContext();
    this._updateSummary();
    this._els["settings-panel"].update(this._robot(), this._hass);
    if (!this._opened) return;
    this._updateFloor();
    this._updatePower();
    const names = JSON.stringify(this._robot()?.rooms?.map((room) => [room.id, room.name]));
    if (names !== this._roomNamesSignature) {
      this._roomNamesSignature = names;
      if (this._geometry) this._renderMap();
    }
    this._updateDraft();
    this._updateActiveQueue();
    this._updateButtons();
    this._loadMap();
  }

  _syncContext() {
    const robot = this._robot();
    const signature = JSON.stringify([
      robot?.entity_id, mapIdentity(robot), robot?.modes, robot?.suction_levels,
      (robot?.rooms ?? []).map((room) => [room.id, room.area_id, room.floor_id]),
      robot?.source_map_id, robot?.map_data_url,
    ]);
    if (signature !== this._contextSignature) {
      this._contextSignature = signature;
      this._contextRevision += 1;
    }
    const geometryKey = JSON.stringify([robot?.entity_id, mapIdentity(robot), robot?.map_data_url]);
    if (this._mapContext !== geometryKey) {
      this._mapContext = geometryKey;
      this._geometryKey = undefined;
      this._geometry = undefined;
      this._calibration = undefined;
      this._view = { x: 0, y: 0, scale: 1 };
      this._cancelGestures();
      this._clearMap();
    }
    return this._contextRevision;
  }

  _stateText() {
    const robot = this._robot();
    const state = this._hass?.states[robot?.entity_id ?? this._selected];
    let text = VACUUM_STATES[state?.state] ?? (robot ? "Подключён" : "Нет данных");
    const battery = state?.attributes?.battery_level;
    if (Number.isFinite(battery)) text += " · " + battery + "%";
    return text;
  }

  _updateSummary() {
    const robot = this._robot();
    const entity = this._hass?.states[this._selected];
    const title = this._config.title || robot?.name || entity?.attributes?.friendly_name || "Пылесос";
    this._els["card-title"].textContent = title;
    this._els["popup-title"].textContent = title;
    const floor = floorLabel(robot?.floor) || robot?.map_name;
    const summary = robot ? this._stateText() + (floor ? " · " + floor : "") :
      (this._selected ? "Ожидается каталог уборки" : "Укажите пылесос в настройках карточки");
    const { status, owner } = this._queueSnapshot();
    const showResult = Boolean(this._selected) && owner === this._selected &&
      ["halted", "unconfirmed", "cancelled"].includes(status);
    const text = showResult ? QUEUE_STATES[status] + " · " + summary : summary;
    this._els["card-state"].textContent = text;
    this._els["device-state"].textContent = this._stateText();
    this._els.open.setAttribute("aria-label", title + ". " + text + ". Открыть карту уборки");
  }

  _open() {
    if (this._opened) return;
    this._opened = true;
    this._els.dialog.showModal();
    this._update();
    this._applyView();
    this._els.close.focus();
    if (globalThis.ResizeObserver) {
      this._resizeObserver = new ResizeObserver(() => this._applyView());
      this._resizeObserver.observe(this._els["map-frame"]);
    }
  }

  _close() {
    this._opened = false;
    this._cancelGestures();
    this._resizeObserver?.disconnect();
    this._resizeObserver = undefined;
    this._els?.["settings-panel"]?.close();
    if (this._els?.dialog.open) this._els.dialog.close();
  }

  _updateFloor() {
    const robot = this._robot();
    const maps = robot?.maps ?? [];
    const selected = maps.find((map) => map.selected);
    this._els.floor.textContent = floorLabel(robot?.floor || selected?.floor) || robot?.map_name || "Текущая карта";
    const hasOptions = maps.length > 1;
    this._els.floor.hidden = hasOptions;
    this._els["floor-select"].hidden = !hasOptions;
    const signature = JSON.stringify(maps);
    if (signature === this._floorSignature) return;
    this._floorSignature = signature;
    this._els["floor-select"].replaceChildren(...maps.map((map) => {
      const option = node("option", floorLabel(map.floor) || map.name || "Карта");
      option.value = String(map.source_map_id);
      option.selected = Boolean(map.selected);
      // Viewing a map never physically switches the vacuum's active map.
      option.disabled = !map.selected;
      if (!map.selected) option.textContent += " · выберите в приложении";
      return option;
    }));
  }

  _updatePower() {
    const robot = this._robot();
    const levels = robot?.suction_levels ?? [];
    if (this._suction === undefined) {
      this._suction = levels.includes(robot?.suction_level) ? robot.suction_level : "";
    } else if (this._suction && !levels.includes(this._suction)) {
      this._suction = "";
    }
    const signature = JSON.stringify([levels, this._suction]);
    if (signature === this._powerSignature) return;
    this._powerSignature = signature;
    const options = [Object.assign(node("option", "Текущая"), { value: "" })];
    for (const level of levels) {
      const option = node("option", SUCTION_LABELS[level] ?? level);
      option.value = level; options.push(option);
    }
    this._els.suction.replaceChildren(...options);
    this._els.suction.value = this._suction;
  }

  _clearMap() {
    for (const id of ["floor-layer", "room-layer", "label-layer", "zone-layer"]) {
      this._els?.[id]?.replaceChildren();
    }
  }

  async _loadMap() {
    if (!this._opened) return;
    const robot = this._robot();
    const key = this._mapContext;
    if (this._geometryKey === key) return;
    this._geometryKey = key;
    this._clearMap();
    this._mapMessage(robot ? "Карта загружается…" : "Дождитесь подключения пылесоса.");
    if (!robot || !mapIdentity(robot)) return;
    try {
      const geometry = await loadGeometry(this._hass, robot);
      if (key !== this._mapContext) return;
      this._geometry = geometry;
      this._calibration = calibrationFromGeometry(geometry);
      this._renderMap();
      this._mapMessage("");
      this._updateButtons();
    } catch (error) {
      if (key !== this._mapContext) return;
      this._mapMessage(error.message || "Не удалось загрузить карту.", true);
      this._updateButtons();
    }
  }

  _mapMessage(text, retry = false) {
    this._els["map-note"].hidden = !text;
    this._els["map-message"].textContent = text;
    this._els["retry-map"].hidden = !retry;
  }

  _renderMap() {
    if (!this._geometry) return;
    const geometry = this._geometry;
    this._els["floor-layer"].replaceChildren(
      svgNode("path", { d: roomPath(geometry.floor_rings ?? []), class: "map-floor", "fill-rule": "evenodd" }),
      svgNode("path", { d: roomPath(geometry.wall_rings ?? []), class: "map-wall", "fill-rule": "evenodd" }),
    );
    const catalog = new Map((this._robot()?.rooms ?? []).map((room) => [Number(room.id), room]));
    const rooms = geometry.rooms.filter((room) => catalog.has(Number(room.segment_id)));
    this._els["room-layer"].replaceChildren(...rooms.map((room) => {
      const id = Number(room.segment_id);
      const path = svgNode("path", {
        d: roomPath(room), class: "room-shape", "fill-rule": "evenodd",
        "data-room-id": id, tabindex: "0", role: "button",
        "aria-label": "Добавить " + catalog.get(id).name + " в план",
      });
      const title = svgNode("title"); title.textContent = catalog.get(id).name;
      path.append(title);
      path.addEventListener("click", (event) => {
        // Pointer gestures already commit on release; assistive activation has no pointer sequence.
        if (event.detail === 0) this._addRoom(id);
      });
      path.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault(); this._addRoom(id);
        }
      });
      return path;
    }));
    this._applyView();
    this._renderSelection();
  }

  _applyView() {
    if (!this._geometry || !this._els) return;
    const { width, height } = this._geometry;
    const { x, y, scale } = this._view;
    this._els["map-svg"].setAttribute("viewBox", [x, y, width / scale, height / scale].join(" "));
    this._renderLabels();
    this._renderZones();
  }

  _renderLabels() {
    if (!this._geometry) return;
    const rect = this._els["map-svg"].getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const fit = fitMapRect(rect, this._geometry.width, this._geometry.height);
    const pixelScale = fit.width / this._geometry.width * this._view.scale;
    const metrics = { rect, fit, pixelScale, font: 12 / pixelScale };
    const catalog = new Map((this._robot()?.rooms ?? []).map((room) => [Number(room.id), room]));
    const placed = this._zoneLabelBounds(metrics);
    const labels = [];
    for (const room of this._geometry.rooms) {
      const name = catalog.get(Number(room.segment_id))?.name;
      const ordinal = this._roomDraftIndex(room.segment_id) + 1;
      const label = name && ordinal ? ordinal + " · " + name : name;
      const layout = this._roomLabelLayout(room, label, metrics);
      if (!layout || placed.some((other) => this._labelsOverlap(layout.bounds, other))) continue;
      placed.push(layout.bounds);
      labels.push(this._roomLabelNode(room, layout.lines, metrics.font));
    }
    this._els["label-layer"].replaceChildren(...labels);
  }

  _queuedZones() {
    const { queue, status } = this._queueSnapshot();
    if (TERMINAL_QUEUE_STATES.has(status)) return [];
    const robot = this._robot();
    return queue.filter((task) => task.target_type === "zone" &&
      typeof task.zone_id === "string" && /^[A-Za-z0-9_.:-]{1,128}$/.test(task.zone_id) &&
      typeof task.zone_name === "string" && task.zone_name.trim() &&
      targetIsFresh({ ...task, expected_map_id: task.map_id }, robot)).map((task) => ({
      id: task.zone_id, label: task.zone_name, readonly: true,
      task: { ...task, expected_map_id: task.map_id },
    }));
  }

  _visibleZones() {
    if (!this._calibration) return [];
    const draft = this._draft.filter((entry) => entry.task.target_type === "zone" &&
      targetIsFresh(entry.task, this._robot()));
    const queued = this._queuedZones().filter((active) => !draft.some((entry) =>
      String(entry.id) === active.id));
    return [...queued, ...draft];
  }

  _zoneLabelBounds({ rect, fit, pixelScale }) {
    return this._visibleZones().map((entry) => {
      const zone = this._zonePreview?.id === entry.id ? this._zonePreview.zone :
        zoneToMap(entry.task.zone[0], this._calibration);
      const x = ((zone[0] + zone[2]) / 2 - this._view.x) * pixelScale + fit.left - rect.left;
      const y = (zone[1] - this._view.y) * pixelScale + fit.top - rect.top + 15;
      return { left: x - 36, right: x + 36, top: y - 10, bottom: y + 10 };
    });
  }

  _labelsOverlap(bounds, other) {
    return bounds.left < other.right && bounds.right > other.left &&
      bounds.top < other.bottom && bounds.bottom > other.top;
  }

  _wrapRoomName(name) {
    const lines = [""];
    for (const word of name.split(/\s+/)) {
      const last = lines.length - 1;
      if (lines[last].length + word.length > 12 && lines.length < 2) lines.push(word);
      else lines[last] += (lines[last] ? " " : "") + word;
    }
    return lines.map((line) => line.length > 16 ? line.slice(0, 15) + "…" : line);
  }

  _roomLabelLayout(room, name, { rect, fit, pixelScale }) {
    if (!name || !room.label_point) return null;
    const [x, y] = room.label_point;
    const px = (x - this._view.x) * pixelScale + fit.left - rect.left;
    const py = (y - this._view.y) * pixelScale + fit.top - rect.top;
    if (px < 18 || px > rect.width - 18 || py < 12 || py > rect.height - 12) return null;
    const lines = this._wrapRoomName(name);
    const width = Math.max(...lines.map((line) => line.length)) * 6.5 + 8;
    const height = lines.length * 15 + 4;
    const bounds = { left: px - width / 2, right: px + width / 2, top: py - height / 2, bottom: py + height / 2 };
    return bounds.left < 2 || bounds.right > rect.width - 2 ? null : { lines, bounds };
  }

  _roomLabelNode(room, lines, font) {
    const [x, y] = room.label_point;
    const label = svgNode("text", {
      x, y, class: "map-label", "font-size": font, "data-room-id": room.segment_id,
    });
    lines.forEach((line, index) => {
      const span = svgNode("tspan", { x, dy: index ? font * 1.25 : -(lines.length - 1) * font * .625 });
      span.textContent = line;
      label.append(span);
    });
    return label;
  }

  _renderSelection() {
    for (const path of this._els["room-layer"].children) {
      const id = Number(path.dataset.roomId);
      const ordinal = this._roomDraftIndex(id) + 1;
      path.dataset.selected = String(ordinal > 0);
      path.dataset.order = ordinal ? String(ordinal) : "";
      path.setAttribute("aria-label", ordinal ? this._roomName(id) + ". Шаг " + ordinal +
        ". Перетащите для изменения порядка." : "Добавить " + this._roomName(id) + " в план");
    }
    this._renderLabels();
    this._renderZones();
  }

  _renderZones() {
    if (!this._geometry || !this._calibration) return;
    const rect = this._els["map-svg"].getBoundingClientRect();
    const fit = fitMapRect(rect, this._geometry.width, this._geometry.height);
    const pixelScale = fit.width / this._geometry.width * this._view.scale;
    if (!Number.isFinite(pixelScale) || pixelScale <= 0) return;
    const nodes = [];
    this._visibleZones().forEach((entry) => {
      const zone = this._zonePreview?.id === entry.id ? this._zonePreview.zone :
        zoneToMap(entry.task.zone[0], this._calibration);
      const [x0, y0, x1, y1] = zone;
      const ordinal = entry.readonly ? 0 : this._draft.findIndex((item) => item.id === entry.id) + 1;
      const group = svgNode("g");
      const controls = entry.readonly ? {
        class: "active-zone-shape", "data-active-zone-id": entry.id,
        role: "img", "aria-label": entry.label + ". В текущем плане.",
      } : {
        class: "zone-shape", "data-zone-id": entry.id,
        tabindex: "0", role: "button", "aria-pressed": this._activeZone === entry.id,
        "aria-label": entry.label + ". Шаг " + ordinal + ". Стрелки — перемещение, Shift и стрелки — размер.",
      };
      const shape = svgNode("rect", {
        x: x0, y: y0, width: x1 - x0, height: y1 - y0, ...controls,
      });
      if (!entry.readonly) {
        shape.addEventListener("click", (event) => {
          if (event.detail === 0) this._selectZone(entry.id);
        });
        shape.addEventListener("keydown", (event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault(); this._selectZone(entry.id);
          } else this._zoneKey(event, entry.id);
        });
      }
      group.append(shape);
      const label = svgNode("text", {
        x: (x0 + x1) / 2, y: y0 + 18 / pixelScale, class: "zone-label", "font-size": 11 / pixelScale,
        "data-zone-id": entry.id,
      });
      label.textContent = ordinal ? ordinal + " · " + entry.label : entry.label;
      group.append(label);
      if (!entry.readonly && this._activeZone === entry.id) {
        [[x0, y0], [x1, y0], [x1, y1], [x0, y1]].forEach(([x, y], corner) => {
          group.append(svgNode("circle", {
            cx: x, cy: y, r: 7 / pixelScale, class: "zone-handle",
            "data-zone-id": entry.id, "data-corner": corner,
          }));
        });
      }
      nodes.push(group);
    });
    this._els["zone-layer"].replaceChildren(...nodes);
  }

  _focusZone(entryId) {
    this._els["zone-layer"].querySelector('.zone-shape[data-zone-id="' + entryId + '"]')?.focus();
  }

  _selectZone(entryId) {
    if (this._busy) return;
    this._activeZone = entryId;
    this._renderZones();
    this._focusZone(entryId);
  }

  _zoneKey(event, entryId) {
    const direction = {
      ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1],
    }[event.key];
    if (!direction || this._busy || !this._geometry || !this._calibration) return;
    const entry = this._draft.find((item) => item.id === entryId);
    if (!entry || !targetIsFresh(entry.task, this._robot())) return;
    event.preventDefault();
    this._activeZone = entryId;
    const { width, height } = this._geometry;
    this._previewZone({
      id: entryId, startMap: [0, 0], corner: event.shiftKey ? 2 : undefined,
      zone: zoneToMap(entry.task.zone[0], this._calibration),
    }, [direction[0] * width * .02 / this._view.scale, direction[1] * height * .02 / this._view.scale]);
    this._commitZone(entryId);
    this._zonePreview = undefined;
    this._renderZones();
    this._focusZone(entryId);
  }

  _roomName(id) {
    return this._robot()?.rooms?.find((room) => Number(room.id) === Number(id))?.name ?? "Комната";
  }

  _roomDraftIndex(id) {
    return this._draft.findIndex((entry) => entry.task.target_type === "segments" &&
      targetIsFresh(entry.task, this._robot()) &&
      entry.task.segments.some((segment) => Number(segment) === Number(id)));
  }

  _addRoom(id, position) {
    if (this._busy) return;
    try {
      const from = this._roomDraftIndex(id);
      if (from >= 0) {
        if (position === undefined) return;
        this._draft = moveDraft(this._draft, from, position);
      } else {
        this._draft = insertDraft(this._draft, {
          id: ++entrySequence, label: this._roomName(id), task: draftTarget(this._robot(), "segments", id),
        }, position ?? this._draft.length);
      }
      this._afterDraftChange();
    } catch (error) { this._message(error.message, true); }
  }

  _addZone() {
    if (this._busy || !this._geometry || !this._calibration) return;
    try {
      const { width, height } = this._geometry;
      const w = width / this._view.scale * .28;
      const h = height / this._view.scale * .28;
      const x = Math.max(0, Math.min(width - w, this._view.x + width / this._view.scale / 2 - w / 2));
      const y = Math.max(0, Math.min(height - h, this._view.y + height / this._view.scale / 2 - h / 2));
      const zone = zoneToVacuum([x, y, x + w, y + h], this._calibration);
      const occupied = [...this._draft, ...this._queuedZones()];
      const names = new Set(occupied.map((entry) => entry.label));
      const ids = new Set(occupied.map((entry) => String(entry.id)));
      let zoneNumber = (this._zoneSequence ?? 0) + 1;
      while (names.has("Зона " + zoneNumber)) zoneNumber += 1;
      let id = newZoneId();
      while (ids.has(id)) id = newZoneId();
      const entry = {
        id,
        label: "Зона " + zoneNumber,
        task: draftTarget(this._robot(), "zone", zone),
      };
      this._draft = insertDraft(this._draft, entry);
      this._zoneSequence = zoneNumber;
      this._activeZone = entry.id;
      this._afterDraftChange();
      this._message("Перетащите зону или её углы. На клавиатуре: стрелки — перемещение, Shift и стрелки — размер.");
    } catch (error) { this._message(error.message, true); }
  }

  _afterDraftChange() {
    this._contextRevision += 1;
    this._updateDraft();
    this._renderSelection();
    this._updateButtons();
  }

  _updateDraft() {
    const robot = this._robot();
    const signature = JSON.stringify([this._draft, mapIdentity(robot), robot?.rooms]);
    if (signature !== this._draftSignature) {
      if (this._listDrag) this._cancelGestures();
      this._draftSignature = signature;
      this._els.draft.replaceChildren(...this._draft.map((entry, index) => this._draftRow(entry, index)));
    }
    this._els.count.textContent = this._draft.length ? this._draft.length + "/" + MAX_TASKS : "";
    this._els["draft-note"].textContent = this._draft.length
      ? "Перетащите шаг за ⋮⋮ или перенесите комнату с карты сразу на нужное место."
      : "План пуст — будет убран весь текущий этаж. Добавьте комнаты касанием карты.";
  }

  _draftRow(entry, index) {
    const row = node("li", undefined, "step");
    row.dataset.entryId = String(entry.id);
    const handle = button("⋮⋮", () => {}, "handle");
    handle.setAttribute("aria-label", "Переместить " + entry.label + ". Используйте стрелки вверх и вниз.");
    handle.addEventListener("pointerdown", (event) => this._listDown(event, entry.id, handle));
    handle.addEventListener("pointermove", (event) => this._listMove(event));
    handle.addEventListener("pointerup", (event) => this._listUp(event));
    handle.addEventListener("pointercancel", (event) => this._listUp(event, true));
    handle.addEventListener("keydown", (event) => {
      if (!["ArrowUp", "ArrowDown"].includes(event.key) || this._busy) return;
      event.preventDefault();
      const from = this._draft.findIndex((item) => item.id === entry.id);
      this._draft = moveDraft(this._draft, from, event.key === "ArrowUp" ? from - 1 : from + 2);
      this._afterDraftChange();
      this._els.draft.querySelector('[data-entry-id="' + entry.id + '"] .handle')?.focus();
    });
    handle.disabled = this._busy;
    const copy = node("div", undefined, "step-copy");
    copy.append(node("div", entry.task.target_type === "segments" ?
      this._roomName(entry.task.segments[0]) : entry.label));
    if (!targetIsFresh(entry.task, this._robot())) {
      copy.append(node("div", "Карта изменилась — удалите этот шаг", "step-sub stale"));
    }
    const remove = button("×", () => {
      if (this._busy) return;
      this._draft = this._draft.filter((item) => item.id !== entry.id);
      this._afterDraftChange();
    }, "remove");
    remove.setAttribute("aria-label", "Удалить " + entry.label);
    remove.disabled = this._busy;
    row.append(handle, node("span", String(index + 1), "number"), copy, remove);
    return row;
  }

  _clearDraft() {
    if (this._busy) return;
    this._cancelGestures();
    this._draft = [];
    this._activeZone = undefined;
    this._afterDraftChange();
    this._message("");
  }

  _updateButtons() {
    const robot = this._robot();
    const fresh = this._draft.every((entry) => targetIsFresh(entry.task, robot));
    const ready = this._hasService("start_queue") && Boolean(mapIdentity(robot)) && fresh;
    this._updateLaunchControls(robot, ready);
    this._els.clear.disabled = this._busy || !this._draft.length;
    this._els.suction.disabled = this._busy || !(robot?.suction_levels?.length);
    this._els["add-zone"].disabled = this._busy || !this._calibration || this._draft.length >= MAX_TASKS;
    this._els.cancel.disabled = this._busy || !this._hasService("cancel") || !this._displayedQueueId;
    for (const control of this._els.draft.querySelectorAll("button")) control.disabled = this._busy;
    for (const path of this._els["room-layer"].children) path.setAttribute("aria-disabled", String(this._busy));
  }

  _updateLaunchControls(robot, ready) {
    for (const [id, mode] of [["dry", "vacuum_only"], ["wet", "vacuum_and_mop"]]) {
      this._els[id].disabled = this._busy || !ready || !modeAvailable(robot, mode);
      this._els[id].title = this._draft.length ? "Убрать по порядку: " + this._draft.length : "Убрать весь текущий этаж";
    }
    const padsMissing = !modeAvailable(robot, "vacuum_and_mop") &&
      (robot?.mop_pad_installed === false || robot?.wet_unavailable_reason === "mop_pads_missing");
    this._els["wet-requirement"].hidden = !padsMissing;
    const missing = Object.keys(MODES).filter((mode) => !modeAvailable(robot, mode) &&
      !(mode === "vacuum_and_mop" && padsMissing));
    this._els["mode-note"].hidden = !missing.length;
    this._els["mode-note"].textContent = missing.length
      ? missing.map((mode) => MODES[mode]).join(", ") + " сейчас недоступна." : "";
  }

  async _call(service, data) {
    const result = await this._hass.callWS({
      type: "call_service", domain: "vacuum_voice", service,
      service_data: data, return_response: true,
    });
    const response = result?.response ?? result;
    if (!response || typeof response.ok !== "boolean") {
      throw new Error("Ответ не получен. Проверьте текущий план перед повторным запуском.");
    }
    return response;
  }

  async _submit(mode) {
    if (this._busy || !this._hasService("start_queue")) return;
    let tasks;
    try { tasks = launchTasks(this._robot(), mode, this._draft, this._suction); }
    catch (error) { this._message(error.message, true); return; }
    const revision = this._syncContext();
    const snapshot = JSON.stringify(tasks);
    this._busy = true;
    this._cancelGestures();
    this._updateButtons();
    this._message("Запускается уборка…");
    try {
      const preview = await this._call("start_queue", { tasks, dry_run: true });
      if (!preview.ok) { this._message(preview.message || "План не удалось проверить.", true); return; }
      if (revision !== this._syncContext() ||
          snapshot !== JSON.stringify(launchTasks(this._robot(), mode, this._draft, this._suction))) {
        throw new Error("Карта или возможности пылесоса изменились. Запустите план заново.");
      }
      const response = await this._call("start_queue", { tasks, dry_run: false });
      if (response.ok) {
        this._draft = [];
        this._activeZone = undefined;
        this._afterDraftChange();
      }
      this._message(response.message || (response.ok ? "План запущен." : "План не удалось запустить."), !response.ok);
    } catch (error) { this._message(error.message, true); }
    finally {
      this._busy = false;
      this._updateDraft();
      this._updateButtons();
    }
  }

  async _cancel() {
    if (this._busy || !this._selected || !this._displayedQueueId) return;
    const acceptedQueueId = this._displayedQueueId;
    this._busy = true; this._updateButtons();
    try {
      const response = await this._call("cancel", {
        robot_entity_id: this._selected, accepted_queue_id: acceptedQueueId,
      });
      this._message(response.message || "Оставшиеся шаги отменены.", !response.ok);
    } catch (error) { this._message(error.message, true); }
    finally { this._busy = false; this._updateButtons(); }
  }

  _message(text, error = false) {
    this._els.message.textContent = text;
    this._els.message.dataset.error = String(error);
    this._els.message.hidden = !text;
  }

  _queueSnapshot() {
    const attrs = this._sensor?.attributes ?? {};
    const queue = Array.isArray(attrs.queue) ? attrs.queue : [];
    const status = attrs.queue_status ?? "idle";
    if (Object.hasOwn(attrs, "queue_robot_entity_id")) this._lastQueueRobot = attrs.queue_robot_entity_id;
    else if (queue.length) this._lastQueueRobot = queue[0].robot_entity_id;
    else if (status === "idle") this._lastQueueRobot = undefined;
    return { attrs, queue, status, owner: this._lastQueueRobot };
  }

  _updateActiveQueue() {
    const { attrs, queue, status, owner } = this._queueSnapshot();
    const tasks = queue.filter((item) => item.robot_entity_id === this._selected);
    const ownsResult = Boolean(this._selected) && owner === this._selected && status !== "idle";
    const canCancel = tasks.length > 0 && !TERMINAL_QUEUE_STATES.has(status);
    this._displayedQueueId = canCancel && /^[a-f0-9]{32}$/.test(attrs.accepted_queue_id ?? "")
      ? attrs.accepted_queue_id : undefined;
    this._els["active-section"].hidden = !tasks.length && !ownsResult;
    this._els.cancel.hidden = !canCancel;
    this._els.cancel.textContent = "Отменить всю очередь";
    this._els["cancel-note"].hidden = !canCancel;
    this._els["cancel-note"].textContent =
      "Все оставшиеся шаги всех пылесосов будут отменены. Текущая уборка продолжится.";
    const waiting = canCancel && owner !== this._selected;
    this._els["queue-state"].textContent = waiting ? "Ожидает своей очереди" :
      attrs.queue_message || QUEUE_STATES[status] || "Текущий план";
    const signature = JSON.stringify([status, tasks]);
    if (signature === this._queueSignature) return;
    this._queueSignature = signature;
    this._els.active.replaceChildren(...tasks.map((task) => {
      const zoneName = task.target_type === "zone" && typeof task.zone_name === "string" ? task.zone_name : "";
      const label = zoneName || task.label || (task.target_type === "all" ? "Весь этаж" :
        task.target_type === "zone" ? "Зона" : (task.segments ?? []).map((id) => this._roomName(id)).join(", "));
      const row = node("li", label + " · " + (MODES[task.cleaning_mode] ?? ""));
      if (zoneName && task.zone_id) row.dataset.zoneId = task.zone_id;
      return row;
    }));
    this._renderLabels();
    this._renderZones();
  }


  _mapDown(event) {
    if (!this._geometry || event.button > 0) return;
    event.preventDefault();
    this._pointers.set(event.pointerId, point(event));
    this._els["map-svg"].setPointerCapture(event.pointerId);
    if (this._pointers.size >= 2) {
      this._zonePreview = undefined;
      this._hideDrag();
      this._gesture = {
        kind: "pinch",
        start: startPinch([...this._pointers.values()].slice(0, 2),
          this._els["map-svg"].getBoundingClientRect(), this._geometry, this._view),
      };
      this._renderZones();
      return;
    }
    const start = point(event);
    const startMap = mapPoint(start, this._els["map-svg"].getBoundingClientRect(), this._geometry, this._view);
    const zoneElement = event.target.closest?.("[data-zone-id]");
    if (zoneElement && !this._busy) {
      const entry = this._draft.find((item) => String(item.id) === zoneElement.dataset.zoneId);
      if (entry && targetIsFresh(entry.task, this._robot())) {
        const id = entry.id;
        this._activeZone = id;
        this._gesture = {
          kind: "zone", id, start, startMap,
          corner: zoneElement.dataset.corner === undefined ? undefined : Number(zoneElement.dataset.corner),
          zone: zoneToMap(entry.task.zone[0], this._calibration),
        };
        this._renderZones();
        return;
      }
    }
    const room = roomAtPoint(this._geometry, ...startMap);
    const id = Number(room?.segment_id);
    const selectable = !this._busy && this._robot()?.rooms?.some((entry) => Number(entry.id) === id);
    this._gesture = {
      kind: selectable ? "room" : "pan", roomId: selectable ? id : undefined,
      start, view: { ...this._view },
    };
  }

  _mapMove(event) {
    if (!this._pointers.has(event.pointerId) || !this._geometry) return;
    event.preventDefault();
    this._pointers.set(event.pointerId, point(event));
    const gesture = this._gesture;
    if (!gesture || gesture.kind === "suppressed") return;
    const rect = this._els["map-svg"].getBoundingClientRect();
    if (gesture.kind === "pinch") {
      if (this._pointers.size < 2) return;
      this._view = updatePinch(gesture.start, [...this._pointers.values()].slice(0, 2), rect, this._geometry);
      this._applyView();
      return;
    }
    if (gesture.kind === "room" && !closeEnough(gesture.start, point(event))) gesture.kind = "room-drag";
    if (gesture.kind === "room-drag") {
      this._showDrag(this._roomName(gesture.roomId), event);
      this._autoScroll(event.clientY);
      this._showDrop(this._dropIndex(event.clientX, event.clientY));
    } else if (gesture.kind === "pan") {
      const fit = fitMapRect(rect, this._geometry.width, this._geometry.height);
      this._view = clampView({
        ...gesture.view,
        x: gesture.view.x - (event.clientX - gesture.start.x) / fit.width *
          this._geometry.width / gesture.view.scale,
        y: gesture.view.y - (event.clientY - gesture.start.y) / fit.height *
          this._geometry.height / gesture.view.scale,
      }, this._geometry);
      this._applyView();
    } else if (gesture.kind === "zone") {
      this._previewZone(gesture, mapPoint(point(event), rect, this._geometry, this._view));
    }
  }

  _previewZone(gesture, current) {
    const dx = current[0] - gesture.startMap[0];
    const dy = current[1] - gesture.startMap[1];
    const { width, height } = this._geometry;
    let [x0, y0, x1, y1] = gesture.zone;
    if (gesture.corner === undefined) {
      const moveX = Math.max(-x0, Math.min(width - x1, dx));
      const moveY = Math.max(-y0, Math.min(height - y1, dy));
      x0 += moveX; x1 += moveX; y0 += moveY; y1 += moveY;
    } else {
      const minW = width * .025 / this._view.scale;
      const minH = height * .025 / this._view.scale;
      if ([0, 3].includes(gesture.corner)) x0 = Math.max(0, Math.min(x1 - minW, x0 + dx));
      else x1 = Math.min(width, Math.max(x0 + minW, x1 + dx));
      if ([0, 1].includes(gesture.corner)) y0 = Math.max(0, Math.min(y1 - minH, y0 + dy));
      else y1 = Math.min(height, Math.max(y0 + minH, y1 + dy));
    }
    this._zonePreview = { id: gesture.id, zone: [x0, y0, x1, y1] };
    this._renderLabels();
    this._renderZones();
  }

  _mapUp(event, cancelled = false) {
    if (!this._pointers.has(event.pointerId)) return;
    const gesture = this._gesture;
    this._pointers.delete(event.pointerId);
    if (gesture?.kind === "pinch" || gesture?.kind === "suppressed") this._finishPinch();
    else this._finishMapGesture(gesture, event, cancelled);
    if (this._els["map-svg"].hasPointerCapture?.(event.pointerId)) {
      this._els["map-svg"].releasePointerCapture(event.pointerId);
    }
  }

  _finishPinch() {
    if (this._pointers.size >= 2) {
      this._gesture = {
        kind: "pinch",
        start: startPinch([...this._pointers.values()].slice(0, 2),
          this._els["map-svg"].getBoundingClientRect(), this._geometry, this._view),
      };
      return;
    }
    this._gesture = this._pointers.size ? { kind: "suppressed" } : undefined;
  }

  _finishMapGesture(gesture, event, cancelled) {
    this._gesture = undefined;
    if (!cancelled && !this._busy) this._commitMapGesture(gesture, event);
    this._zonePreview = undefined;
    this._renderLabels();
    this._renderZones();
    this._hideDrag();
  }

  _commitMapGesture(gesture, event) {
    if (gesture?.kind === "room") this._addRoom(gesture.roomId);
    if (gesture?.kind === "room-drag") {
      const position = this._dropIndex(event.clientX, event.clientY);
      if (position !== null) this._addRoom(gesture.roomId, position);
    }
    if (gesture?.kind === "zone" && this._zonePreview) this._commitZone(gesture.id);
  }

  _commitZone(entryId) {
    try {
      const zone = zoneToVacuum(this._zonePreview.zone, this._calibration);
      this._draft = this._draft.map((entry) => entry.id === entryId ? {
        ...entry, task: { ...entry.task, zone: [zone] },
      } : entry);
      this._afterDraftChange();
    } catch (error) { this._message(error.message, true); }
  }

  _wheel(event) {
    if (!this._geometry) return;
    event.preventDefault();
    const rect = this._els["map-svg"].getBoundingClientRect();
    const anchor = mapPoint(point(event), rect, this._geometry, this._view);
    const fit = fitMapRect(rect, this._geometry.width, this._geometry.height);
    const scale = Math.max(1, Math.min(8, this._view.scale * Math.exp(-event.deltaY * .002)));
    this._view = clampView({
      scale,
      x: anchor[0] - (event.clientX - fit.left) / fit.width * this._geometry.width / scale,
      y: anchor[1] - (event.clientY - fit.top) / fit.height * this._geometry.height / scale,
    }, this._geometry);
    this._applyView();
  }

  _listDown(event, entryId, handle) {
    if (this._busy || event.button > 0) return;
    event.preventDefault();
    this._listDrag = { entryId, pointerId: event.pointerId, start: point(event), handle, active: false };
    handle.setPointerCapture(event.pointerId);
  }

  _listMove(event) {
    const drag = this._listDrag;
    if (!drag || event.pointerId !== drag.pointerId) return;
    event.preventDefault();
    if (!drag.active && closeEnough(drag.start, point(event))) return;
    drag.active = true;
    const entry = this._draft.find((item) => item.id === drag.entryId);
    if (!entry) return;
    this._showDrag(entry.label, event);
    this._autoScroll(event.clientY);
    this._showDrop(this._dropIndex(event.clientX, event.clientY));
    for (const row of this._els.draft.children) row.dataset.dragging = String(row.dataset.entryId === String(drag.entryId));
  }

  _listUp(event, cancelled = false) {
    const drag = this._listDrag;
    if (!drag || event.pointerId !== drag.pointerId) return;
    this._listDrag = undefined;
    if (!cancelled && drag.active && !this._busy) {
      const from = this._draft.findIndex((entry) => entry.id === drag.entryId);
      const position = this._dropIndex(event.clientX, event.clientY);
      if (position !== null) {
        this._draft = moveDraft(this._draft, from, position);
        this._afterDraftChange();
      }
    }
    if (drag.handle.hasPointerCapture?.(event.pointerId)) drag.handle.releasePointerCapture(event.pointerId);
    this._hideDrag();
  }

  _dropIndex(clientX, clientY) {
    const rect = this._els.draft.getBoundingClientRect();
    if (clientX < rect.left - 16 || clientX > rect.right + 16 ||
        clientY < rect.top - 20 || clientY > rect.bottom + 28) return null;
    return insertionIndex([...this._els.draft.children].map((row) => row.getBoundingClientRect()), clientY);
  }

  _showDrop(index) {
    [...this._els.draft.children].forEach((row, rowIndex) => {
      row.dataset.dropBefore = String(rowIndex === index);
    });
    this._els.draft.dataset.dropEnd = String(index === this._draft.length);
  }

  _showDrag(label, event) {
    const ghost = this._els["drag-label"];
    ghost.textContent = label;
    ghost.hidden = false;
    ghost.style.left = Math.max(8, Math.min(globalThis.innerWidth - 210, event.clientX - 30)) + "px";
    ghost.style.top = Math.max(8, event.clientY - 46) + "px";
  }

  _hideDrag() {
    if (!this._els) return;
    this._els["drag-label"].hidden = true;
    this._showDrop(null);
    for (const row of this._els.draft.children) row.dataset.dragging = "false";
  }

  _autoScroll(clientY) {
    const area = this._els.workspace;
    const rect = area.getBoundingClientRect();
    if (clientY > rect.bottom - 45) area.scrollTop += 12;
    if (clientY < rect.top + 45) area.scrollTop -= 12;
  }

  _cancelGestures() {
    const hadZonePreview = Boolean(this._zonePreview);
    const pointers = [...(this._pointers?.keys() ?? [])];
    this._pointers?.clear();
    this._gesture = undefined;
    this._zonePreview = undefined;
    if (hadZonePreview) {
      this._renderLabels();
      this._renderZones();
    }
    for (const pointerId of pointers) {
      if (this._els?.["map-svg"]?.hasPointerCapture?.(pointerId)) {
        this._els["map-svg"].releasePointerCapture(pointerId);
      }
    }
    const drag = this._listDrag;
    this._listDrag = undefined;
    if (drag?.handle.hasPointerCapture?.(drag.pointerId)) drag.handle.releasePointerCapture(drag.pointerId);
    this._hideDrag();
  }
}

if (!customElements.get("vacuum-control-card")) customElements.define("vacuum-control-card", VacuumControlCard);
window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === "vacuum-control-card")) {
  window.customCards.push({
    type: "vacuum-control-card", name: "Пылесос", preview: true,
    description: "Компактная карточка пылесоса с картой и порядком уборки.",
  });
}
