import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const root = new URL("../www/vacuum-control/", import.meta.url);
const source = await readFile(new URL("vacuum-control-model.js", root), "utf8");
const geometrySource = await readFile(new URL("vacuum-map-geometry.js", root), "utf8");
const settingsSource = await readFile(new URL("vacuum-control-settings.js", root), "utf8");
const asModule = (text) => "data:text/javascript;base64," + Buffer.from(text).toString("base64");
const model = await import(asModule(source));
const geometryModule = await import(asModule(geometrySource));
const robot = {
  entity_id: "vacuum.fixture", name: "Test fixture", map_id: "fixture:geometry_a",
  source_map_id: "1", map_data_url: "/api/camera_map_data_proxy/camera.fixture_map?saved=true&index=1",
  rooms: [{ id: 1, name: "Кухня", area_id: "kitchen" }, { id: 2, name: "Коридор", area_id: "corridor" }],
  modes: ["vacuum_only", "vacuum_and_mop"], suction_levels: ["quiet", "standard", "strong", "turbo"],
  suction_level: "standard", floor_id: "first", floor: "Первый этаж",
};
const mapData = {
  saved_map_id: 1, size: [-25, -25, 0, 0, 8, 6, 50, 0],
  data: {
    1: [0, 0, 4, 0, 1, 4, 0, 2, 2, 0, 3, 2, 0, 4, 2, 0, 5, 2],
    2: [4, 0, 4, 4, 1, 4, 2, 2, 6, 2, 3, 6, 2, 4, 6, 2, 5, 6],
  },
  segments: [[1, 50, 50], [2, 250, 150]],
};
const mask = new Uint8Array(8 * 6);
for (const [id, runs] of Object.entries(mapData.data)) {
  for (let index = 0; index < runs.length; index += 3) {
    const [x, y, count] = runs.slice(index, index + 3);
    for (let dx = 0; dx < count; dx += 1) mask[(x + dx) * 6 + y] = Number(id);
  }
}
robot.map_mask = { width: 8, height: 6, grid_size: 50, left: -25, top: -25,
  original_left: 0, original_top: 0, rotation: 0, sha256: geometryModule.maskSha256(mask) };
const geometry = geometryModule.geometryFromMapData(mapData, robot);

function entry(id, current = robot) {
  return { id, label: current.rooms.find((room) => room.id === id)?.name,
    task: model.draftTarget(current, "segments", id) };
}

test("numeric HA floor names are understandable without changing meaningful names", () => {
  for (const value of ["1", "2", "0", "-1", 1]) assert.equal(model.floorLabel(value), "Этаж " + value);
  assert.equal(model.floorLabel("Первый этаж"), "Первый этаж");
  assert.equal(model.floorLabel("Квартира 1"), "Квартира 1");
  assert.equal(model.floorLabel(null), "");
});

test("room taps keep exact click order and each room is a separate job", () => {
  const draft = [entry(2), entry(1)];
  const tasks = model.launchTasks(robot, "vacuum_and_mop", draft, "strong");
  assert.deepEqual(tasks.map((task) => task.segments), [[2], [1]]);
  assert.ok(tasks.every((task) => task.cleaning_mode === "vacuum_and_mop"));
  assert.ok(tasks.every((task) => task.suction_level === "strong"));
  assert.ok(tasks.every((task) => task.expected_map_id === robot.map_id));
  assert.ok(draft.every((item) => !Object.hasOwn(item.task, "cleaning_mode")));
});

test("empty launch is the complete current map in the chosen mode", () => {
  for (const mode of ["vacuum_only", "vacuum_and_mop"]) {
    assert.deepEqual(model.launchTasks(robot, mode, []), [{
      robot_entity_id: robot.entity_id, target_type: "all",
      expected_map_id: robot.map_id, cleaning_mode: mode,
    }]);
  }
  assert.throws(() => model.launchTasks({ ...robot, map_id: null }, "vacuum_only", []), /карты/);
});

test("zones and rooms remain distinct serial jobs in the mixed draft", () => {
  const zone = { id: 3, label: "Зона 3", task: model.draftTarget(robot, "zone", [300, 400, 100, 200]) };
  const tasks = model.launchTasks(robot, "vacuum_only", [entry(2), zone, entry(1)]);
  assert.deepEqual(tasks.map((task) => task.target_type), ["segments", "zone", "segments"]);
  assert.deepEqual(tasks[1].zone, [[100, 200, 300, 400]]);
});

test("mode capability and suction changes are validated at launch", () => {
  const dryOnly = { ...robot, modes: ["vacuum_only"], suction_levels: ["quiet"] };
  assert.equal(model.launchTasks(dryOnly, "vacuum_only", [entry(1)]).length, 1);
  assert.throws(() => model.launchTasks(dryOnly, "vacuum_and_mop", [entry(1)]), /недоступен/);
  assert.throws(() => model.launchTasks(dryOnly, "vacuum_only", [entry(1)], "turbo"), /мощность/);
  assert.throws(() => model.launchTasks(robot, "mopping", []), /недоступен/);
});

test("map changes, removed rooms and another robot cannot reuse a draft", () => {
  const target = entry(1).task;
  assert.equal(model.targetIsFresh(target, robot), true);
  for (const changed of [
    { ...robot, map_id: "changed" }, { ...robot, rooms: [] },
    { ...robot, entity_id: "vacuum.other" }, { ...robot, map_id: null },
  ]) {
    assert.equal(model.targetIsFresh(target, changed), false);
    assert.throws(() => model.launchTasks(changed, "vacuum_only", [{ task: target }]));
  }
});

test("unknown rooms, degenerate zones and oversize drafts fail without mutation", () => {
  assert.throws(() => model.draftTarget(robot, "segments", 99));
  for (const zone of [[0, 0, 0, 1], [0, 0, Infinity, 1], ["0", 0, 10, 10]]) {
    assert.throws(() => model.normalizeZone(zone));
  }
  const draft = Array.from({ length: 10 }, () => entry(1));
  assert.throws(() => model.insertDraft(draft, entry(2)), /не больше 10/);
  assert.equal(draft.length, 10);
});

test("map drag inserts at any gap and touch reorder uses the same gap convention", () => {
  const original = [entry(1), entry(2)];
  const inserted = model.insertDraft(original, { ...entry(1), id: 3 }, 1);
  assert.deepEqual(inserted.map((item) => item.id), [1, 3, 2]);
  assert.deepEqual(model.moveDraft(inserted, 0, 3).map((item) => item.id), [3, 2, 1]);
  assert.deepEqual(model.moveDraft(inserted, 2, 0).map((item) => item.id), [2, 1, 3]);
  assert.deepEqual(model.moveDraft(inserted, 1, 2).map((item) => item.id), [1, 3, 2]);
  assert.deepEqual(original.map((item) => item.id), [1, 2]);
  const rows = [{ top: 100, height: 50 }, { top: 153, height: 50 }];
  assert.equal(model.insertionIndex(rows, 110), 0);
  assert.equal(model.insertionIndex(rows, 140), 1);
  assert.equal(model.insertionIndex(rows, 190), 2);
});

test("pinch continuously changes scale and pans around the same map anchor", () => {
  const dimensions = { width: 1000, height: 600 };
  const rect = { left: 0, top: 0, width: 400, height: 300 };
  const initial = { x: 0, y: 0, scale: 1 };
  const start = model.startPinch([{ x: 100, y: 150 }, { x: 300, y: 150 }], rect, dimensions, initial);
  const first = model.updatePinch(start, [{ x: 90, y: 150 }, { x: 310, y: 150 }], rect, dimensions);
  const second = model.updatePinch(start, [{ x: 70, y: 160 }, { x: 350, y: 160 }], rect, dimensions);
  assert.equal(first.scale, 1.1);
  assert.equal(second.scale, 1.4);
  const anchor = model.mapPoint({ x: 210, y: 160 }, rect, dimensions, second);
  assert.ok(Math.abs(anchor[0] - start.anchor[0]) < 1e-8);
  assert.ok(Math.abs(anchor[1] - start.anchor[1]) < 1e-8);
});

test("two-finger translation works even without changing pinch distance", () => {
  const dimensions = { width: 1000, height: 600 };
  const rect = { left: 10, top: 20, width: 400, height: 300 };
  const initial = { x: 200, y: 100, scale: 2 };
  const start = model.startPinch([{ x: 110, y: 170 }, { x: 310, y: 170 }], rect, dimensions, initial);
  const moved = model.updatePinch(start, [{ x: 130, y: 190 }, { x: 330, y: 190 }], rect, dimensions);
  assert.equal(moved.scale, 2);
  assert.equal(moved.x, 175);
  assert.equal(moved.y, 75);
});

test("map coordinates account for letterboxing and zones round-trip through real calibration", () => {
  const rect = { left: 10, top: 20, width: 400, height: 400 };
  const dimensions = { width: 1000, height: 500 };
  assert.deepEqual(model.mapPoint({ x: 210, y: 220 }, rect, dimensions, { x: 0, y: 0, scale: 1 }), [500, 250]);
  const calibration = geometryModule.calibrationFromGeometry(geometry);
  const zone = [50, 50, 250, 200];
  assert.deepEqual(model.zoneToVacuum(model.zoneToMap(zone, calibration), calibration), zone);
});

async function loadClasses(instance = "") {
  const previous = ["HTMLElement", "customElements", "window"].map((key) =>
    [key, Object.getOwnPropertyDescriptor(globalThis, key)]);
  Object.assign(globalThis, {
    HTMLElement: class {},
    customElements: { get() {}, define() {} },
    window: { customCards: [] },
  });
  try {
    const settings = await import(asModule(settingsSource));
    const cardSource = (await readFile(new URL("vacuum-control-card.js", root), "utf8"))
      .replace(/from "\.\/vacuum-control-model\.js(?:\?[^"]*)?"/, "from " + JSON.stringify(asModule(source)))
      .replace(/from "\.\/vacuum-map-geometry\.js(?:\?[^"]*)?"/, "from " + JSON.stringify(asModule(geometrySource)))
      .replace(/import "\.\/vacuum-control-settings\.js(?:\?[^"]*)?";/, "");
    return { ...(await import(asModule(cardSource) + instance)), ...settings };
  } finally {
    for (const [key, descriptor] of previous) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor);
      else delete globalThis[key];
    }
  }
}
const { VacuumControlCard: Card, VacuumControlSettings: Settings, controlCommand, voicePackRequest, voicePackStatus } = await loadClasses();

function element() {
  return {
    disabled: false, hidden: false, textContent: "", dataset: {}, style: {}, children: [], attributes: {},
    setAttribute(key, value) { this.attributes[key] = value; },
    querySelectorAll() { return []; },
    querySelector() { return null; },
    replaceChildren(...children) { this.children = children; },
    getBoundingClientRect() { return { left: 0, top: 0, width: 400, height: 300, right: 400, bottom: 300 }; },
    setPointerCapture() {}, hasPointerCapture() { return false; }, releasePointerCapture() {},
  };
}

function controller() {
  const card = Object.create(Card.prototype);
  card._config = { entity: robot.entity_id, catalog_entity: "sensor.vacuum_voice" };
  card._robots = [structuredClone(robot)];
  card._selected = robot.entity_id;
  card._hass = {
    states: { [robot.entity_id]: { state: "docked", attributes: {} } },
    services: { vacuum_voice: { start_queue: {}, cancel: {} } },
  };
  card._draft = [entry(2), entry(1)];
  card._busy = false; card._contextRevision = 0;
  card._pointers = new Map(); card._view = { x: 0, y: 0, scale: 1 };
  card._els = Object.fromEntries([
    "dry", "wet", "clear", "cancel", "suction", "add-zone", "mode-note", "wet-requirement",
    "message", "draft", "floor-layer", "room-layer", "label-layer", "zone-layer", "drag-label",
    "map-svg", "map-note", "map-message", "retry-map", "workspace",
  ].map((id) => [id, element()]));
  card._updateDraft = () => {};
  card._renderSelection = () => {};
  card._renderZones = () => {};
  card._renderLabels = () => {};
  card._syncContext();
  return card;
}

test("compact and popup titles remain bound to the configured robot when catalog order changes", () => {
  const card = controller();
  const selected = { ...robot, name: "Колян" };
  card._robots = [{ ...robot, entity_id: "vacuum.other", name: "Другой пылесос" }, selected];
  for (const id of ["card-title", "popup-title", "card-state", "device-state", "open"]) card._els[id] = element();
  card._updateSummary();
  assert.equal(card._els["card-title"].textContent, "Колян");
  assert.equal(card._els["popup-title"].textContent, "Колян");
  assert.match(card._els.open.attributes["aria-label"], /^Колян\./);
  card._robots = [];
  card._hass.states[robot.entity_id].attributes.friendly_name = "Колян";
  card._updateSummary();
  assert.equal(card._els["popup-title"].textContent, "Колян");
  assert.equal(card._selected, robot.entity_id);
});

test("one Dry/Wet click validates and dispatches the exact same ordered plan", async () => {
  const card = controller();
  card._suction = "strong";
  const calls = [];
  card._call = async (service, data) => { calls.push({ service, data: structuredClone(data) }); return { ok: true }; };
  await card._submit("vacuum_and_mop");
  assert.equal(calls.length, 2);
  assert.equal(calls[0].service, "start_queue");
  assert.equal(calls[0].data.dry_run, true);
  assert.equal(calls[1].data.dry_run, false);
  assert.deepEqual(calls[0].data.tasks, calls[1].data.tasks);
  assert.deepEqual(calls[1].data.tasks.map((task) => task.segments), [[2], [1]]);
  assert.ok(calls[1].data.tasks.every((task) => task.suction_level === "strong"));
  assert.deepEqual(card._draft, []);
});

test("a rejected automatic preflight never dispatches and preserves the draft", async () => {
  const card = controller();
  const before = structuredClone(card._draft);
  const calls = [];
  card._call = async (_service, data) => { calls.push(data); return { ok: false, message: "Карта изменилась" }; };
  await card._submit("vacuum_only");
  assert.equal(calls.length, 1);
  assert.equal(calls[0].dry_run, true);
  assert.deepEqual(card._draft, before);
  assert.equal(card._els.message.dataset.error, "true");
});

test("capability removal and restoration during preflight cannot start a stale launch", async () => {
  const card = controller();
  let finish;
  const calls = [];
  card._call = (_service, data) => {
    calls.push(data); return new Promise((resolve) => { finish = resolve; });
  };
  const pending = card._submit("vacuum_and_mop");
  card._robots = [{ ...robot, modes: ["vacuum_only"] }]; card._syncContext();
  card._robots = [robot]; card._syncContext();
  finish({ ok: true });
  await pending;
  assert.equal(calls.length, 1);
  assert.equal(card._draft.length, 2);
  assert.match(card._els.message.textContent, /изменились/);
});

test("map refresh during preflight rejects the old whole-floor launch as well", async () => {
  const card = controller(); card._draft = [];
  let finish; const calls = [];
  card._call = (_service, data) => {
    calls.push(data); return new Promise((resolve) => { finish = resolve; });
  };
  const pending = card._submit("vacuum_only");
  card._robots = [{ ...robot, map_id: "new-map" }]; card._syncContext();
  finish({ ok: true }); await pending;
  assert.equal(calls.length, 1);
  assert.equal(calls[0].tasks[0].target_type, "all");
  assert.equal(calls[0].tasks[0].expected_map_id, robot.map_id);
});

test("duplicate launch clicks and edits are suppressed while validation is pending", async () => {
  const card = controller();
  let finish; let calls = 0;
  card._call = () => { calls += 1; return new Promise((resolve) => { finish = resolve; }); };
  const pending = card._submit("vacuum_only");
  await card._submit("vacuum_and_mop");
  card._addRoom(1); card._clearDraft();
  assert.equal(calls, 1);
  assert.equal(card._draft.length, 2);
  finish({ ok: false }); await pending;
  assert.equal(card._busy, false);
});

test("uncertain dispatch does not erase the draft or retry a physical launch", async () => {
  const card = controller();
  let calls = 0;
  card._call = async () => {
    calls += 1;
    if (calls === 1) return { ok: true };
    throw new Error("Ответ не получен. Проверьте текущий план.");
  };
  await card._submit("vacuum_only");
  assert.equal(calls, 2);
  assert.equal(card._draft.length, 2);
  assert.match(card._els.message.textContent, /Проверьте текущий план/);
});

test("missing pads leave Dry enabled and show the illustrated Wet explanation", () => {
  const card = controller();
  card._robots = [{ ...robot, modes: ["vacuum_only"], mop_pad_installed: false }];
  card._updateButtons();
  assert.equal(card._els.dry.disabled, false);
  assert.equal(card._els.wet.disabled, true);
  assert.equal(card._els["wet-requirement"].hidden, false);
  assert.equal(card._els["mode-note"].hidden, true);
  card._robots = [{ ...robot, modes: ["vacuum_only"], mop_pad_installed: null }];
  card._updateButtons();
  assert.equal(card._els["wet-requirement"].hidden, true);
  assert.match(card._els["mode-note"].textContent, /Влажная уборка/);
});

function mapController() {
  const card = controller();
  card._geometry = geometry;
  card._calibration = geometryModule.calibrationFromGeometry(geometry);
  card._draft = [];
  card._applyView = () => { card.viewUpdates = (card.viewUpdates ?? 0) + 1; };
  card._showDrag = () => {};
  card._autoScroll = () => {};
  card._showDrop = () => {};
  return card;
}
function event(id, x, y, target = {}) {
  return { pointerId: id, clientX: x, clientY: y, button: 0,
    preventDefault() {}, target: { closest() { return null; }, ...target } };
}
function clientForRoom(card, id) {
  const room = geometry.rooms.find((item) => item.segment_id === id);
  const rect = card._els["map-svg"].getBoundingClientRect();
  const fit = model.fitMapRect(rect, geometry.width, geometry.height);
  return {
    x: fit.left + room.label_point[0] / geometry.width * fit.width,
    y: fit.top + room.label_point[1] / geometry.height * fit.height,
  };
}

test("actual pointer tap appends the hit-tested room without a second button", () => {
  const card = mapController();
  const position = clientForRoom(card, 2);
  card._mapDown(event(1, position.x, position.y));
  card._mapUp(event(1, position.x, position.y));
  assert.equal(card._draft.length, 1);
  assert.deepEqual(card._draft[0].task.segments, [2]);
});

test("adding a second finger cancels pending room tap and continuously pans/zooms", () => {
  const card = mapController();
  const position = clientForRoom(card, 1);
  card._mapDown(event(1, position.x, position.y));
  card._mapDown(event(2, position.x + 70, position.y));
  card._mapMove(event(2, position.x + 80, position.y + 5));
  const first = card._view.scale;
  card._mapMove(event(2, position.x + 100, position.y + 10));
  assert.ok(card._view.scale > first);
  assert.ok(card.viewUpdates >= 2);
  card._mapUp(event(2, position.x + 100, position.y + 10));
  card._mapUp(event(1, position.x, position.y));
  assert.equal(card._draft.length, 0);
  assert.equal(card._pointers.size, 0);
});

test("selected room map drags match list reordering without adding cleaning jobs", () => {
  for (const [id, gap, expected] of [[1, 2, [2, 1]], [2, 0, [2, 1]], [1, 1, [1, 2]]]) {
    const card = mapController(); card._draft = [entry(1), entry(2)];
    const original = [...card._draft];
    const position = clientForRoom(card, id);
    card._dropIndex = () => gap;
    card._mapDown(event(1, position.x, position.y));
    card._mapMove(event(1, position.x + 30, position.y + 60));
    card._mapUp(event(1, position.x + 30, position.y + 60));
    const list = mapController(); list._draft = [...original]; list._dropIndex = () => gap;
    list._listDown(event(4, 200, 400), id, element());
    list._listMove(event(4, 200, 480)); list._listUp(event(4, 200, 480));
    assert.deepEqual(card._draft, list._draft);
    assert.deepEqual(card._draft.map((item) => item.task.segments[0]), expected);
    assert.ok(card._draft.every((item) => original.includes(item)), "Moving preserves entry identity and target");
    assert.deepEqual(model.launchTasks(robot, "vacuum_only", card._draft).map((task) => task.segments[0]), expected);
  }
});

test("new room drags insert at the requested gap and cancelled drags preserve the draft", () => {
  const card = mapController(); card._draft = [entry(2)];
  const position = clientForRoom(card, 1);
  card._dropIndex = () => 0;
  card._mapDown(event(1, position.x, position.y));
  card._mapMove(event(1, position.x + 30, position.y + 60));
  card._mapUp(event(1, position.x + 30, position.y + 60));
  assert.deepEqual(card._draft.map((item) => item.task.segments[0]), [1, 2]);
  const before = [...card._draft]; card._dropIndex = () => 2;
  card._mapDown(event(1, position.x, position.y));
  card._mapMove(event(1, position.x + 30, position.y + 60));
  card._mapUp(event(1, position.x + 30, position.y + 60), true);
  assert.deepEqual(card._draft, before);
});

test("repeated room taps keep one step and removal allows selecting that room again", () => {
  withDocument(() => {
    const card = mapController();
    const position = clientForRoom(card, 1);
    const tap = () => { card._mapDown(event(1, position.x, position.y)); card._mapUp(event(1, position.x, position.y)); };
    tap(); const selected = card._draft[0]; card._addRoom(2); tap();
    assert.deepEqual(card._draft.map((item) => item.task.segments[0]), [1, 2]);
    assert.equal(card._draft[0], selected);
    card._draftRow(selected, 0).children[3].listeners.click();
    assert.deepEqual(card._draft.map((item) => item.task.segments[0]), [2]);
    tap();
    assert.deepEqual(card._draft.map((item) => item.task.segments[0]), [2, 1]);
    assert.notEqual(card._draft[1].id, selected.id);
  });
});

test("selected rooms can be reordered when the draft already has ten steps", () => {
  const card = mapController(); card._draft = [entry(1), entry(2)];
  card._draft.push(...Array.from({ length: 8 }, (_, index) => ({
    id: "zone-cap-" + index, label: "Зона " + (index + 1),
    task: model.draftTarget(robot, "zone", [100, 100, 200, 200]),
  })));
  const selected = card._draft[0], position = clientForRoom(card, 1);
  card._dropIndex = () => 10;
  card._mapDown(event(1, position.x, position.y));
  card._mapMove(event(1, position.x + 30, position.y + 60));
  card._mapUp(event(1, position.x + 30, position.y + 60));
  assert.equal(card._draft.length, 10);
  assert.equal(card._draft.at(-1), selected);
  assert.equal(model.launchTasks(robot, "vacuum_only", card._draft).length, 10);
});

test("touch drag of a list handle changes order using stable entry identity", () => {
  const card = mapController(); card._draft = [entry(1), entry(2)];
  const handle = element();
  card._dropIndex = () => 2;
  card._listDown(event(4, 200, 400), 1, handle);
  card._listMove(event(4, 200, 480));
  card._listUp(event(4, 200, 480));
  assert.deepEqual(card._draft.map((item) => item.task.segments[0]), [2, 1]);
});

test("zone edits are local until release and second-finger pan discards uncommitted edits", () => {
  const card = mapController();
  card._addZone();
  assert.equal(card._draft.length, 1);
  const before = structuredClone(card._draft[0].task.zone);
  const zoneId = card._draft[0].id;
  const zoneTarget = { closest() { return { dataset: { zoneId: String(zoneId) } }; } };
  card._mapDown(event(1, 180, 140, zoneTarget));
  card._mapMove(event(1, 190, 145, zoneTarget));
  assert.ok(card._zonePreview);
  assert.deepEqual(card._draft[0].task.zone, before);
  card._mapDown(event(2, 260, 140));
  assert.equal(card._zonePreview, undefined);
  card._mapUp(event(2, 260, 140)); card._mapUp(event(1, 190, 145));
  assert.deepEqual(card._draft[0].task.zone, before);
});

test("registry-bound settings build only supported native commands", () => {
  assert.deepEqual(controlCommand({ entity_id: "switch.fixture_ai", kind: "switch" }, true), {
    domain: "switch", service: "turn_on", data: { entity_id: "switch.fixture_ai" },
  });
  assert.deepEqual(controlCommand({ entity_id: "select.fixture_mode", kind: "select", options: ["a", "b"] }, "b"), {
    domain: "select", service: "select_option", data: { entity_id: "select.fixture_mode", option: "b" },
  });
  assert.throws(() => controlCommand({ entity_id: "select.fixture_mode", kind: "select", options: ["a"] }, "unknown"));
  assert.throws(() => controlCommand({ entity_id: "vacuum.fixture", kind: "button" }));
  assert.throws(() => controlCommand({ entity_id: "number.fixture_volume", kind: "number", min: 0, max: 100 }, 101));
});

test("custom voice metadata validation rejects unsupported or incomplete packages", () => {
  const capability = { supported: true, service: "dreame_vacuum.vacuum_install_voice_pack" };
  const values = { url: "https://fixture.invalid/voice.pkg", checksum: "a".repeat(32), size: 100, language: "101" };
  assert.deepEqual(voicePackRequest(capability, values), values);
  assert.throws(() => voicePackRequest({ supported: false }, values));
  assert.throws(() => voicePackRequest(capability, { ...values, url: "javascript:alert(1)" }));
  assert.throws(() => voicePackRequest(capability, { ...values, checksum: "bad" }));
  assert.throws(() => voicePackRequest(capability, { ...values, size: -1 }));
});



function settingsController() {
  const panel = Object.create(Settings.prototype);
  panel._robot = { ...robot, voice_pack: {
    supported: true, service: "dreame_vacuum.vacuum_install_voice_pack",
    prepare_service: "vacuum_voice.prepare_voice_pack", max_size: 33554432,
  } };
  panel._els = Object.fromEntries([
    "pack-url", "pack-language", "prepare-voice", "install-voice",
    "prepared-package", "package-name", "package-hash", "message",
  ].map((id) => [id, element()]));
  panel._els["pack-url"].value = "https://fixture.invalid/voice.pkg";
  panel._els["pack-language"].value = "101";
  panel.calls = [];
  panel._hass = {
    user: { is_admin: true },
    callWS: async (message) => {
      panel.calls.push(message);
      return { response: { ok: true, status: "prepared", package: {
        url: message.service_data.url, lang_id: message.service_data.lang_id,
        filename: "voice.pkg", size: 100, md5: "a".repeat(32), compatibility: "unverified",
      } } };
    },
    callService: async (...args) => { panel.calls.push(args); },
  };
  return panel;
}

test("voice preparation remains available when actual mop pads are missing", () => {
  const panel = settingsController();
  panel._preparingVoice = false;
  panel._robot.mop_pad_installed = false;
  panel._robot.wet_unavailable_reason = "mop_pads_missing";
  panel._robot.modes = ["vacuum_only"];
  for (const id of ["voice-pack", "voice-current", "empty"]) panel._els[id] = element();
  panel._renderVoice(true);
  assert.equal(panel._els["voice-pack"].hidden, false);
  assert.equal(panel._els["prepare-voice"].disabled, false);
  assert.deepEqual(panel.calls, []);
});

test("voice preparation computes metadata without installing; installation needs a separate action", async () => {
  const panel = settingsController();
  await panel._prepareVoice();
  assert.equal(panel.calls.length, 1);
  assert.equal(panel.calls[0].service, "prepare_voice_pack");
  assert.deepEqual(panel.calls[0].service_data, {
    robot_entity_id: robot.entity_id, url: "https://fixture.invalid/voice.pkg", lang_id: "101",
  });
  assert.equal(panel._els["install-voice"].disabled, false);
  assert.equal(panel._els["prepared-package"].hidden, false);
  await panel._installVoice();
  assert.equal(panel.calls.length, 2);
  assert.deepEqual(panel.calls[1], ["dreame_vacuum", "vacuum_install_voice_pack", {
    entity_id: robot.entity_id, url: "https://fixture.invalid/voice.pkg",
    lang_id: "101", size: 100, md5: "a".repeat(32),
  }]);
  assert.equal(panel._preparedVoice, undefined);
  assert.equal(panel._els["install-voice"].disabled, true);
});

test("edited voice inputs or another robot cannot install an earlier prepared package", async () => {
  for (const change of [
    (panel) => { panel._els["pack-url"].value = "https://fixture.invalid/other.pkg"; },
    (panel) => { panel._els["pack-language"].value = "102"; },
    (panel) => { panel._robot = { ...panel._robot, entity_id: "vacuum.other" }; },
  ]) {
    const panel = settingsController();
    await panel._prepareVoice();
    change(panel);
    await panel._installVoice();
    assert.equal(panel.calls.length, 1);
    assert.equal(panel._els.message.dataset.error, "true");
  }
});

test("native select display follows HA translations while service values remain unchanged", () => {
  const panel = Object.create(Settings.prototype);
  const control = { entity_id: "select.fixture_suction", kind: "select", options: ["quiet", "standard"] };
  const state = { entity_id: control.entity_id, state: "standard", attributes: {} };
  panel._hass = { states: { [control.entity_id]: state } };
  assert.equal(panel._optionLabel(control, "standard"), "standard");
  panel._hass.formatEntityState = (entity, option) => {
    assert.equal(entity, state);
    return { quiet: "Тихая", standard: "Обычная" }[option];
  };
  const input = element();
  input.options = control.options.map((value) => ({ value, textContent: value }));
  panel._rows = new Map([[control.entity_id, { input, availability: element() }]]);
  panel._pending = new Set(); panel.shadowRoot = { activeElement: null };
  panel._updateControl(control);
  assert.deepEqual(input.options.map((option) => option.textContent), ["Тихая", "Обычная"]);
  assert.equal(input.value, "standard");
  assert.equal(controlCommand(control, input.value).data.option, "standard");
  panel._hass.formatEntityState = (_entity, option) => "Updated " + option;
  panel._updateControl(control);
  assert.equal(input.options[1].textContent, "Updated standard");
  assert.equal(input.value, "standard");
});

test("unknown button history remains usable while maintenance sensors stay read-only", () => {
  const panel = Object.create(Settings.prototype);
  const input = element(), availability = element();
  panel._rows = new Map([["button.fixture_reset", { input, availability }]]);
  panel._pending = new Set();
  panel._hass = { states: { "button.fixture_reset": { state: "unknown" } } };
  panel.shadowRoot = { activeElement: null };
  panel._updateControl({ entity_id: "button.fixture_reset", kind: "button", available: true });
  assert.equal(input.disabled, false);
  assert.throws(() => controlCommand({ entity_id: "sensor.fixture_filter", kind: "sensor" }, "0"));
  assert.deepEqual(controlCommand({ entity_id: "time.fixture_dnd", kind: "time" }, "22:30"), {
    domain: "time", service: "set_value", data: { entity_id: "time.fixture_dnd", time: "22:30" },
  });
  assert.throws(() => controlCommand({ entity_id: "number.fixture_volume", kind: "number", min: 0, max: 100 }, ""));
});


test("voice status distinguishes a reported language from an opaque installed packet id", () => {
  assert.equal(voicePackStatus({ current_language: "Русский" }), "Текущий язык: Русский");
  assert.equal(voicePackStatus({ current_packet_id: "EN", current_language: null }), "Установлен пакет EN");
  assert.equal(voicePackStatus({}), "Текущий язык не передан пылесосом.");
});


test("focused switches follow external HA state without waiting for blur", () => {
  const panel = Object.create(Settings.prototype);
  const control = { entity_id: "switch.fixture_child_lock", kind: "switch", available: true };
  const input = element();
  panel._rows = new Map([[control.entity_id, { input, availability: element() }]]);
  panel._pending = new Set(); panel.shadowRoot = { activeElement: null };
  panel._hass = { states: { [control.entity_id]: { state: "on" } } };
  panel._updateControl(control);
  assert.equal(input.checked, true);
  panel.shadowRoot.activeElement = input;
  panel._hass.states[control.entity_id].state = "off";
  panel._updateControl(control);
  assert.equal(input.checked, false);
});

test("focused value edits stay intact until blur reconciles the latest HA value", () => {
  const panel = Object.create(Settings.prototype);
  const control = { entity_id: "number.fixture_volume", kind: "number", available: true };
  const input = element(); input.value = "25";
  panel._rows = new Map([[control.entity_id, { input, availability: element() }]]);
  panel._pending = new Set(); panel.shadowRoot = { activeElement: input };
  panel._hass = { states: { [control.entity_id]: { state: "75" } } };
  panel._updateControl(control);
  assert.equal(input.value, "25");
  panel._updateControl(control, false);
  assert.equal(input.value, "75");
});

function withDocument(action) {
  const previous = Object.getOwnPropertyDescriptor(globalThis, "document");
  const createElement = () => ({
    ...element(), listeners: {},
    append(...children) { this.children.push(...children); },
    addEventListener(type, listener) { this.listeners[type] = listener; },
  });
  globalThis.document = { createElement, createElementNS: createElement };
  try { return action(); }
  finally {
    if (previous) Object.defineProperty(globalThis, "document", previous);
    else delete globalThis.document;
  }
}

test("lost suction capabilities fall back to current power without blocking either launch", () => {
  withDocument(() => {
    const card = controller();
    card._suction = "standard";
    card._updatePower();
    assert.equal(card._suction, "standard");
    card._robots[0].suction_levels = [];
    card._updatePower();
    card._updateButtons();
    assert.equal(card._suction, "");
    assert.equal(card._els.suction.value, "");
    assert.equal(card._els.suction.disabled, true);
    for (const mode of ["vacuum_only", "vacuum_and_mop"]) {
      const tasks = model.launchTasks(card._robot(), mode, card._draft, card._suction);
      assert.ok(tasks.every((task) => !Object.hasOwn(task, "suction_level")));
    }
    card._robots[0].suction_levels = ["quiet"];
    card._updatePower();
    card._updateButtons();
    assert.equal(card._els.suction.disabled, false);
    assert.equal(card._els.suction.value, "");
  });
});

test("assistive room clicks add once while pointer follow-up clicks are ignored", () => {
  withDocument(() => {
    const card = controller(); card._draft = [];
    card._geometry = geometry; card._applyView = () => {};
    card._renderMap();
    const room = card._els["room-layer"].children.find((path) => path.attributes["data-room-id"] === "1");
    assert.equal(typeof room.listeners.click, "function");
    room.listeners.click({ detail: 0 });
    assert.deepEqual(card._draft.map((entry) => entry.task.segments), [[1]]);
    room.listeners.click({ detail: 1 });
    assert.equal(card._draft.length, 1);
    room.listeners.keydown({ key: "Enter", preventDefault() {} });
    assert.equal(card._draft.length, 1);
    card._busy = true;
    room.listeners.click({ detail: 0 });
    assert.equal(card._draft.length, 1);
  });
});

test("zone arrow keys move and Shift arrows resize with map bounds and freshness checks", () => {
  const card = controller(); card._draft = [];
  card._geometry = geometry;
  card._calibration = geometryModule.calibrationFromGeometry(geometry);
  card._addZone();
  const id = card._draft[0].id;
  const original = [...card._draft[0].task.zone[0]];
  const key = (name, shiftKey = false) => ({ key: name, shiftKey, preventDefault() {} });
  card._zoneKey(key("ArrowRight"), id);
  const moved = [...card._draft[0].task.zone[0]];
  assert.ok(moved[0] > original[0]);
  assert.equal(moved[2] - moved[0], original[2] - original[0]);
  card._zoneKey(key("ArrowRight", true), id);
  const resized = [...card._draft[0].task.zone[0]];
  assert.equal(resized[0], moved[0]);
  assert.ok(resized[2] > moved[2]);
  for (let index = 0; index < 100; index += 1) card._zoneKey(key("ArrowLeft"), id);
  const edge = model.zoneToMap(card._draft[0].task.zone[0], card._calibration);
  assert.ok(Math.abs(edge[0]) < .01);
  assert.ok(edge[2] > edge[0]);
  const before = [...card._draft[0].task.zone[0]];
  card._busy = true;
  card._zoneKey(key("ArrowRight"), id);
  assert.deepEqual(card._draft[0].task.zone[0], before);
  card._busy = false; card._robots[0].map_id = "new-map";
  card._zoneKey(key("ArrowRight"), id);
  assert.deepEqual(card._draft[0].task.zone[0], before);
});

test("terminal queue reasons remain visible only on their owning vacuum after tasks clear", () => {
  withDocument(() => {
    for (const status of ["halted", "unconfirmed", "completed", "cancelled"]) {
      const card = controller();
      for (const id of ["active-section", "cancel-note", "queue-state", "active"]) card._els[id] = element();
      card._sensor = { attributes: {
        queue: [], queue_status: status, queue_message: "Terminal reason: " + status,
        queue_robot_entity_id: robot.entity_id,
      } };
      card._updateActiveQueue();
      assert.equal(card._els["active-section"].hidden, false, status);
      assert.equal(card._els["queue-state"].textContent, "Terminal reason: " + status);
      assert.equal(card._els.cancel.hidden, true);
      assert.equal(card._els["cancel-note"].hidden, true);
      assert.equal(card._els.active.children.length, 0);
      card._selected = "vacuum.other";
      card._updateActiveQueue();
      assert.equal(card._els["active-section"].hidden, true);
    }
  });
});

test("legacy running-to-halted snapshots retain their observed owner without exposing other tasks", () => {
  withDocument(() => {
    const card = controller();
    for (const id of ["active-section", "cancel-note", "queue-state", "active"]) card._els[id] = element();
    const task = { robot_entity_id: robot.entity_id, target_type: "all", cleaning_mode: "vacuum_only" };
    card._sensor = { attributes: {
      queue: [task, { ...task, robot_entity_id: "vacuum.other" }], queue_status: "running",
    } };
    card._updateActiveQueue();
    assert.equal(card._els.active.children.length, 1);
    assert.equal(card._els.cancel.hidden, false);
    Object.assign(card._sensor.attributes, { queue: [], queue_status: "halted", queue_message: "History missing" });
    card._updateActiveQueue();
    assert.equal(card._els["active-section"].hidden, false);
    assert.equal(card._els["queue-state"].textContent, "History missing");
    assert.equal(card._els.cancel.hidden, true);
    Object.assign(card._sensor.attributes, { queue_status: "idle", queue_robot_entity_id: null });
    card._updateActiveQueue();
    assert.equal(card._els["active-section"].hidden, true);
  });
});


test("cancellation stays bound to its configured vacuum when another robot replaces the queue", async () => {
  for (const refreshedSensor of [false, true]) {
    const card = controller();
    for (const id of ["active-section", "cancel-note", "queue-state", "active"]) card._els[id] = element();
    const ownTask = { robot_entity_id: robot.entity_id, target_type: "all", cleaning_mode: "vacuum_only" };
    card._sensor = { attributes: {
      queue: [ownTask], queue_robot_entity_id: robot.entity_id, queue_status: "running",
      accepted_queue_id: "a".repeat(32),
    } };
    withDocument(() => card._updateActiveQueue());
    assert.equal(card._els.cancel.hidden, false);
    // The server has accepted B while A's rendered cancel action is still visible.
    const replacementOwner = "vacuum.replacement";
    if (refreshedSensor) card._sensor.attributes = {
      queue: [{ ...ownTask, robot_entity_id: replacementOwner }],
      queue_robot_entity_id: replacementOwner, queue_status: "running", accepted_queue_id: "b".repeat(32),
    };
    const requests = [];
    card._hass.callWS = async (request) => {
      requests.push(structuredClone(request));
      return { response: { ok: false, message: "У этого пылесоса нет текущего плана." } };
    };
    await card._cancel();
    assert.equal(requests.length, 1);
    assert.equal(requests[0].service, "cancel");
    assert.deepEqual(requests[0].service_data, { robot_entity_id: robot.entity_id, accepted_queue_id: "a".repeat(32) });
    assert.equal(card._selected, robot.entity_id);
    assert.equal(card._busy, false);
  }
});

test("an unbound card never issues a global cancellation", async () => {
  const card = controller();
  card._selected = undefined;
  const calls = [];
  card._call = async (...args) => { calls.push(args); return { ok: true }; };
  await card._cancel();
  assert.deepEqual(calls, []);
  assert.equal(card._busy, false);
});


test("a later robot in a serial queue waits until the authoritative owner advances to it", () => {
  withDocument(() => {
    const second = { ...robot, entity_id: "vacuum.second", name: "Второй" };
    const taskA = { robot_entity_id: robot.entity_id, target_type: "all", cleaning_mode: "vacuum_only", label: "Комната A" };
    const taskB = { ...taskA, robot_entity_id: second.entity_id, label: "Комната B" };
    const sensor = { attributes: {
      queue: [taskA, taskB], queue_robot_entity_id: robot.entity_id,
      queue_status: "running", queue_message: "Уборка выполняется",
    } };
    const cards = [robot, second].map((owner) => {
      const card = controller();
      card._robots = [robot, second]; card._selected = owner.entity_id; card._sensor = sensor;
      for (const id of ["active-section", "cancel-note", "queue-state", "active"]) card._els[id] = element();
      card._updateActiveQueue();
      return card;
    });
    assert.equal(cards[0]._els["queue-state"].textContent, "Уборка выполняется");
    assert.equal(cards[1]._els["queue-state"].textContent, "Ожидает своей очереди");
    assert.deepEqual(cards[1]._els.active.children.map((item) => item.textContent), ["Комната B · Сухая уборка"]);
    assert.equal(cards[1]._els.cancel.hidden, false);
    sensor.attributes.queue = [taskB];
    sensor.attributes.queue_robot_entity_id = second.entity_id;
    // B's own task list stays identical; its status still must change on handoff.
    cards[1]._updateActiveQueue(); cards[0]._updateActiveQueue();
    assert.equal(cards[1]._els["queue-state"].textContent, "Уборка выполняется");
    assert.equal(cards[1]._els["active-section"].hidden, false);
    assert.equal(cards[0]._els["active-section"].hidden, true);
  });
});


test("zone map, plan and accessible labels stay identical when rooms and zones are reordered", () => {
  withDocument(() => {
    const card = mapController();
    card._addRoom(1); card._addZone(); card._addRoom(2); card._addZone();
    const zones = card._draft.filter((item) => item.task.target_type === "zone");
    const expected = new Map(zones.map((item) => [item.id, item.label]));
    assert.deepEqual([...expected.values()], ["Зона 1", "Зона 2"]);
    const verify = () => {
      Card.prototype._renderZones.call(card);
      for (const group of card._els["zone-layer"].children) {
        const [shape, label] = group.children;
        const id = shape.attributes["data-zone-id"];
        const entry = card._draft.find((item) => item.id === id);
        const row = card._draftRow(entry, card._draft.indexOf(entry));
        const ordinal = card._draft.indexOf(entry) + 1;
        assert.equal(label.textContent, ordinal + " · " + expected.get(id));
        assert.equal(row.children[1].textContent, String(ordinal));
        assert.equal(row.children[2].children[0].textContent, expected.get(id));
        assert.ok(shape.attributes["aria-label"].startsWith(expected.get(id) + ". Шаг " + ordinal + "."));
        assert.ok(row.children[0].attributes["aria-label"].startsWith("Переместить " + expected.get(id) + "."));
        assert.equal(row.children[3].attributes["aria-label"], "Удалить " + expected.get(id));
      }
    };
    verify();
    const row = card._draftRow(zones[1], 3);
    row.children[0].listeners.keydown({ key: "ArrowUp", preventDefault() {} });
    assert.equal(card._draft[2].id, zones[1].id);
    verify();
  });
});

test("deleting the first zone and adding another preserves unique stable zone names", () => {
  withDocument(() => {
    const card = mapController();
    card._addZone(); card._addZone();
    const first = card._draft[0], survivor = card._draft[1];
    card._draftRow(first, 0).children[3].listeners.click();
    card._addZone();
    assert.equal(card._draft[0].id, survivor.id);
    assert.equal(card._draft[0].label, "Зона 2");
    assert.equal(card._draft[1].label, "Зона 3");
    assert.equal(new Set(card._draft.map((item) => item.label)).size, card._draft.length);
  });
});


test("editing either prepared voice input replaces the stale success notice", async () => {
  for (const [field, value] of [["pack-url", "https://fixture.invalid/changed.pkg"], ["pack-language", "102"]]) {
    const panel = settingsController();
    for (const id of ["voice-pack", "voice-current", "empty"]) panel._els[id] = element();
    await panel._prepareVoice();
    assert.match(panel._els.message.textContent, /Пакет подготовлен/);
    panel._els[field].value = value;
    panel._invalidateVoice();
    assert.match(panel._els.message.textContent, /Подготовьте пакет заново/);
    assert.equal(panel._els["prepared-package"].hidden, true);
    assert.equal(panel._els["install-voice"].disabled, true);
    panel._renderVoice(true);
    assert.match(panel._els.message.textContent, /Подготовьте пакет заново/);
    assert.equal(panel.calls.length, 1);
  }
});


test("pending voice installation keeps controls disabled and progress visible across HA updates", async () => {
  const panel = settingsController();
  for (const id of ["voice-pack", "voice-current", "empty"]) panel._els[id] = element();
  await panel._prepareVoice();
  let finish;
  panel._hass.callService = (...args) => {
    panel.calls.push(args);
    return new Promise((resolve) => { finish = resolve; });
  };
  const pending = panel._installVoice();
  try {
    panel._renderVoice(true);
    assert.equal(panel._els["prepare-voice"].disabled, true);
    assert.equal(panel._els["install-voice"].disabled, true);
    assert.equal(panel._els["pack-url"].disabled, true);
    assert.equal(panel._els["pack-language"].disabled, true);
    assert.match(panel._els.message.textContent, /Отправляем запрос на установку/);
    await panel._prepareVoice(); await panel._installVoice();
    assert.equal(panel.calls.length, 2);
  } finally { finish(); await pending; }
  assert.equal(panel._els["prepare-voice"].disabled, false);
  assert.equal(panel._els["install-voice"].disabled, true);
  assert.equal(panel._els["pack-url"].disabled, false);
  assert.equal(panel._els["pack-language"].disabled, false);
  assert.match(panel._els.message.textContent, /Запрос на установку отправлен/);
});

test("pending voice preparation retains its disabled inputs and progress across HA updates", async () => {
  const panel = settingsController();
  for (const id of ["voice-pack", "voice-current", "empty"]) panel._els[id] = element();
  const original = panel._hass.callWS;
  let finish, started = 0;
  panel._hass.callWS = (request) => {
    started += 1;
    return new Promise((resolve) => { finish = () => original(request).then(resolve); });
  };
  const pending = panel._prepareVoice();
  try {
    panel._renderVoice(true);
    assert.equal(panel._els["prepare-voice"].disabled, true);
    assert.equal(panel._els["install-voice"].disabled, true);
    assert.equal(panel._els["pack-url"].disabled, true);
    assert.equal(panel._els["pack-language"].disabled, true);
    assert.match(panel._els.message.textContent, /Получаем размер и контрольную сумму/);
    await panel._prepareVoice();
    assert.equal(started, 1);
  } finally { finish(); await pending; }
  assert.equal(panel._els["prepare-voice"].disabled, false);
  assert.equal(panel._els["install-voice"].disabled, false);
  assert.equal(panel._els["pack-url"].disabled, false);
  assert.match(panel._els.message.textContent, /Пакет подготовлен/);
});


test("stub configuration chooses the supported catalog vacuum instead of an unrelated first entity", () => {
  const hass = { states: {
    "vacuum.unrelated": { state: "docked", attributes: {} },
    [robot.entity_id]: { state: "docked", attributes: {} },
    "sensor.vacuum_voice": { attributes: { robots: [robot] } },
  } };
  assert.deepEqual(Card.getStubConfig(hass), { type: "custom:vacuum-control-card", entity: robot.entity_id });
  hass.states["sensor.vacuum_voice"].attributes.robots = [
    { entity_id: "sensor.unrelated" }, { ...robot, entity_id: "vacuum.future_model" },
  ];
  assert.equal(Card.getStubConfig(hass).entity, "vacuum.future_model");
});

test("stub configuration stays unbound while the supported catalog is unavailable", () => {
  for (const catalog of [undefined, { attributes: {} }, { attributes: { robots: [] } }]) {
    const hass = { states: {
      "vacuum.unrelated": { state: "docked", attributes: {} }, "sensor.vacuum_voice": catalog,
    } };
    assert.deepEqual(Card.getStubConfig(hass), { type: "custom:vacuum-control-card" });
  }
});

test("a waiting card discloses whole-queue cancellation while preserving its fixed robot guard", async () => {
  const card = controller();
  for (const id of ["active-section", "cancel-note", "queue-state", "active"]) card._els[id] = element();
  const task = { target_type: "all", cleaning_mode: "vacuum_only" };
  card._sensor = { attributes: {
    queue: ["vacuum.first", robot.entity_id, "vacuum.third"].map((robot_entity_id) => ({ ...task, robot_entity_id })),
    queue_robot_entity_id: "vacuum.first", queue_status: "running", accepted_queue_id: "a".repeat(32),
  } };
  withDocument(() => card._updateActiveQueue());
  assert.equal(card._els.active.children.length, 1);
  assert.equal(card._els.cancel.textContent, "Отменить всю очередь");
  assert.match(card._els["cancel-note"].textContent, /все.*пылесосов/i);
  assert.match(card._els["cancel-note"].textContent, /Текущая уборка продолжится/);
  const requests = [];
  card._hass.callWS = async (request) => {
    requests.push(structuredClone(request));
    return { response: { ok: true } };
  };
  await card._cancel();
  assert.equal(requests.length, 1);
  assert.deepEqual(requests[0].service_data, { robot_entity_id: robot.entity_id, accepted_queue_id: "a".repeat(32) });
});

test("closed compact cards expose halted and unconfirmed status only for their queue owner", () => {
  const card = controller();
  card._opened = false;
  for (const id of ["card-title", "popup-title", "card-state", "device-state", "open"]) card._els[id] = element();
  card._els["settings-panel"] = { update() {} };
  card._updateActiveQueue = () => { throw new Error("Closed popup must not be updated"); };
  card._hass.states[robot.entity_id].attributes.battery_level = 96;
  const attrs = { robots: [robot], queue: [], queue_robot_entity_id: robot.entity_id };
  card._hass.states["sensor.vacuum_voice"] = { state: "ready", attributes: attrs };
  for (const [status, label] of [["halted", "План приостановлен"], ["unconfirmed", "Результат не подтверждён"]]) {
    attrs.queue_status = status;
    card.hass = card._hass;
    assert.ok(card._els["card-state"].textContent.startsWith(label));
    assert.ok(card._els.open.attributes["aria-label"].includes(label));
    assert.match(card._els["card-state"].textContent, /На базе · 96%/);
  }
  attrs.queue_robot_entity_id = "vacuum.other";
  card.hass = card._hass;
  assert.ok(card._els["card-state"].textContent.startsWith("На базе"));
  assert.doesNotMatch(card._els.open.attributes["aria-label"], /не подтверждён|приостановлен/);
  attrs.queue_robot_entity_id = robot.entity_id;
  attrs.queue_status = "completed";
  card.hass = card._hass;
  assert.ok(card._els["card-state"].textContent.startsWith("На базе"));
});

test("closed compact cards retain a legacy queue owner across a running-to-halted update", () => {
  const card = controller();
  card._opened = false;
  for (const id of ["card-title", "popup-title", "card-state", "device-state", "open"]) card._els[id] = element();
  card._els["settings-panel"] = { update() {} };
  const attrs = { robots: [robot], queue: [{ robot_entity_id: robot.entity_id }], queue_status: "running" };
  card._hass.states["sensor.vacuum_voice"] = { state: "ready", attributes: attrs };
  card.hass = card._hass;
  attrs.queue = [];
  attrs.queue_status = "halted";
  card.hass = card._hass;
  assert.match(card._els["card-state"].textContent, /^План приостановлен/);
  attrs.queue_status = "idle";
  card.hass = card._hass;
  assert.doesNotMatch(card._els.open.attributes["aria-label"], /приостановлен/);
});

test("rejected preflight restores rendered zone coordinates before a retry submits them", async () => {
  let card, pending, stored, rendered, calls;
  withDocument(() => {
    card = mapController();
    card._renderZones = Card.prototype._renderZones;
    card._addZone();
    card._renderZones();
    stored = [...card._draft[0].task.zone[0]];
    rendered = () => {
      const shape = card._els["zone-layer"].children[0].children[0].attributes;
      const x = Number(shape.x), y = Number(shape.y);
      return [x, y, x + Number(shape.width), y + Number(shape.height)];
    };
    const zoneTarget = { closest() { return { dataset: { zoneId: String(card._draft[0].id) } }; } };
    card._mapDown(event(1, 180, 140, zoneTarget));
    card._mapMove(event(1, 220, 160, zoneTarget));
    assert.ok(card._zonePreview);
    assert.notDeepEqual(rendered(), model.zoneToMap(stored, card._calibration));
    assert.deepEqual(card._draft[0].task.zone[0], stored);
    calls = [];
    card._call = async (_service, data) => {
      calls.push(structuredClone(data));
      return { ok: calls.length > 1, message: calls.length === 1 ? "План отклонён" : "Готово" };
    };
    pending = card._submit("vacuum_only");
  });
  await pending;
  assert.equal(card._zonePreview, undefined);
  assert.deepEqual(rendered(), model.zoneToMap(stored, card._calibration));
  assert.deepEqual(calls[0].tasks[0].zone[0], stored);
  assert.equal(card._draft.length, 1);
  withDocument(() => { pending = card._submit("vacuum_only"); });
  await pending;
  assert.equal(calls.length, 3);
  assert.equal(calls[1].dry_run, true);
  assert.equal(calls[2].dry_run, false);
  assert.deepEqual(calls[1].tasks[0].zone[0], stored);
  assert.deepEqual(calls[2].tasks[0].zone[0], stored);
});

test("map deadline exposes Retry and then reloads the same geometry identity", async (t) => {
  const card = controller();
  card._opened = true;
  let expire, calls = 0, rendered = 0;
  t.mock.method(globalThis, "setTimeout", (callback) => { expire = callback; return 1; });
  t.mock.method(globalThis, "clearTimeout", () => {});
  card._renderMap = () => { rendered += 1; };
  card._hass.fetchWithAuth = async () => {
    calls += 1;
    return calls === 1 ? new Promise(() => {}) : { ok: true, async json() { return mapData; } };
  };
  const pending = card._loadMap();
  assert.equal(card._els["map-message"].textContent, "Карта загружается…");
  assert.equal(card._els["retry-map"].hidden, true);
  assert.equal(typeof expire, "function", "Map loading must be bounded");
  expire();
  await pending;
  assert.match(card._els["map-message"].textContent, /дождаться данных карты/);
  assert.equal(card._els["retry-map"].hidden, false);
  assert.equal(card._geometry, undefined);
  card._geometryKey = undefined;
  await card._loadMap();
  assert.equal(calls, 2);
  assert.equal(rendered, 1);
  assert.equal(card._els["map-note"].hidden, true);
  assert.equal(card._els["retry-map"].hidden, true);
});

test("an unbound compact card never claims a legacy unresolved queue result", () => {
  const card = controller();
  card._selected = undefined;
  card._robots = [];
  card._config = { catalog_entity: "sensor.vacuum_voice" };
  for (const id of ["card-title", "popup-title", "card-state", "device-state", "open",
    "active-section", "cancel-note", "queue-state", "active"]) card._els[id] = element();
  for (const status of ["halted", "unconfirmed"]) {
    card._sensor = { attributes: { queue: [], queue_status: status } };
    card._updateSummary();
    withDocument(() => card._updateActiveQueue());
    assert.equal(card._els["card-state"].textContent, "Укажите пылесос в настройках карточки");
    assert.doesNotMatch(card._els.open.attributes["aria-label"], /приостановлен|не подтверждён/);
    assert.equal(card._els["active-section"].hidden, true);
  }
});

for (const change of ["remove", "rename"]) {
  test("draft row " + change + " cancels a captured list drag before rebuilding", () => {
    withDocument(() => {
      const card = controller();
      card._draft = [{ ...entry(1), id: 11 }, { ...entry(2), id: 12 }, { ...entry(1), id: 13 }];
      card._els.count = element(); card._els["draft-note"] = element();
      card._updateDraft = Card.prototype._updateDraft;
      card._autoScroll = () => {};
      card._updateDraft();
      const handle = card._els.draft.children[0].children[0];
      let captured = false, releases = 0;
      handle.setPointerCapture = () => { captured = true; };
      handle.hasPointerCapture = () => captured;
      handle.releasePointerCapture = () => { captured = false; releases += 1; };
      card._listDown(event(7, 200, 100), 11, handle);
      card._listMove(event(7, 200, 170));
      assert.equal(captured, true);
      assert.equal(card._els["drag-label"].hidden, false);
      if (change === "remove") card._els.draft.children[1].children[3].listeners.click();
      else {
        card._robots[0].rooms[0].name = "Новое имя комнаты";
        card._updateDraft();
      }
      const expected = change === "remove" ? [11, 13] : [11, 12, 13];
      assert.equal(card._listDrag, undefined);
      assert.equal(captured, false);
      assert.equal(releases, 1);
      assert.equal(card._els["drag-label"].hidden, true);
      card._listUp(event(7, 200, 220));
      assert.deepEqual(card._draft.map((item) => item.id), expected);
    });
  });
}

test("cancellation binds the displayed queue identity even when the same robot gets a replacement plan", async () => {
  const card = controller();
  for (const id of ["active-section", "cancel-note", "queue-state", "active"]) card._els[id] = element();
  const task = { robot_entity_id: robot.entity_id, target_type: "all", cleaning_mode: "vacuum_only" };
  card._sensor = { attributes: {
    queue: [task], queue_robot_entity_id: robot.entity_id, queue_status: "running",
    accepted_queue_id: "a".repeat(32),
  } };
  withDocument(() => card._updateActiveQueue());
  card._sensor.attributes = { ...card._sensor.attributes, accepted_queue_id: "b".repeat(32) };
  const calls = [];
  card._hass.callWS = async (request) => {
    calls.push(structuredClone(request));
    return { response: { ok: false, message: "Очередь изменилась" } };
  };
  await card._cancel();
  assert.deepEqual(calls[0].service_data, {
    robot_entity_id: robot.entity_id, accepted_queue_id: "a".repeat(32),
  });
  withDocument(() => card._updateActiveQueue());
  await card._cancel();
  assert.deepEqual(calls[1].service_data, {
    robot_entity_id: robot.entity_id, accepted_queue_id: "b".repeat(32),
  });
});

test("a card without a valid displayed queue identity cannot cancel a plan", async () => {
  for (const accepted_queue_id of [undefined, null, "", "invalid"]) {
    const card = controller();
    for (const id of ["active-section", "cancel-note", "queue-state", "active"]) card._els[id] = element();
    card._sensor = { attributes: {
      queue: [{ robot_entity_id: robot.entity_id, target_type: "all" }],
      queue_status: "running", accepted_queue_id,
    } };
    withDocument(() => card._updateActiveQueue());
    card._updateButtons();
    assert.equal(card._els.cancel.disabled, true);
    const calls = [];
    card._call = async (...args) => { calls.push(args); return { ok: true }; };
    await card._cancel();
    assert.deepEqual(calls, []);
  }
});

test("zone launch preserves stable draft identities and names across mixed order", () => {
  const zones = [
    { id: 101, label: "Зона 1", task: model.draftTarget(robot, "zone", [0, 0, 100, 100]) },
    { id: 102, label: "Зона 2", task: model.draftTarget(robot, "zone", [100, 100, 200, 200]) },
  ];
  const draft = [entry(1), zones[1], zones[0]];
  const original = structuredClone(draft);
  for (const mode of ["vacuum_only", "vacuum_and_mop"]) {
    const tasks = model.launchTasks(robot, mode, draft);
    assert.deepEqual(tasks.slice(1).map((task) => [task.zone_id, task.zone_name]), [
      ["102", "Зона 2"], ["101", "Зона 1"],
    ]);
    assert.equal(Object.hasOwn(tasks[0], "zone_id"), false);
    assert.equal(Object.hasOwn(tasks[0], "zone_name"), false);
    assert.deepEqual(tasks[1].zone, zones[1].task.zone);
    assert.equal(tasks[1].expected_map_id, robot.map_id);
  }
  assert.deepEqual(draft, original);
});

test("zone launch rejects missing, invalid or duplicate display identities", () => {
  const valid = { id: 9, label: "Зона 9", task: model.draftTarget(robot, "zone", [0, 0, 100, 100]) };
  for (const invalid of [
    { ...valid, id: undefined }, { ...valid, id: "bad id" }, { ...valid, label: "" },
    { ...valid, label: "x".repeat(81) }, { ...valid, label: "bad\nname" },
  ]) assert.throws(() => model.launchTasks(robot, "vacuum_only", [invalid]), /зон/i);
  assert.throws(() => model.launchTasks(robot, "vacuum_only", [valid, { ...valid }]), /зон/i);
});

test("actual Engine zone snapshots retain read-only map and active-list identities through advancement", async () => {
  const fixture = JSON.parse(await readFile(new URL("fixtures/vacuum_zone_queue.json", import.meta.url), "utf8"));
  withDocument(() => {
    const card = mapController();
    card._robots[0].map_id = fixture.accepted_response.plan[0].map_id;
    card._syncContext();
    card._geometry = geometry;
    card._calibration = geometryModule.calibrationFromGeometry(geometry);
    card._renderZones = Card.prototype._renderZones;
    card._renderSelection = Card.prototype._renderSelection;
    for (const id of ["active-section", "cancel-note", "queue-state", "active"]) card._els[id] = element();
    card._draft = fixture.accepted_response.plan.map((task) => ({
      id: task.zone_id, label: task.zone_name,
      task: model.draftTarget(card._robot(), "zone", task.zone[0]),
    }));
    const sent = model.launchTasks(card._robot(), "vacuum_only", card._draft);
    const tasks = fixture.accepted_snapshot.queue;
    assert.deepEqual(sent.map((task) => [task.zone_id, task.zone_name, task.zone, task.expected_map_id]),
      tasks.map((task) => [task.zone_id, task.zone_name, task.zone, task.map_id]));
    card._sensor = { attributes: structuredClone(fixture.accepted_snapshot) };
    card._updateActiveQueue();
    assert.deepEqual(card._els.active.children.map((row) => row.textContent), [
      "Зона 2 · Сухая уборка", "Зона 3 · Сухая уборка",
    ]);
    assert.equal(card._els["zone-layer"].children.length, 2, "Handoff must not duplicate still-visible draft zones");
    card._draft = [];
    card._renderSelection();
    const groups = card._els["zone-layer"].children;
    assert.deepEqual(groups.map((group) => group.children[1].textContent), ["Зона 2", "Зона 3"]);
    assert.deepEqual(groups.map((group) => group.children[0].attributes["data-active-zone-id"]), ["2", "3"]);
    for (const group of groups) {
      assert.equal(group.children[0].attributes.tabindex, undefined);
      assert.equal(group.children[0].attributes.role, "img");
      assert.equal(group.children[0].listeners.pointerdown, undefined);
      assert.equal(group.children.length, 2, "Active zones have no editing handles");
    }
    card._sensor.attributes = structuredClone(fixture.after_first_step_snapshot);
    card._updateActiveQueue();
    assert.deepEqual(card._els["zone-layer"].children.map((group) => group.children[1].textContent), ["Зона 3"]);
    assert.deepEqual(card._els.active.children.map((row) => row.dataset.zoneId), ["3"]);
    assert.equal(card._displayedQueueId, fixture.accepted_response.accepted_queue_id);
    card._sensor.attributes.queue = [{ ...tasks[1], map_id: "another-map" }];
    card._updateActiveQueue();
    assert.equal(card._els["zone-layer"].children.length, 0);
    card._sensor.attributes.queue = [{ ...tasks[1], robot_entity_id: "vacuum.other" }];
    card._updateActiveQueue();
    assert.equal(card._els["zone-layer"].children.length, 0);
    card._sensor.attributes.queue = [tasks[1]];
    card._sensor.attributes.queue_status = "cancelled";
    card._updateActiveQueue();
    assert.equal(card._els["zone-layer"].children.length, 0);
  });
});

test("new draft zones avoid identities and names already visible in the active queue", () => {
  const card = mapController();
  card._addZone();
  const first = card._draft[0];
  const nextId = String(first.id);
  card._sensor = { attributes: { queue_status: "running", queue: [{
    robot_entity_id: robot.entity_id, target_type: "zone", map_id: robot.map_id,
    zone: first.task.zone, zone_id: nextId, zone_name: "Зона 2",
  }] } };
  card._draft = [];
  card._addZone();
  assert.notEqual(String(card._draft[0].id), nextId);
  assert.equal(card._draft[0].label, "Зона 3");
});

test("zone identities stay stable during editing and differ across cards and module reload", async () => {
  const { VacuumControlCard: ReloadedCard } = await loadClasses("#zone-identity-reload");
  const cards = [mapController(), mapController(), mapController()];
  Object.setPrototypeOf(cards[2], ReloadedCard.prototype);
  for (const card of cards) card._addZone();
  const ids = cards.map((card) => card._draft[0].id);
  for (const id of ids) assert.match(id, /^zone-[0-9a-f]{32}$/);
  assert.equal(new Set(ids).size, cards.length);
  const card = cards[0];
  const stored = structuredClone(card._draft[0].task.zone);
  card._zoneKey({ key: "ArrowRight", preventDefault() {} }, ids[0]);
  assert.equal(card._draft[0].id, ids[0]);
  assert.notDeepEqual(card._draft[0].task.zone, stored);
});

test("active zone handoff deduplicates by identity independently of display names", () => {
  const card = mapController();
  card._addZone();
  const draft = card._draft[0];
  card._sensor = { attributes: { queue_status: "starting", queue: [{
    robot_entity_id: robot.entity_id, target_type: "zone", map_id: robot.map_id,
    zone: draft.task.zone, zone_id: draft.id, zone_name: "Сохранённое название",
  }] } };
  assert.equal(card._visibleZones().length, 1);
  card._sensor.attributes.queue[0].zone_id = "different-zone";
  card._sensor.attributes.queue[0].zone_name = draft.label;
  assert.equal(card._visibleZones().length, 2, "Equal names never collapse different zone identities");
});

test("actual Engine cancellation is explicit on the closed compact card and its popup", async () => {
  const snapshot = JSON.parse(await readFile(new URL("fixtures/vacuum_queue_cancelled.json", import.meta.url), "utf8"));
  const card = controller();
  card._opened = false;
  card._hass.states[robot.entity_id].state = "cleaning";
  card._sensor = { attributes: structuredClone(snapshot) };
  for (const id of ["card-title", "popup-title", "card-state", "device-state", "open",
    "active-section", "cancel-note", "queue-state", "active"]) card._els[id] = element();
  card._updateSummary();
  assert.ok(card._els["card-state"].textContent.startsWith("План отменён · Убирает"));
  assert.match(card._els.open.attributes["aria-label"], /План отменён/);
  withDocument(() => card._updateActiveQueue());
  assert.equal(card._els["active-section"].hidden, false);
  assert.equal(card._els["queue-state"].textContent, snapshot.queue_message);
  assert.equal(card._els.cancel.hidden, true);
  card._sensor.attributes.queue_robot_entity_id = "vacuum.other";
  card._updateSummary();
  assert.doesNotMatch(card._els["card-state"].textContent, /План отменён/);
  card._sensor.attributes.queue_robot_entity_id = robot.entity_id;
  card._sensor.attributes.queue_status = "idle";
  card._updateSummary();
  assert.doesNotMatch(card._els["card-state"].textContent, /План отменён/);
});

test("prepared voice URL remains byte-for-byte unchanged at installation", async () => {
  const panel = settingsController();
  const url = "https://fixture.invalid/packs/%2e%2e/voice.pkg";
  panel._els["pack-url"].value = url;
  await panel._prepareVoice();
  assert.equal(panel.calls[0].service_data.url, url);
  assert.equal(panel._els["install-voice"].disabled, false);
  await panel._installVoice();
  assert.equal(panel.calls.length, 2);
  assert.equal(panel.calls[1][2].url, panel.calls[0].service_data.url);
  assert.equal(panel.calls[1][2].md5, "a".repeat(32));
  assert.equal(panel.calls[1][2].size, 100);
});

test("a preparation response for another exact URL cannot enable installation", async () => {
  const panel = settingsController();
  panel._els["pack-url"].value = "https://fixture.invalid/packs/%2e%2e/voice.pkg";
  const original = panel._hass.callWS;
  panel._hass.callWS = async (request) => {
    const response = await original(request);
    response.response.package.url = new URL(request.service_data.url).href;
    return response;
  };
  await panel._prepareVoice();
  assert.equal(panel._preparedVoice, undefined);
  assert.equal(panel._els["install-voice"].disabled, true);
  await panel._installVoice();
  assert.equal(panel.calls.length, 1);
  assert.match(panel._els.message.textContent, /Данные пакета изменились/);
});

for (const dragging of [false, true]) {
  test("Clear discards a held room " + (dragging ? "drag" : "tap") + " before whole-floor launch", () => {
    const card = mapController();
    card._draft = [entry(2)];
    card._dropIndex = () => 0;
    const start = clientForRoom(card, 1);
    const end = dragging ? { x: start.x + 30, y: start.y + 60 } : start;
    card._mapDown(event(1, start.x, start.y));
    if (dragging) card._mapMove(event(1, end.x, end.y));
    card._clearDraft();
    assert.equal(card._draft.length, 0);
    card._mapUp(event(1, end.x, end.y));
    assert.equal(card._draft.length, 0);
    assert.equal(card._pointers.size, 0);
    assert.equal(card._gesture, undefined);
    assert.equal(model.launchTasks(card._robot(), "vacuum_only", card._draft)[0].target_type, "all");
  });
}


test("room map labels and list numbers share full draft positions including intervening zones", () => {
  withDocument(() => {
    const card = mapController();
    const zone = { id: "zone-order", label: "Зона 1", task: model.draftTarget(robot, "zone", [100, 250, 150, 275]) };
    card._draft = [entry(1), zone, entry(2)];
    card._renderLabels = Card.prototype._renderLabels;
    card._renderZones = Card.prototype._renderZones;
    card._els["room-layer"].children = [1, 2].map((id) => ({ ...element(), dataset: { roomId: String(id) } }));
    const verify = () => {
      Card.prototype._renderSelection.call(card);
      for (const [index, selected] of card._draft.entries()) {
        const row = card._draftRow(selected, index);
        assert.equal(row.children[1].textContent, String(index + 1));
        if (selected.task.target_type === "zone") continue;
        const id = selected.task.segments[0];
        const path = card._els["room-layer"].children.find((item) => Number(item.dataset.roomId) === id);
        assert.equal(path.dataset.order, String(index + 1));
        assert.match(path.attributes["aria-label"], new RegExp("Шаг " + (index + 1) + "\\."));
        const label = card._els["label-layer"].children.find((item) => Number(item.attributes["data-room-id"]) === id);
        assert.ok(label, "Selected room label remains visible");
        assert.equal(label.children.map((span) => span.textContent).join(" "), (index + 1) + " · " + selected.label);
      }
      const zoneLabel = card._els["zone-layer"].children[0].children[1];
      assert.equal(zoneLabel.textContent, (card._draft.indexOf(zone) + 1) + " · Зона 1");
    };
    verify();
    const handle = element(); card._dropIndex = () => 0;
    card._listDown(event(4, 200, 400), 2, handle);
    card._listMove(event(4, 200, 480)); card._listUp(event(4, 200, 480));
    assert.deepEqual(card._draft.map((item) => item.id), [2, 1, "zone-order"]);
    verify();
    assert.equal(zone.label, "Зона 1");
  });
});


test("untouched popup power stays current through HA updates and omits suction from Dry requests", async () => {
  for (const draft of [[], [entry(1), entry(2)]]) {
    const card = controller(); card._draft = draft;
    withDocument(() => card._updatePower());
    assert.equal(card._els.suction.value, "");
    card._robots[0].suction_level = "quiet";
    withDocument(() => card._updatePower());
    assert.equal(card._els.suction.value, "");
    const requests = [];
    card._call = async (_service, data) => { requests.push(structuredClone(data)); return { ok: true }; };
    await card._submit("vacuum_only");
    assert.equal(requests.length, 2);
    assert.deepEqual(requests.map((request) => request.dry_run), [true, false]);
    assert.ok(requests.every((request) => request.tasks.every((task) => !Object.hasOwn(task, "suction_level"))));
  }
});

test("an explicit popup power choice survives HA updates and stays explicit in Dry requests", async () => {
  const card = controller();
  card._suction = "quiet";
  card._robots[0].suction_level = "strong";
  withDocument(() => card._updatePower());
  assert.equal(card._els.suction.value, "quiet");
  const requests = [];
  card._call = async (_service, data) => { requests.push(structuredClone(data)); return { ok: true }; };
  await card._submit("vacuum_only");
  assert.equal(requests.length, 2);
  assert.ok(requests.every((request) => request.tasks.every((task) => task.suction_level === "quiet")));
});
