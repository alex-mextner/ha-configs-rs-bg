/** Pure draft, launch and gesture contracts. No Home Assistant calls live here. */
export const MODES = Object.freeze({
  vacuum_only: "Сухая уборка",
  vacuum_and_mop: "Влажная уборка",
});
export const MAX_TASKS = 10;
export const SUCTION_LABELS = Object.freeze({
  quiet: "Тихая", standard: "Обычная", strong: "Сильная", turbo: "Турбо",
});

export function floorLabel(value) {
  const label = String(value ?? "").trim();
  return /^-?\d+$/.test(label) ? "Этаж " + label : label;
}

export function modeAvailable(robot, mode) {
  return Object.hasOwn(MODES, mode) && Array.isArray(robot?.modes) && robot.modes.includes(mode);
}

export function mapIdentity(robot) {
  const value = robot?.map_id;
  return typeof value === "string" || typeof value === "number" ? String(value) : "";
}

export function normalizeZone(value) {
  if (!Array.isArray(value) || value.length !== 4 ||
      !value.every((n) => typeof n === "number" && Number.isFinite(n))) {
    throw new Error("Зона должна содержать четыре координаты.");
  }
  const [x0, y0, x1, y1] = value.map(Math.round);
  if (x0 === x1 || y0 === y1) throw new Error("Увеличьте зону уборки.");
  return [Math.min(x0, x1), Math.min(y0, y1), Math.max(x0, x1), Math.max(y0, y1)];
}

/** A draft has targets only; Dry/Wet chooses the mode for the complete plan. */
export function draftTarget(robot, targetType, value) {
  if (!/^vacuum\.[a-z0-9_]+$/.test(robot?.entity_id ?? "")) {
    throw new Error("Пылесос пока не подключён.");
  }
  if (!["all", "segments", "zone"].includes(targetType)) {
    throw new Error("Этот тип уборки не поддерживается.");
  }
  const task = { robot_entity_id: robot.entity_id, target_type: targetType };
  const identity = mapIdentity(robot);
  if (!identity) throw new Error("Дождитесь загрузки текущей карты.");
  task.expected_map_id = identity;
  if (targetType === "segments") {
    const id = Number(value);
    if (!Number.isInteger(id) || id <= 0 ||
        !(robot.rooms ?? []).some((room) => Number(room.id) === id)) {
      throw new Error("Выбранная комната отсутствует на текущей карте.");
    }
    task.segments = [id];
  }
  if (targetType === "zone") task.zone = [normalizeZone(value)];
  return task;
}

export function baseTask(robot, mode, targetType) {
  if (!modeAvailable(robot, mode)) {
    throw new Error("Этот режим сейчас недоступен. Проверьте насадки и состояние пылесоса.");
  }
  const task = draftTarget(robot, "all");
  task.target_type = targetType;
  task.cleaning_mode = mode;
  return task;
}

export function tasksFromSelection(robot, mode, targetType, selection) {
  if (!Array.isArray(selection) || !selection.length || selection.length > MAX_TASKS) {
    throw new Error("Выберите от 1 до 10 комнат или зон.");
  }
  if (!["segments", "zone"].includes(targetType)) throw new Error("Этот тип выбора не поддерживается.");
  if (!modeAvailable(robot, mode)) throw new Error("Этот режим сейчас недоступен.");
  return selection.map((value) => ({ ...draftTarget(robot, targetType, value), cleaning_mode: mode }));
}

export function targetIsFresh(task, robot) {
  if (!robot || task?.robot_entity_id !== robot.entity_id ||
      !task.expected_map_id || task.expected_map_id !== mapIdentity(robot)) return false;
  if (task.target_type === "all") return true;
  if (task.target_type === "segments") {
    const ids = new Set((robot.rooms ?? []).map((room) => Number(room.id)));
    return Array.isArray(task.segments) && task.segments.length === 1 &&
      Number.isInteger(task.segments[0]) && ids.has(task.segments[0]);
  }
  if (task.target_type === "zone") {
    try {
      return Array.isArray(task.zone) && task.zone.length === 1 &&
        normalizeZone(task.zone[0]).every((value, index) => value === task.zone[0][index]);
    } catch { return false; }
  }
  return false;
}

export function taskIsFresh(task, robots) {
  const robot = robots.find((item) => item.entity_id === task?.robot_entity_id);
  return targetIsFresh(task, robot) && modeAvailable(robot, task.cleaning_mode) &&
    (!task.suction_level || (robot.suction_levels ?? []).includes(task.suction_level));
}

function zoneDisplay(entry) {
  const zone_id = entry?.id == null ? "" : String(entry.id);
  const zone_name = typeof entry?.label === "string" ? entry.label.trim() : "";
  if (!/^[A-Za-z0-9_.:-]{1,128}$/.test(zone_id) || !zone_name ||
      [...zone_name].length > 80 || /[\p{C}\p{Z}]/u.test(zone_name.replaceAll(" ", ""))) {
    throw new Error("У зоны должны быть корректные название и идентификатор.");
  }
  return { zone_id, zone_name };
}

/** Empty means the complete current map; every other entry stays a separate job. */
export function launchTasks(robot, mode, draft, suctionLevel = "") {
  if (!modeAvailable(robot, mode)) throw new Error("Этот режим сейчас недоступен.");
  if (!Array.isArray(draft) || draft.length > MAX_TASKS) {
    throw new Error("В одном плане может быть не больше 10 шагов.");
  }
  if (suctionLevel && !(robot.suction_levels ?? []).includes(suctionLevel)) {
    throw new Error("Выбранная мощность больше недоступна.");
  }
  const targets = draft.length ? draft.map((item) => item.task) : [draftTarget(robot, "all")];
  if (!targets.every((task) => targetIsFresh(task, robot))) {
    throw new Error("Карта изменилась. Удалите устаревшие шаги и выберите комнаты заново.");
  }
  const zoneIds = new Set(), zoneNames = new Set();
  return targets.map((target, index) => {
    const task = { ...structuredClone(target), cleaning_mode: mode };
    delete task.zone_id; delete task.zone_name;
    if (target.target_type === "zone") {
      const display = zoneDisplay(draft[index]);
      if (zoneIds.has(display.zone_id) || zoneNames.has(display.zone_name)) {
        throw new Error("Названия и идентификаторы зон должны быть уникальными.");
      }
      zoneIds.add(display.zone_id); zoneNames.add(display.zone_name);
      Object.assign(task, display);
    }
    if (suctionLevel) task.suction_level = suctionLevel;
    return task;
  });
}

export function insertDraft(draft, entry, position = draft.length) {
  if (draft.length >= MAX_TASKS) throw new Error("В одном плане может быть не больше 10 шагов.");
  const result = [...draft];
  result.splice(Math.max(0, Math.min(result.length, position)), 0, entry);
  return result;
}

/** position is a gap in the original list (0..length), including the last gap. */
export function moveDraft(draft, from, position) {
  if (!Number.isInteger(from) || from < 0 || from >= draft.length) return [...draft];
  const result = [...draft];
  const [entry] = result.splice(from, 1);
  const gap = Math.max(0, Math.min(draft.length, position));
  result.splice(gap > from ? gap - 1 : gap, 0, entry);
  return result;
}

export function insertionIndex(rows, clientY) {
  const index = rows.findIndex((row) => clientY < row.top + row.height / 2);
  return index < 0 ? rows.length : index;
}

export function fitMapRect(rect, width, height) {
  const scale = Math.min(rect.width / width, rect.height / height);
  return {
    left: rect.left + (rect.width - width * scale) / 2,
    top: rect.top + (rect.height - height * scale) / 2,
    width: width * scale, height: height * scale,
  };
}

export function mapPoint(client, rect, geometry, view) {
  const fitted = fitMapRect(rect, geometry.width, geometry.height);
  return [
    view.x + (client.x - fitted.left) / fitted.width * geometry.width / view.scale,
    view.y + (client.y - fitted.top) / fitted.height * geometry.height / view.scale,
  ];
}

export function clampView(view, geometry) {
  const scale = Math.max(1, Math.min(8, view.scale));
  const width = geometry.width / scale;
  const height = geometry.height / scale;
  return {
    scale,
    x: Math.max(-width * .12, Math.min(geometry.width - width * .88, view.x)),
    y: Math.max(-height * .12, Math.min(geometry.height - height * .88, view.y)),
  };
}

export function startPinch(points, rect, geometry, view) {
  const [a, b] = points;
  const center = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
  return {
    distance: Math.max(1, Math.hypot(a.x - b.x, a.y - b.y)),
    anchor: mapPoint(center, rect, geometry, view),
    scale: view.scale,
  };
}

export function updatePinch(start, points, rect, geometry) {
  const [a, b] = points;
  const distance = Math.hypot(a.x - b.x, a.y - b.y);
  const scale = Math.max(1, Math.min(8, start.scale * distance / start.distance));
  const fitted = fitMapRect(rect, geometry.width, geometry.height);
  const center = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
  return clampView({
    scale,
    x: start.anchor[0] - (center.x - fitted.left) / fitted.width * geometry.width / scale,
    y: start.anchor[1] - (center.y - fitted.top) / fitted.height * geometry.height / scale,
  }, geometry);
}

export function zoneToMap(zone, calibration) {
  const [x0, y0, x1, y1] = normalizeZone(zone);
  const points = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    .map((point) => calibration.vacuumToMap(point));
  return [Math.min(...points.map((p) => p[0])), Math.min(...points.map((p) => p[1])),
    Math.max(...points.map((p) => p[0])), Math.max(...points.map((p) => p[1]))];
}

export function zoneToVacuum(zone, calibration) {
  const [x0, y0, x1, y1] = zone;
  const points = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    .map((point) => calibration.mapToVacuum(point));
  return normalizeZone([Math.min(...points.map((p) => p[0])), Math.min(...points.map((p) => p[1])),
    Math.max(...points.map((p) => p[0])), Math.max(...points.map((p) => p[1]))]);
}
