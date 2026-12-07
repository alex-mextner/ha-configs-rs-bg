#!/usr/bin/env node
/** Native CI browser evidence. All robot/map data and service responses are synthetic. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const http = require("node:http");
const crypto = require("node:crypto");
const { execFileSync } = require("node:child_process");
const { chromium } = require("playwright");

const root = path.resolve(__dirname, "..");
const output = path.resolve(process.env.VACUUM_BROWSER_OUTPUT || "/tmp/vacuum-control-browser-output");
fs.mkdirSync(output, { recursive: true });
const logPath = path.join("/tmp", "vacuum-control-browser-" + Date.now() + "-" + process.pid + ".log");
fs.writeFileSync(logPath, "", { mode: 0o600 });
const started = Date.now();
function log(message) {
  const line = new Date().toISOString() + " " + message;
  process.stdout.write(line + "\n");
  fs.appendFileSync(logPath, line + "\n");
}
const files = [
  "vacuum-control-card.js", "vacuum-control-model.js",
  "vacuum-map-geometry.js", "vacuum-control-settings.js",
];
const evidence = { synthetic: true, viewport: { width: 440, height: 956 }, checks: [], screenshots: [] };
let browser;
let page;
let server;
const pageErrors = [];

function startServer() {
  server = http.createServer((request, response) => {
    const pathname = new URL(request.url, "http://fixture.invalid").pathname;
    let filename;
    if (pathname === "/") filename = path.join(root, "tests/fixtures/vacuum_control_preview.html");
    const asset = pathname.replace("/www/vacuum-control/", "");
    if (pathname.startsWith("/www/vacuum-control/") && files.includes(asset)) {
      filename = path.join(root, "www/vacuum-control", asset);
    }
    if (!filename) { response.writeHead(404).end(); return; }
    response.setHeader("Content-Type", filename.endsWith(".js") ? "text/javascript" : "text/html");
    response.setHeader("Cache-Control", "no-store");
    response.end(fs.readFileSync(filename));
  });
  return new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => resolve("http://127.0.0.1:" + server.address().port));
  });
}

async function screenshot(name) {
  await page.screenshot({ path: path.join(output, name), fullPage: false });
  evidence.screenshots.push(name);
  log("Saved " + name);
}

async function draftIds() {
  return page.evaluate(() => window.fixtureCard._draft.map((entry) => entry.task.segments?.[0] ?? "zone"));
}

async function roomCenter(id) {
  return page.evaluate((roomId) => {
    const card = window.fixtureCard;
    const geometry = card._geometry;
    const room = geometry.rooms.find((item) => item.segment_id === roomId);
    const rect = card.shadowRoot.querySelector("#map-svg").getBoundingClientRect();
    const scale = Math.min(rect.width / geometry.width, rect.height / geometry.height);
    return {
      x: rect.left + (rect.width - geometry.width * scale) / 2 + room.label_point[0] * scale,
      y: rect.top + (rect.height - geometry.height * scale) / 2 + room.label_point[1] * scale,
    };
  }, id);
}

async function touchDrag(cdp, start, end) {
  const contact = (point) => ({ id: 1, x: point.x, y: point.y, radiusX: 2, radiusY: 2, force: 1 });
  await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [contact(start)] });
  for (let step = 1; step <= 8; step += 1) {
    const point = { x: start.x + (end.x - start.x) * step / 8, y: start.y + (end.y - start.y) * step / 8 };
    await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [contact(point)] });
  }
  await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
}

async function verifyLayout() {
  const result = await page.evaluate(() => {
    const shadow = window.fixtureCard.shadowRoot;
    const workspace = shadow.querySelector(".workspace");
    const dialog = shadow.querySelector("#dialog").getBoundingClientRect();
    const footer = shadow.querySelector(".footer").getBoundingClientRect();
    const labels = [...shadow.querySelectorAll(".map-label")].map((item) => ({
      text: item.textContent, box: item.getBoundingClientRect().toJSON(),
    }));
    return {
      documentWidth: document.documentElement.scrollWidth,
      workspaceWidth: workspace.clientWidth, workspaceScrollWidth: workspace.scrollWidth,
      dialog: dialog.toJSON(), footer: footer.toJSON(), labels,
    };
  });
  assert.equal(result.documentWidth, 440);
  assert.ok(result.workspaceScrollWidth <= result.workspaceWidth + 1);
  assert.ok(result.dialog.left >= 0 && result.dialog.right <= 440);
  assert.ok(result.footer.bottom <= 956 && result.footer.top >= 0);
  assert.equal(new Set(result.labels.map((item) => item.text)).size, result.labels.length);
  for (const [index, label] of result.labels.entries()) {
    for (const other of result.labels.slice(index + 1)) {
      const a = label.box, b = other.box;
      assert.ok(!(a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top),
        "Room labels overlap: " + label.text + ", " + other.text);
    }
  }
  evidence.layout = result;
  evidence.checks.push("440px layout: no horizontal overflow, sticky controls visible, room labels unique and disjoint");
  log(evidence.checks.at(-1));
}

async function verifyAccessibleRoomActivation() {
  const room = page.locator('.room-shape[data-room-id="1"]');
  await room.dispatchEvent("click", { detail: 0 });
  await room.dispatchEvent("click", { detail: 0 });
  assert.deepEqual(await draftIds(), [1]);
  await page.getByRole("button", { name: "Очистить", exact: true }).click();
  for (const key of ["Enter", "Space"]) {
    await room.press(key);
    await room.press(key);
    assert.deepEqual(await draftIds(), [1], key + " must keep one room");
    await page.getByRole("button", { name: "Очистить", exact: true }).click();
  }
  evidence.checks.push("Assistive synthesized click and Enter/Space activate each room exactly once");
  log(evidence.checks.at(-1));
}

async function verifyPinch(cdp) {
  const map = await page.locator("#map-svg").boundingBox();
  const center = { x: map.x + map.width / 2, y: map.y + map.height / 2 };
  const touches = (spread, dy) => [
    { id: 1, x: center.x - spread, y: center.y + dy },
    { id: 2, x: center.x + spread, y: center.y + dy },
  ];
  const before = await draftIds();
  await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: touches(35, 0) });
  const scales = [];
  for (const [spread, dy] of [[40, 2], [48, 5], [60, 9], [70, 14]]) {
    await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: touches(spread, dy) });
    scales.push(await page.evaluate(() => window.fixtureCard._view.scale));
  }
  await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  assert.ok(scales[0] > 1 && scales.at(-1) > scales[0]);
  assert.ok(new Set(scales.map((value) => value.toFixed(3))).size >= 3, "Pinch must update continuously");
  assert.deepEqual(await draftIds(), before, "Pinch must not append a pending first-finger room");
  evidence.pinchScales = scales;
  evidence.checks.push("Real two-finger touch events continuously zoom without adding a room");
  await page.getByRole("button", { name: "Показать всю карту", exact: true }).click();
  log(evidence.checks.at(-1));
}

async function verifyMapOrderLabels(stage) {
  const rows = await page.evaluate(() => {
    const card = window.fixtureCard, root = card.shadowRoot;
    return [...root.querySelectorAll(".draft .step")].map((row) => {
      const entry = card._draft.find((item) => String(item.id) === row.dataset.entryId);
      const zone = entry.task.target_type === "zone";
      const id = zone ? entry.id : entry.task.segments[0];
      const label = root.querySelector(zone ? '.zone-label[data-zone-id="' + id + '"]' : '.map-label[data-room-id="' + id + '"]');
      const shape = root.querySelector(zone ? '.zone-shape[data-zone-id="' + id + '"]' : '.room-shape[data-room-id="' + id + '"]');
      return {
        number: Number(row.querySelector(".number").textContent),
        name: row.querySelector(".step-copy > div:first-child").textContent,
        mapText: label ? (zone ? label.textContent : [...label.children].map((span) => span.textContent).join(" ")) : null,
        accessible: shape?.getAttribute("aria-label"),
      };
    });
  });
  assert.deepEqual(rows.map((row) => row.number), rows.map((_row, index) => index + 1));
  for (const row of rows) {
    assert.equal(row.mapText, row.number + " · " + row.name, stage + ": map and list order must agree");
    assert.ok(row.accessible.includes(". Шаг " + row.number + "."));
  }
  (evidence.sharedMapOrderSnapshots ??= []).push({ stage, rows });
}

async function verifyOrder(cdp) {
  for (const id of [1, 4]) {
    const center = await roomCenter(id);
    await page.touchscreen.tap(center.x, center.y);
  }
  assert.deepEqual(await draftIds(), [1, 4]);
  const selected = await roomCenter(1);
  await page.touchscreen.tap(selected.x, selected.y);
  assert.deepEqual(await draftIds(), [1, 4], "Repeated native touch tap must not add another cleaning step");
  await verifyMapOrderLabels("selected rooms");
  const lastRow = await page.locator(".draft .step").last().boundingBox();
  await touchDrag(cdp, selected, { x: lastRow.x + lastRow.width / 2, y: lastRow.y + lastRow.height - 2 });
  assert.deepEqual(await draftIds(), [4, 1], "Dragging a selected map room moves its existing step");
  await verifyMapOrderLabels("selected map room moved");
  const handles = page.locator(".draft .handle");
  const moved = await handles.nth(1).boundingBox();
  const leading = await handles.nth(0).boundingBox();
  await touchDrag(cdp,
    { x: moved.x + moved.width / 2, y: moved.y + moved.height / 2 },
    { x: leading.x + leading.width / 2, y: leading.y + 2 });
  assert.deepEqual(await draftIds(), [1, 4], "List reorder uses the same two entries and gap semantics");
  const first = await handles.nth(0).boundingBox();
  const second = await handles.nth(1).boundingBox();
  await touchDrag(cdp,
    { x: first.x + first.width / 2, y: first.y + first.height / 2 },
    { x: second.x + second.width / 2, y: second.y + second.height - 2 });
  assert.deepEqual(await draftIds(), [4, 1], "Touch handle reorder must change the submitted order");
  await verifyMapOrderLabels("list room moved");
  await page.locator("#workspace").evaluate((element) => { element.scrollTop = 0; });
  const source = await roomCenter(2);
  const firstRow = await page.locator(".draft .step").first().boundingBox();
  await touchDrag(cdp, source, { x: firstRow.x + firstRow.width / 2, y: firstRow.y + 4 });
  assert.deepEqual(await draftIds(), [2, 4, 1], "Map room drop must insert at the chosen position");
  await page.getByRole("button", { name: "＋ Зона", exact: true }).click();
  assert.deepEqual(await draftIds(), [2, 4, 1, "zone"]);
  await verifyMapOrderLabels("new room and zone inserted");
  evidence.checks.push("Native touch repeated taps stay idempotent, selected map rooms move existing steps, and new map rooms insert at the requested gap");
  log(evidence.checks.at(-1));
  await verifyLayout();
  await screenshot("mobile-ordered-plan.png");
}

async function verifyKeyboardZone() {
  const zone = page.locator(".zone-shape").last();
  const coordinates = () => zone.evaluate((element) => {
    const x = Number(element.getAttribute("x")), y = Number(element.getAttribute("y"));
    return [x, y, x + Number(element.getAttribute("width")), y + Number(element.getAttribute("height"))];
  });
  const before = await coordinates();
  await zone.press("ArrowRight");
  const moved = await coordinates();
  assert.ok(moved[0] > before[0]);
  assert.ok(Math.abs((moved[2] - moved[0]) - (before[2] - before[0])) < 1e-9,
    "Moving a zone must preserve its rendered width within floating-point precision");
  assert.equal(await zone.evaluate((element) => element.getRootNode().activeElement === element), true);
  await zone.press("Shift+ArrowDown");
  const resized = await coordinates();
  assert.ok(Math.abs(resized[1] - moved[1]) < 1e-9,
    "Resizing the bottom edge must preserve the rendered top edge within floating-point precision");
  assert.ok(resized[3] > moved[3]);
  assert.equal(await zone.evaluate((element) => element.getRootNode().activeElement === element), true);
  await zone.press("ArrowLeft");
  await zone.press("Shift+ArrowUp");
  evidence.checks.push("Keyboard arrows move zones, Shift+arrows resize them and focus survives each update");
  log(evidence.checks.at(-1));
}

async function verifyStableZoneNames() {
  const verify = async (expected) => {
    const plan = await page.locator(".draft .step").evaluateAll((rows) => rows.map((row) => ({
      number: row.querySelector(".number").textContent,
      name: row.querySelector(".step-copy > div:first-child").textContent,
    })).filter((row) => row.name.startsWith("Зона ")));
    assert.deepEqual(plan.map((row) => row.name), expected);
    assert.deepEqual(await page.locator(".zone-label").allTextContents(), plan.map((row) => row.number + " · " + row.name));
    const accessible = await page.locator(".zone-shape").evaluateAll((elements) =>
      elements.map((element) => element.getAttribute("aria-label").split(".")[0]));
    assert.deepEqual(accessible, expected);
  };
  await verify(["Зона 1"]);
  await page.getByRole("button", { name: "＋ Зона", exact: true }).click();
  await verify(["Зона 1", "Зона 2"]);
  await page.getByRole("button", { name: "Переместить Зона 2. Используйте стрелки вверх и вниз.", exact: true }).press("ArrowUp");
  await verify(["Зона 2", "Зона 1"]);
  await page.getByRole("button", { name: "Удалить Зона 1", exact: true }).click();
  await page.getByRole("button", { name: "＋ Зона", exact: true }).click();
  await verify(["Зона 2", "Зона 3"]);
  await page.getByRole("button", { name: "Удалить Зона 2", exact: true }).click();
  await verify(["Зона 3"]);
  await page.locator("#workspace").evaluate((element) => { element.scrollTop = 0; });
  evidence.checks.push("Zone names stay identical across map, plan and accessible controls after reorder, deletion and replacement");
  log(evidence.checks.at(-1));
}



async function verifyInterleavedZoneOrder() {
  const zone = page.getByRole("button", { name: "Переместить Зона 3. Используйте стрелки вверх и вниз.", exact: true });
  await zone.press("ArrowUp");
  await zone.press("ArrowUp");
  assert.deepEqual(await draftIds(), [2, "zone", 4, 1]);
  await page.locator("#workspace").evaluate((element) => { element.scrollTop = 0; });
  await verifyMapOrderLabels("zone between rooms");
  await screenshot("mobile-shared-map-order.png");
  await zone.press("ArrowDown");
  await zone.press("ArrowDown");
  assert.deepEqual(await draftIds(), [2, 4, 1, "zone"]);
  await page.locator("#workspace").evaluate((element) => { element.scrollTop = 0; });
  await verifyMapOrderLabels("zone moved back");
  evidence.checks.push("Map labels and accessible order numbers follow the same rendered list positions, including interleaved zones with stable names");
  log(evidence.checks.at(-1));
}

async function verifyDraftRebuildCancelsDrag() {
  for (const change of ["remove", "rename"]) {
    const before = await draftIds();
    await page.evaluate(() => {
      window.rowRebuildDraft = structuredClone(window.fixtureCard._draft);
      window.rowRebuildRoomName = window.fixtureRobot.rooms[0].name;
    });
    const handle = page.locator(".draft .handle").first();
    await handle.scrollIntoViewIfNeeded();
    const bounds = await handle.boundingBox();
    assert.ok(bounds);
    await page.mouse.move(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2);
    await page.mouse.down();
    await page.mouse.move(bounds.x + bounds.width / 2 + 12, bounds.y + bounds.height / 2 + 20);
    assert.equal(await page.locator("#drag-label").isVisible(), true);
    if (change === "remove") {
      await page.locator(".draft .remove").nth(1).evaluate((button) => button.click());
    } else {
      await page.evaluate(() => {
        window.fixtureRobot.rooms[0].name = "Комната обновлена";
        window.fixtureCard.hass = window.fixtureHass;
      });
    }
    assert.equal(await page.evaluate(() => window.fixtureCard._listDrag === undefined), true);
    assert.equal(await page.locator("#drag-label").isVisible(), false);
    const text = await page.locator(".draft .step-copy").nth(change === "remove" ? 1 : 2).boundingBox();
    assert.ok(text);
    await page.mouse.move(text.x + text.width / 2, text.y + text.height / 2);
    await page.mouse.up();
    assert.deepEqual(await draftIds(), change === "remove" ? before.filter((_entry, index) => index !== 1) : before);
    await page.evaluate(() => {
      window.fixtureCard._draft = window.rowRebuildDraft;
      window.fixtureRobot.rooms[0].name = window.rowRebuildRoomName;
      window.fixtureCard._afterDraftChange();
      window.fixtureCard.hass = window.fixtureHass;
    });
  }
  await page.locator("#workspace").evaluate((element) => { element.scrollTop = 0; });
  evidence.checks.push("Removing a row or updating HA room names cancels captured list drags before row replacement");
  log(evidence.checks.at(-1));
}

async function verifyZonePreviewRollback() {
  const zone = page.locator(".zone-shape").last();
  const coordinates = () => zone.evaluate((element) => {
    const x = Number(element.getAttribute("x")), y = Number(element.getAttribute("y"));
    return [x, y, x + Number(element.getAttribute("width")), y + Number(element.getAttribute("height"))];
  });
  const before = await coordinates();
  const stored = await page.evaluate(() => {
    window.zoneRetryDraft = structuredClone(window.fixtureCard._draft);
    window.zoneRetryService = window.fixtureHass.callWS;
    window.zoneRetryCalls = [];
    window.fixtureHass.callWS = async (request) => {
      window.zoneRetryCalls.push(structuredClone(request));
      return { response: { ok: window.zoneRetryCalls.length > 1, message: "Synthetic preflight result" } };
    };
    return window.fixtureCard._draft.find((entry) => entry.task.target_type === "zone").task.zone[0];
  });
  await page.locator("#dry").focus();
  const bounds = await zone.boundingBox();
  assert.ok(bounds);
  const start = { x: bounds.x + bounds.width / 2, y: bounds.y + bounds.height / 2 };
  await page.mouse.move(start.x, start.y);
  await page.mouse.down();
  await page.mouse.move(start.x + 24, start.y + 10, { steps: 3 });
  assert.equal(await page.evaluate(() => Boolean(window.fixtureCard._zonePreview)), true);
  assert.notDeepEqual(await coordinates(), before);
  assert.equal(await page.locator("#dry").evaluate((element) => element.getRootNode().activeElement === element), true);
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => window.zoneRetryCalls.length === 1 && !window.fixtureCard._busy);
  await page.mouse.up();
  assert.deepEqual(await coordinates(), before);
  await page.getByRole("button", { name: "Сухая", exact: true }).click();
  await page.waitForFunction(() => window.zoneRetryCalls.length === 3 && !window.fixtureCard._busy);
  const calls = await page.evaluate(() => window.zoneRetryCalls);
  assert.deepEqual(calls.map((call) => call.service_data.dry_run), [true, true, false]);
  for (const call of calls) {
    assert.deepEqual(call.service_data.tasks.find((task) => task.target_type === "zone").zone[0], stored);
  }
  await page.evaluate(() => {
    window.fixtureHass.callWS = window.zoneRetryService;
    window.fixtureCard._draft = window.zoneRetryDraft;
    window.fixtureCard._afterDraftChange();
    window.fixtureCard._message("");
  });
  evidence.checks.push("A held zone drag canceled by launch is repainted before rejected preflight and safe retry");
  log(evidence.checks.at(-1));
}


function engineFixture(name) {
  const contents = fs.readFileSync(path.join(root, "tests/fixtures", name));
  evidence.engineFixtures ??= {};
  evidence.engineFixtures[name] = crypto.createHash("sha256").update(contents).digest("hex");
  return JSON.parse(contents);
}

async function verifyAcceptedZoneHandoff() {
  const fixture = engineFixture("vacuum_zone_queue.json");
  await page.evaluate((data) => {
    const card = window.fixtureCard;
    const sensor = window.fixtureHass.states["sensor.vacuum_voice"];
    window.zoneHandoffBaseline = {
      attributes: sensor.attributes, service: window.fixtureHass.callWS,
      draft: card._draft, activeZone: card._activeZone, view: { ...card._view },
    };
    window.zoneHandoffCalls = [];
    card._draft = data.accepted_response.plan.map((task) => ({
      id: task.zone_id, label: task.zone_name,
      task: { robot_entity_id: task.robot_entity_id, target_type: "zone",
        expected_map_id: task.map_id, zone: structuredClone(task.zone) },
    }));
    card._activeZone = undefined;
    card._view = { x: 0, y: 0, scale: 1 };
    card._afterDraftChange(); card._applyView();
    window.fixtureHass.callWS = async (request) => {
      window.zoneHandoffCalls.push(structuredClone(request));
      if (request.service_data.dry_run) return { response: { ok: true } };
      sensor.attributes = { ...sensor.attributes, ...structuredClone(data.accepted_snapshot) };
      card.hass = window.fixtureHass;
      window.zoneHandoffBeforeClear = {
        drafts: card._draft.length,
        shapes: card.shadowRoot.querySelectorAll("#zone-layer rect").length,
        activeShapes: card.shadowRoot.querySelectorAll(".active-zone-shape").length,
      };
      return { response: structuredClone(data.accepted_response) };
    };
  }, fixture);
  await page.getByRole("button", { name: "Сухая", exact: true }).click();
  await page.waitForFunction(() => window.zoneHandoffCalls.length === 2 && !window.fixtureCard._busy);
  const calls = await page.evaluate(() => window.zoneHandoffCalls);
  assert.deepEqual(calls.map((call) => call.service_data.dry_run), [true, false]);
  const sent = calls[1].service_data.tasks;
  assert.deepEqual(sent.map((task) => [task.zone_id, task.zone_name, task.zone, task.expected_map_id]),
    fixture.accepted_response.plan.map((task) => [task.zone_id, task.zone_name, task.zone, task.map_id]));
  assert.deepEqual(await page.evaluate(() => window.zoneHandoffBeforeClear), {
    drafts: 2, shapes: 2, activeShapes: 0,
  });
  assert.equal(await page.locator(".zone-shape").count(), 0);
  assert.equal(await page.locator(".active-zone-shape").count(), 2);
  assert.deepEqual(await page.locator("#active li").allTextContents(), [
    "Зона 2 · Сухая уборка", "Зона 3 · Сухая уборка",
  ]);
  assert.deepEqual(await page.locator("#zone-layer .zone-label").allTextContents(), ["Зона 2", "Зона 3"]);
  assert.equal(await page.locator(".active-zone-shape[tabindex], #zone-layer .zone-handle").count(), 0);
  await page.locator("#map-frame").scrollIntoViewIfNeeded();
  await screenshot("mobile-active-zones.png");
  await page.evaluate((snapshot) => {
    Object.assign(window.fixtureHass.states["sensor.vacuum_voice"].attributes, snapshot);
    window.fixtureCard.hass = window.fixtureHass;
  }, fixture.after_first_step_snapshot);
  assert.equal(await page.locator(".active-zone-shape").count(), 1);
  assert.equal(await page.locator(".active-zone-shape").getAttribute("data-active-zone-id"), "3");
  assert.deepEqual(await page.locator("#active li").allTextContents(), ["Зона 3 · Сухая уборка"]);
  await page.evaluate(() => {
    const card = window.fixtureCard, baseline = window.zoneHandoffBaseline;
    window.fixtureHass.states["sensor.vacuum_voice"].attributes = baseline.attributes;
    window.fixtureHass.callWS = baseline.service;
    card._draft = baseline.draft; card._activeZone = baseline.activeZone; card._view = baseline.view;
    card.hass = window.fixtureHass;
    card._afterDraftChange(); card._applyView(); card._message("");
  });
  evidence.checks.push("Engine-produced synthetic zone snapshots preserve labels, identities and map overlays through launch and advancement");
  log(evidence.checks.at(-1));
}


async function verifyClearCancelsRoomGestures() {
  const baseline = await page.evaluate(() => ({
    draft: structuredClone(window.fixtureCard._draft),
    activeZone: window.fixtureCard._activeZone, view: { ...window.fixtureCard._view },
  }));
  for (const dragging of [false, true]) {
    await page.evaluate(() => {
      const card = window.fixtureCard, room = window.fixtureRobot.rooms.find((item) => item.id !== 1);
      card._draft = [{ id: "clear-baseline", label: room.name, task: {
        robot_entity_id: window.fixtureRobot.entity_id, target_type: "segments",
        expected_map_id: window.fixtureRobot.map_id, segments: [room.id],
      } }];
      card._activeZone = undefined; card._afterDraftChange();
    });
    await page.locator("#reset-view").click();
    await page.locator("#clear").focus();
    const start = await roomCenter(1);
    const end = dragging ? await page.locator("#draft li").evaluate((row) => {
      const rect = row.getBoundingClientRect();
      return { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
    }) : start;
    await page.mouse.move(start.x, start.y); await page.mouse.down();
    if (dragging) await page.mouse.move(end.x, end.y, { steps: 8 });
    assert.equal(await page.evaluate(() => window.fixtureCard._gesture?.kind), dragging ? "room-drag" : "room");
    await page.keyboard.press("Enter");
    assert.equal(await page.locator("#draft li").count(), 0);
    await page.mouse.up();
    assert.equal(await page.locator("#draft li").count(), 0);
    assert.deepEqual(await page.evaluate(() => ({
      pointers: window.fixtureCard._pointers.size, gesture: window.fixtureCard._gesture ?? null,
    })), { pointers: 0, gesture: null });
    assert.equal(await page.locator("#dry").getAttribute("title"), "Убрать весь текущий этаж");
  }
  await page.evaluate((saved) => {
    const card = window.fixtureCard;
    card._draft = saved.draft; card._activeZone = saved.activeZone; card._view = saved.view;
    card._afterDraftChange(); card._applyView();
  }, baseline);
  evidence.checks.push("Clear activated by keyboard cancels a held native room tap or map-to-list drag and preserves whole-floor intent");
  log(evidence.checks.at(-1));
}

async function verifyResetCancelsZoneGesture() {
  const baseline = await page.evaluate(() => {
    const card = window.fixtureCard;
    const saved = { draft: structuredClone(card._draft), activeZone: card._activeZone, view: { ...card._view } };
    const zone = card._draft.find((item) => item.task.target_type === "zone");
    if (!zone) throw new Error("Expected a draft zone for the reset regression");
    card._activeZone = zone.id;
    card._view = { x: card._geometry.width / 4, y: card._geometry.height / 4, scale: 2 };
    card._applyView();
    return saved;
  });
  await page.locator("#reset-view").focus();
  const start = await page.locator(".zone-shape").evaluate((shape) => {
    const rect = shape.getBoundingClientRect();
    return { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
  });
  await page.mouse.move(start.x, start.y); await page.mouse.down();
  await page.mouse.move(start.x + 10, start.y + 6, { steps: 3 });
  assert.equal(await page.evaluate(() => Boolean(window.fixtureCard._zonePreview)), true);
  await page.keyboard.press("Enter");
  await page.mouse.move(start.x + 10, start.y + 6); await page.mouse.up();
  assert.deepEqual(await page.evaluate(() => ({
    pointers: window.fixtureCard._pointers.size, gesture: window.fixtureCard._gesture ?? null,
    preview: window.fixtureCard._zonePreview ?? null, scale: window.fixtureCard._view.scale,
    zones: window.fixtureCard._draft.filter((item) => item.task.target_type === "zone").map((item) => item.task.zone),
  })), {
    pointers: 0, gesture: null, preview: null, scale: 1,
    zones: baseline.draft.filter((item) => item.task.target_type === "zone").map((item) => item.task.zone),
  });
  await page.evaluate((saved) => {
    const card = window.fixtureCard;
    card._draft = saved.draft; card._activeZone = saved.activeZone; card._view = saved.view;
    card._afterDraftChange(); card._applyView();
  }, baseline);
  evidence.checks.push("Reset view cancels an uncommitted zone drag before changing the coordinate frame");
  log(evidence.checks.at(-1));
}

async function verifyUntouchedPower() {
  const power = page.getByRole("combobox", { name: "Мощность", exact: true });
  assert.equal(await power.inputValue(), "", "An untouched popup must use current native power");
  await page.evaluate(() => {
    window.powerChoiceService = window.fixtureHass.callWS;
    window.powerChoiceCalls = [];
    window.fixtureHass.callWS = async (request) => {
      window.powerChoiceCalls.push(structuredClone(request));
      return { response: { ok: true, message: "Synthetic power-choice check" } };
    };
  });
  try {
    for (const choice of ["", "quiet"]) {
      if (choice) await power.selectOption(choice);
      await page.evaluate(() => {
        window.powerChoiceCalls = [];
        window.fixtureCard.hass = window.fixtureHass;
      });
      assert.equal(await power.inputValue(), choice, "HA refresh must preserve user power intent");
      await page.getByRole("button", { name: "Сухая", exact: true }).click();
      await page.waitForFunction(() => !window.fixtureCard._busy && window.powerChoiceCalls.length === 2);
      const requests = await page.evaluate(() => window.powerChoiceCalls.map((request) => request.service_data));
      assert.deepEqual(requests.map((request) => request.dry_run), [true, false]);
      for (const request of requests) {
        assert.ok(request.tasks.length > 0);
        assert.ok(request.tasks.every((task) => choice ? task.suction_level === choice : !Object.hasOwn(task, "suction_level")));
      }
      (evidence.powerChoiceRequests ??= []).push({ choice: choice || "current", requests });
    }
  } finally {
    await power.selectOption("");
    await page.evaluate(() => {
      window.fixtureHass.callWS = window.powerChoiceService;
      delete window.powerChoiceService; delete window.powerChoiceCalls;
      window.fixtureCard._message("");
    });
  }
  evidence.checks.push("Untouched native Dry clicks omit suction in both synthetic requests; an explicitly chosen power stays explicit across HA refresh");
  log(evidence.checks.at(-1));
}

async function verifySuctionFallback() {
  const power = page.getByRole("combobox", { name: "Мощность", exact: true });
  await power.selectOption("standard");
  const levels = await page.evaluate(() => {
    const previous = [...window.fixtureRobot.suction_levels];
    window.fixtureRobot.suction_levels = [];
    window.fixtureCard.hass = window.fixtureHass;
    return previous;
  });
  assert.equal(await power.inputValue(), "");
  assert.equal(await power.isDisabled(), true);
  assert.equal(await page.getByRole("button", { name: "Сухая", exact: true }).isEnabled(), true);
  await page.evaluate((previous) => {
    window.fixtureRobot.suction_levels = previous;
    window.fixtureCard.hass = window.fixtureHass;
  }, levels);
  assert.equal(await power.inputValue(), "");
  assert.equal(await power.isEnabled(), true);
  await power.selectOption("standard");
  evidence.checks.push("Suction capability loss keeps a valid current-power fallback and recovers on restoration");
  log(evidence.checks.at(-1));
}


async function verifyQueueCancellationScope() {
  await page.evaluate(() => {
    const sensor = window.fixtureHass.states["sensor.vacuum_voice"];
    window.queueCancellationBaseline = sensor.attributes;
    window.queueCancellationService = window.fixtureHass.callWS;
    window.queueCancellationCalls = [];
    sensor.attributes = {
      ...sensor.attributes, queue_status: "running", queue_robot_entity_id: "vacuum.first",
      accepted_queue_id: "a".repeat(32),
      queue: ["vacuum.first", "vacuum.fixture", "vacuum.third"].map((robot_entity_id) => ({
        robot_entity_id, target_type: "all", cleaning_mode: "vacuum_only",
      })),
    };
    window.fixtureHass.callWS = async (request) => {
      window.queueCancellationCalls.push(structuredClone(request));
      return { response: { ok: true, message: "Общая очередь отменена." } };
    };
    window.fixtureCard.hass = window.fixtureHass;
  });
  await page.locator("#queue-state").click();
  assert.equal(await page.locator("#active li").count(), 1);
  assert.equal(await page.getByRole("button", { name: "Отменить всю очередь", exact: true }).isVisible(), true);
  assert.match(await page.locator("#cancel-note").textContent(), /все.*пылесосов/i);
  await page.getByRole("button", { name: "Отменить всю очередь", exact: true }).click();
  await page.waitForFunction(() => window.queueCancellationCalls.length === 1 && !window.fixtureCard._busy);
  const calls = await page.evaluate(() => window.queueCancellationCalls);
  assert.equal(calls[0].service, "cancel");
  assert.deepEqual(calls[0].service_data, {
    robot_entity_id: "vacuum.fixture", accepted_queue_id: "a".repeat(32),
  });
  await page.evaluate(() => {
    window.fixtureHass.states["sensor.vacuum_voice"].attributes = window.queueCancellationBaseline;
    window.fixtureHass.callWS = window.queueCancellationService;
    window.fixtureCard.hass = window.fixtureHass;
  });
  evidence.checks.push("A waiting card visibly discloses whole-queue cancellation and keeps the fixed robot guard");
  log(evidence.checks.at(-1));
}

async function verifyTerminalQueueResults() {
  await page.evaluate(() => {
    Object.assign(window.fixtureHass.states["sensor.vacuum_voice"].attributes, {
      queue: [{ robot_entity_id: "vacuum.fixture", target_type: "all", cleaning_mode: "vacuum_only" }],
      queue_robot_entity_id: "vacuum.fixture", queue_status: "running", queue_message: "Выполняется",
    });
    window.fixtureCard.hass = window.fixtureHass;
  });
  assert.equal(await page.locator("#active-section").isVisible(), true);
  for (const status of ["halted", "unconfirmed"]) {
    await page.getByRole("button", { name: "Закрыть", exact: true }).click();
    await page.evaluate((value) => {
      Object.assign(window.fixtureHass.states["sensor.vacuum_voice"].attributes, {
        queue: [], queue_status: value, queue_message: "Результат уборки не подтверждён. План остановлен.",
      });
      window.fixtureCard.hass = window.fixtureHass;
    }, status);
    const summary = status === "halted" ? "План приостановлен" : "Результат не подтверждён";
    assert.ok((await page.locator("#card-state").textContent()).startsWith(summary));
    assert.ok((await page.locator("#open").getAttribute("aria-label")).includes(summary));
    if (status === "unconfirmed") await screenshot("mobile-terminal-compact.png");
    await page.getByRole("button", { name: /Открыть карту уборки/ }).click();
    assert.equal(await page.locator("#active-section").isVisible(), true);
    assert.match(await page.locator("#queue-state").textContent(), /не подтверждён/);
    assert.equal(await page.locator("#cancel").isVisible(), false);
  }
  await page.locator("#queue-state").scrollIntoViewIfNeeded();
  await screenshot("mobile-terminal-result.png");
  await page.evaluate(() => {
    window.fixtureHass.states["sensor.vacuum_voice"].attributes.queue_robot_entity_id = "vacuum.other";
    window.fixtureCard.hass = window.fixtureHass;
  });
  assert.equal(await page.locator("#active-section").isVisible(), false);
  await page.evaluate(() => {
    Object.assign(window.fixtureHass.states["sensor.vacuum_voice"].attributes, {
      queue: [], queue_robot_entity_id: null, queue_status: "idle", queue_message: "",
    });
    window.fixtureCard.hass = window.fixtureHass;
  });
  evidence.checks.push("Closed compact cards and open popups expose halted/unconfirmed results only on the owning vacuum");
  log(evidence.checks.at(-1));
}


async function verifyEngineCancelledResult() {
  const snapshot = engineFixture("vacuum_queue_cancelled.json");
  await page.getByRole("button", { name: "Закрыть", exact: true }).click();
  await page.evaluate((data) => {
    const hass = window.fixtureHass, sensor = hass.states["sensor.vacuum_voice"];
    window.cancelledEngineBaseline = { attributes: sensor.attributes, vacuum: hass.states["vacuum.fixture"] };
    sensor.attributes = { ...sensor.attributes, ...structuredClone(data) };
    hass.states["vacuum.fixture"] = { ...hass.states["vacuum.fixture"], state: "cleaning" };
    window.fixtureCard.hass = hass;
  }, snapshot);
  assert.ok((await page.locator("#card-state").textContent()).startsWith("План отменён · Убирает"));
  assert.match(await page.locator("#open").getAttribute("aria-label"), /План отменён/);
  await screenshot("mobile-cancelled-compact.png");
  await page.getByRole("button", { name: /Открыть карту уборки/ }).click();
  assert.equal(await page.locator("#active-section").isVisible(), true);
  assert.equal(await page.locator("#active li").count(), 0);
  assert.equal(await page.locator("#queue-state").textContent(), snapshot.queue_message);
  assert.equal(await page.locator("#cancel").isVisible(), false);
  await page.locator("#queue-state").scrollIntoViewIfNeeded();
  await screenshot("mobile-cancelled-result.png");
  await page.evaluate(() => {
    const baseline = window.cancelledEngineBaseline;
    window.fixtureHass.states["sensor.vacuum_voice"].attributes = baseline.attributes;
    window.fixtureHass.states["vacuum.fixture"] = baseline.vacuum;
    window.fixtureCard.hass = window.fixtureHass;
  });
  evidence.checks.push("The actual Engine.cancel synthetic fixture shows an explicit cancelled compact summary and the physical-cleaning distinction");
  log(evidence.checks.at(-1));
}

async function verifySettings() {
  await page.getByRole("button", { name: "Настройки пылесоса", exact: true }).click();
  await page.getByRole("heading", { name: "Настройки пылесоса", exact: true }).waitFor();
  const carpet = page.getByRole("switch", { name: "Усиление на коврах", exact: true });
  assert.equal(await carpet.isChecked(), true);
  await carpet.focus();
  await page.evaluate(() => {
    window.fixtureHass.states["switch.fixture_carpet"].state = "off";
    window.fixtureCard.hass = window.fixtureHass;
  });
  assert.equal(await carpet.isChecked(), false, "Focused switches must show external HA changes");
  const volume = page.getByRole("spinbutton", { name: "Громкость пылесоса", exact: true });
  await volume.focus();
  await page.evaluate(() => {
    window.fixtureHass.states["number.fixture_volume"].state = "75";
    window.fixtureCard.hass = window.fixtureHass;
  });
  assert.equal(await volume.inputValue(), "65", "Focused text edits must not be overwritten");
  await page.getByRole("heading", { name: "Настройки пылесоса", exact: true }).click();
  assert.equal(await volume.inputValue(), "75", "Blur must reconcile deferred external values");
  await page.evaluate(() => {
    window.fixtureHass.states["switch.fixture_carpet"].state = "on";
    window.fixtureHass.states["number.fixture_volume"].state = "65";
    window.fixtureCard.hass = window.fixtureHass;
  });
  assert.deepEqual(await page.evaluate(() => window.fixtureCalls), []);
  evidence.checks.push("Focused switches and deferred text fields reconcile external HA state without sending device commands");
  log(evidence.checks.at(-1));
  const suction = page.getByRole("combobox", { name: "Сила всасывания", exact: true });
  assert.equal(await suction.inputValue(), "standard");
  assert.equal(await suction.locator("option:checked").textContent(), "Обычная");
  await screenshot("mobile-settings.png");
  assert.equal(await page.evaluate(() => window.fixtureRobot.mop_pad_installed), false);
  await page.locator("vacuum-control-settings summary").click();
  await page.getByText("Установлен пакет EN", { exact: true }).waitFor();
  await page.locator("#pack-url").fill("https://fixture.invalid/fixture.pkg");
  await page.locator("#pack-language").fill("101");
  await screenshot("mobile-voice-source.png");
  await page.getByRole("button", { name: "Подготовить пакет", exact: true }).click();
  await page.locator("#prepared-package").waitFor({ state: "visible" });
  const calls = await page.evaluate(() => window.fixtureCalls);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].domain, "vacuum_voice");
  assert.equal(calls[0].service, "prepare_voice_pack");
  assert.equal(await page.getByRole("button", { name: "Установить озвучку", exact: true }).isEnabled(), true);
  await page.locator("#prepared-package").scrollIntoViewIfNeeded();
  await screenshot("mobile-voice-prepared.png");
  await page.locator("#pack-url").fill("https://fixture.invalid/changed.pkg");
  assert.equal(await page.locator("#prepared-package").isVisible(), false);
  assert.match(await page.locator("vacuum-control-settings #message").textContent(), /Подготовьте пакет заново/);
  await page.getByRole("button", { name: "Подготовить пакет", exact: true }).click();
  await page.locator("#prepared-package").waitFor({ state: "visible" });
  await page.locator("#pack-language").fill("102");
  assert.equal(await page.locator("#prepared-package").isVisible(), false);
  assert.match(await page.locator("vacuum-control-settings #message").textContent(), /Подготовьте пакет заново/);
  const preparedCalls = await page.evaluate(() => window.fixtureCalls);
  assert.equal(preparedCalls.length, 2);
  assert.ok(preparedCalls.every((call) => call.service === "prepare_voice_pack"));
  evidence.checks.push("Settings rendering makes no device call; voice preparation is separate from installation and edits invalidate it");
  log(evidence.checks.at(-1));
}

async function verifyDarkTheme() {
  await page.getByRole("button", { name: "Вернуться к карте", exact: true }).click();
  await page.emulateMedia({ colorScheme: "dark" });
  await page.locator("#workspace").evaluate((element) => { element.scrollTop = 0; });
  await verifyLayout();
  evidence.darkTheme = await page.evaluate(() => {
    const root = window.fixtureCard.shadowRoot;
    return {
      page: getComputedStyle(document.body).backgroundColor,
      card: getComputedStyle(root.querySelector("dialog")).backgroundColor,
      text: getComputedStyle(root.querySelector("dialog")).color,
      wetNotice: getComputedStyle(root.querySelector("#wet-requirement")).backgroundColor,
    };
  });
  await screenshot("mobile-dark-popup.png");
  await page.getByRole("button", { name: "Настройки пылесоса", exact: true }).click();
  await screenshot("mobile-dark-settings.png");
  await page.getByRole("button", { name: "Вернуться к карте", exact: true }).click();
  await page.getByRole("button", { name: "Закрыть", exact: true }).click();
  await screenshot("mobile-dark-compact-card.png");
  evidence.checks.push("Dark-theme compact card, map popup and settings captured with the same mobile layout checks");
  log(evidence.checks.at(-1));
}


async function verifySectionsGridSizing() {
  const defaults = await page.evaluate(async () => {
    const card = window.fixtureCard, parent = card.parentNode, following = card.nextSibling;
    const grid = document.createElement("div"), holder = document.createElement("div");
    const next = document.createElement("div");
    // Match HA Sections: automatic tracks; fixed height only for numeric row options.
    grid.style.cssText = "display:grid;grid-template-columns:repeat(12,minmax(0,1fr));grid-auto-rows:auto;row-gap:8px;column-gap:8px";
    holder.style.position = "relative";
    next.style.cssText = "grid-column:span 12;height:56px;background:#dae6e8";
    next.textContent = "Следующая карточка";
    parent.insertBefore(grid, card);
    holder.append(card); grid.append(holder, next);
    const apply = (options) => {
      holder.style.gridColumn = "span " + (options.columns === "full" ? 12 : options.columns ?? 12);
      holder.style.gridRow = "span " + (typeof options.rows === "number" ? options.rows : 1);
      holder.style.height = typeof options.rows === "number" ? (options.rows * 64 - 8) + "px" : "";
    };
    const measure = () => {
      const compact = card.shadowRoot.querySelector("#open").getBoundingClientRect();
      const frame = holder.getBoundingClientRect(), sibling = next.getBoundingClientRect();
      return { reservedHeight: frame.height, compactHeight: compact.height,
        compactBottom: compact.bottom, nextTop: sibling.top, overlap: Math.max(0, compact.bottom - sibling.top) };
    };
    window.gridSizingFixture = { card, parent, following, grid, apply, measure };
    const options = card.getGridOptions();
    apply(options); await new Promise(requestAnimationFrame);
    return { options, ...measure() };
  });
  assert.ok(defaults.compactBottom <= defaults.nextTop + .5, "Default added cards must not overlap the following Sections row");
  await screenshot("mobile-sections-default-grid.png");
  const configured = await page.evaluate(async () => {
    const fixture = window.gridSizingFixture;
    fixture.apply({ ...fixture.card.getGridOptions(), columns: 12, rows: "auto" });
    await new Promise(requestAnimationFrame);
    return fixture.measure();
  });
  assert.ok(configured.compactBottom <= configured.nextTop + .5, "Configured automatic height must remain safe");
  await page.evaluate(() => {
    const fixture = window.gridSizingFixture;
    fixture.parent.insertBefore(fixture.card, fixture.following);
    fixture.grid.remove(); delete window.gridSizingFixture;
  });
  evidence.sectionsGridSizing = { defaults, configuredRowsAuto: configured };
  evidence.checks.push("Default added cards and explicitly configured automatic-height cards fit the native Sections row contract");
  log(evidence.checks.at(-1));
}

async function main() {
  log("Starting synthetic mobile browser evidence; log=" + logPath);
  const url = await startServer();
  browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({
    viewport: evidence.viewport, deviceScaleFactor: 1, isMobile: true, hasTouch: true,
    locale: "ru-RU",
  });
  page = await context.newPage();
  page.on("pageerror", (error) => { pageErrors.push(error.message); log("Page error: " + error.message); });
  await page.goto(url);
  await page.getByRole("button", { name: /Открыть карту уборки/ }).waitFor();
  assert.equal(await page.locator("#card-title").textContent(), "Колян");
  await screenshot("mobile-compact-card.png");
  await verifySectionsGridSizing();
  await page.getByRole("button", { name: /Открыть карту уборки/ }).click();
  await page.getByRole("button", { name: "Добавить Кухня в план", exact: true }).waitFor();
  assert.equal(await page.locator("#popup-title").textContent(), "Колян");
  assert.equal(await page.locator("#floor").textContent(), "Этаж 1");
  assert.equal(await page.getByRole("button", { name: "Влажная", exact: true }).isEnabled(), false);
  await page.getByText("Для влажной уборки установите моющие насадки", { exact: false }).waitFor();
  await verifyLayout();
  await screenshot("mobile-empty-plan.png");
  const cdp = await context.newCDPSession(page);
  await verifyUntouchedPower();
  await verifyAccessibleRoomActivation();
  await verifyPinch(cdp);
  await verifyOrder(cdp);
  await verifyKeyboardZone();
  await verifyStableZoneNames();
  await verifyInterleavedZoneOrder();
  await verifyDraftRebuildCancelsDrag();
  await verifyZonePreviewRollback();
  await verifyClearCancelsRoomGestures();
  await verifyResetCancelsZoneGesture();
  await verifySuctionFallback();
  await verifyAcceptedZoneHandoff();
  await verifyQueueCancellationScope();
  await verifyTerminalQueueResults();
  await verifyEngineCancelledResult();
  assert.deepEqual(await page.evaluate(() => window.fixtureCalls), []);
  await verifySettings();
  await verifyDarkTheme();
  assert.deepEqual(pageErrors, []);
  evidence.commit = execFileSync("git", ["rev-parse", "HEAD"], { cwd: root, encoding: "utf8" }).trim();
  evidence.sources = Object.fromEntries(files.map((name) => [
    name, crypto.createHash("sha256").update(fs.readFileSync(path.join(root, "www/vacuum-control", name))).digest("hex"),
  ]));
  evidence.elapsed_ms = Date.now() - started;
  fs.writeFileSync(path.join(output, "evidence.json"), JSON.stringify(evidence, null, 2) + "\n");
  log("All browser checks passed");
}

main().catch(async (error) => {
  process.exitCode = 1;
  log("FAILED " + error.stack);
  if (page) await page.screenshot({ path: path.join(output, "failure.png") }).catch(() => {});
}).finally(async () => {
  if (browser) await browser.close();
  if (server) await new Promise((resolve) => server.close(resolve));
  log("Completed rc=" + (process.exitCode || 0) + " elapsed_ms=" + (Date.now() - started) + " log=" + logPath);
  fs.copyFileSync(logPath, path.join(output, "browser.log"));
});
