/* Copyright (C) 2026 alex-mextner */
/* Exact Dreame 2.0.3 saved-map cells. No room-box or smoothed polygon fallback. */
const MAX_CELLS = 1_000_000;
const PADDING = 4;
const caches = new WeakMap();
const finite = (value) => typeof value === "number" && Number.isFinite(value);
const key = (x, y) => `${x},${y}`;

function invalid(message = "Геометрия текущей карты недоступна.") {
  throw new Error(message);
}

// SHA-256 also works on a local HTTP HA dashboard without Web Crypto. This
// version check is independent of authentication, which remains HA's own fetch.
export function maskSha256(bytes) {
  const constants = [
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
    0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
    0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
    0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
    0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2,
  ];
  const state = [0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
  const padded = new Uint8Array(Math.ceil((bytes.length + 9) / 64) * 64);
  padded.set(bytes);
  padded[bytes.length] = 128;
  const view = new DataView(padded.buffer);
  view.setUint32(padded.length - 4, bytes.length * 8);
  const rotate = (value, amount) => (value >>> amount) | (value << (32 - amount));
  const words = new Uint32Array(64);
  for (let offset = 0; offset < padded.length; offset += 64) {
    for (let i = 0; i < 16; i += 1) words[i] = view.getUint32(offset + i * 4);
    for (let i = 16; i < 64; i += 1) {
      const a = words[i - 15], b = words[i - 2];
      const s0 = rotate(a, 7) ^ rotate(a, 18) ^ (a >>> 3);
      const s1 = rotate(b, 17) ^ rotate(b, 19) ^ (b >>> 10);
      words[i] = words[i - 16] + s0 + words[i - 7] + s1;
    }
    let [a,b,c,d,e,f,g,h] = state;
    for (let i = 0; i < 64; i += 1) {
      const s1 = rotate(e, 6) ^ rotate(e, 11) ^ rotate(e, 25);
      const t1 = (h + s1 + ((e & f) ^ (~e & g)) + constants[i] + words[i]) >>> 0;
      const s0 = rotate(a, 2) ^ rotate(a, 13) ^ rotate(a, 22);
      const t2 = (s0 + ((a & b) ^ (a & c) ^ (b & c))) >>> 0;
      [a,b,c,d,e,f,g,h] = [(t1+t2)>>>0,a,b,c,(d+t1)>>>0,e,f,g];
    }
    [a,b,c,d,e,f,g,h].forEach((value, i) => { state[i] = (state[i] + value) >>> 0; });
  }
  return state.map((value) => value.toString(16).padStart(8, "0")).join("");
}

function assertSavedMap(data) {
  if (!data || !Array.isArray(data.size) || data.size.length < 8 || !data.data) invalid();
  if (data.empty_map || data.temporary_map || data.recovery_map) invalid();
}

function dimensions(data) {
  assertSavedMap(data);
  const [left, top, original_left, original_top, width, height, grid, rotation] = data.size;
  if (![left, top, original_left, original_top, width, height, grid, rotation].every(finite)) invalid();
  if (!Number.isInteger(width) || !Number.isInteger(height) || width <= 0 || height <= 0) invalid();
  if (width * height > MAX_CELLS || grid <= 0 || grid > 1000) invalid();
  if (![0, 90, 180, 270].includes(rotation)) invalid();
  return {left, top, original_left, original_top, width, height, grid, rotation};
}

function visible(value) {
  return value !== 0 && !(value > 200 && value < 232);
}

function validateRun(source, run) {
  const [x, y, count] = run;
  if (!run.every(Number.isInteger) || x < 0 || y < 0 || y >= source.height ||
      count <= 0 || x + count > source.width) invalid();
  return {x, y, count};
}

function appendRun(source, run, value) {
  const {x, y, count} = validateRun(source, run);
  for (let cx = x; cx < x + count; cx += 1) {
    const index = cx * source.height + y; // NumPy C-order for Dreame's [x, y] array.
    if (source.occupied[index]) invalid("В слоях карты найдены пересекающиеся ячейки.");
    source.occupied[index] = 1;
    source.mask[index] = value;
  }
  if (!visible(value)) return;
  source.minX = Math.min(source.minX, x);
  source.maxX = Math.max(source.maxX, x + count - 1);
  source.minY = Math.min(source.minY, y);
  source.maxY = Math.max(source.maxY, y);
}

function appendLayer(source, layer, runs) {
  const value = Number(layer);
  if (value === 512) return; // Carpet annotation is separate from the segment mask.
  if (!Number.isInteger(value) || value <= 0 || value > 255) invalid();
  if (!Array.isArray(runs) || runs.length % 3 || runs.length > MAX_CELLS * 3) invalid();
  for (let i = 0; i < runs.length; i += 3) appendRun(source, runs.slice(i, i + 3), value);
}

function decode(data) {
  const source = dimensions(data);
  Object.assign(source, {
    mask: new Uint8Array(source.width * source.height),
    occupied: new Uint8Array(source.width * source.height),
    minX: source.width, minY: source.height, maxX: -1, maxY: -1,
  });
  for (const [layer, runs] of Object.entries(data.data)) appendLayer(source, layer, runs);
  if (source.maxX < source.minX || source.maxY < source.minY) invalid();
  delete source.occupied;
  return source;
}

function transform(source) {
  const baseWidth = source.maxX - source.minX + 1 + PADDING * 2;
  const baseHeight = source.maxY - source.minY + 1 + PADDING * 2;
  const rotate = ([x, y]) => {
    switch (source.rotation) {
      case 90: return [y, baseWidth - x];
      case 180: return [baseWidth - x, baseHeight - y];
      case 270: return [baseHeight - y, x];
      default: return [x, y];
    }
  };
  const unrotate = ([x, y]) => {
    switch (source.rotation) {
      case 90: return [baseWidth - y, x];
      case 180: return [baseWidth - x, baseHeight - y];
      case 270: return [y, baseHeight - x];
      default: return [x, y];
    }
  };
  const vacuumToMap = ([x, y]) => rotate([
    (x - source.left) / source.grid - source.minX + PADDING,
    source.maxY + 1 - (y - source.top) / source.grid + PADDING,
  ]);
  const mapToVacuum = (point) => {
    const [x, y] = unrotate(point);
    return [
      source.left + (x + source.minX - PADDING) * source.grid,
      source.top + (source.maxY + 1 - y + PADDING) * source.grid,
    ];
  };
  return {
    baseWidth, baseHeight, rotate, unrotate, vacuumToMap, mapToVacuum,
    width: source.rotation % 180 ? baseHeight : baseWidth,
    height: source.rotation % 180 ? baseWidth : baseHeight,
  };
}

function simplifyCollinear(ring) {
  return ring.filter((point, index) => {
    const prev = ring[(index + ring.length - 1) % ring.length];
    const next = ring[(index + 1) % ring.length];
    return (point[0] - prev[0]) * (next[1] - point[1]) !==
      (point[1] - prev[1]) * (next[0] - point[0]);
  });
}

// Trace the exposed edges of the exact occupied cells. Only collinear vertices
// are removed: corners, holes, narrow corridors and diagonal stair steps remain.
function boundaryEdges(cells) {
  const occupied = new Set(cells.map(([x, y]) => key(x, y)));
  const edges = new Map();
  const add = (x, y, dx, dy, direction) => {
    const start = key(x, y);
    if (!edges.has(start)) edges.set(start, []);
    edges.get(start).push({end: [x + dx, y + dy], direction});
  };
  for (const [x, y] of cells) {
    if (!occupied.has(key(x, y - 1))) add(x, y, 1, 0, 0);
    if (!occupied.has(key(x + 1, y))) add(x + 1, y, 0, 1, 1);
    if (!occupied.has(key(x, y + 1))) add(x + 1, y + 1, -1, 0, 2);
    if (!occupied.has(key(x - 1, y))) add(x, y + 1, 0, -1, 3);
  }
  return edges;
}

function takeEdge(options, direction) {
  if (!options?.length) invalid("Контур карты не замкнут.");
  let index = 0;
  if (direction !== null && options.length > 1) {
    const preference = [1, 0, 3, 2];
    index = options.reduce((best, edge, i) =>
      preference.indexOf((edge.direction - direction + 4) % 4) <
      preference.indexOf((options[best].direction - direction + 4) % 4) ? i : best, 0);
  }
  return options.splice(index, 1)[0];
}

function traceRing(edges) {
  const start = edges.keys().next().value;
  let current = start;
  let direction = null;
  const ring = [];
  do {
    const options = edges.get(current);
    const edge = takeEdge(options, direction);
    ring.push(current.split(",").map(Number));
    if (!options.length) edges.delete(current);
    current = key(...edge.end);
    direction = edge.direction;
  } while (current !== start);
  return simplifyCollinear(ring);
}

export function cellRings(cells) {
  const edges = boundaryEdges(cells);
  const rings = [];
  while (edges.size) {
    const ring = traceRing(edges);
    if (ring.length >= 4) rings.push(ring);
  }
  return rings;
}

function boundaryDistances(cells, lookup, width, height, id) {
  // City-block distance from walls gives an interior label even for a concave
  // room whose bounding-box centre falls in another segment or outside the map.
  const distance = new Uint16Array(width * height);
  const queue = new Uint32Array(cells.length);
  let start = 0, end = 0;
  const same = (x, y) => x >= 0 && y >= 0 && x < width && y < height && lookup[y * width + x] === id;
  for (const [x, y] of cells) {
    if (!same(x-1,y) || !same(x+1,y) || !same(x,y-1) || !same(x,y+1)) {
      const index = y * width + x; distance[index] = 1; queue[end++] = index;
    }
  }
  while (start < end) {
    const index = queue[start++], x = index % width, y = Math.floor(index / width);
    for (const [nx, ny] of [[x-1,y],[x+1,y],[x,y-1],[x,y+1]]) {
      const next = ny * width + nx;
      if (same(nx,ny) && !distance[next]) {
        distance[next] = distance[index] + 1; queue[end++] = next;
      }
    }
  }
  return distance;
}

function interiorLabel(cells, nativePoint, lookup, width, height, id) {
  const distance = boundaryDistances(cells, lookup, width, height, id);
  const middle = nativePoint || [
    cells.reduce((sum, p) => sum + p[0] + 0.5, 0) / cells.length,
    cells.reduce((sum, p) => sum + p[1] + 0.5, 0) / cells.length,
  ];
  let best = cells[0], score = -1, tie = Infinity;
  for (const [x, y] of cells) {
    const value = distance[y * width + x];
    const delta = (x + 0.5 - middle[0]) ** 2 + (y + 0.5 - middle[1]) ** 2;
    if (value > score || (value === score && delta < tie)) {
      best = [x, y]; score = value; tie = delta;
    }
  }
  return [best[0] + 0.5, best[1] + 0.5];
}

function verifiedSource(data, robot) {
  const sourceId = data?.saved_map_id ?? data?.map_id;
  if (!robot?.map_id || String(sourceId) !== String(robot.source_map_id)) {
    invalid("Карта изменилась. Выберите цели заново.");
  }
  const source = decode(data);
  const expected = robot.map_mask;
  const frame = {
    left: source.left, top: source.top, original_left: source.original_left,
    original_top: source.original_top, rotation: source.rotation,
    width: source.width, height: source.height, grid_size: source.grid,
  };
  if (!expected || Object.entries(frame).some(([field, value]) => expected[field] !== value) ||
      expected.sha256 !== maskSha256(source.mask)) {
    invalid("Карта обновилась. Дождитесь новой геометрии.");
  }
  return source;
}

function collectCell(layers, cell, value, width) {
  if ((value > 100 && value < 200) || value === 255 || value === 251) {
    layers.walls.push(cell);
    return;
  }
  layers.floor.push(cell);
  if (layers.byId.has(value)) {
    layers.byId.get(value).push(cell);
    layers.lookup[cell[1] * width + cell[0]] = value;
  }
}

function collectLayers(source, projection, rooms) {
  const layers = {
    lookup: new Uint16Array(projection.baseWidth * projection.baseHeight),
    byId: new Map(rooms.map((room) => [Number(room.id), []])),
    floor: [], walls: [],
  };
  for (let x = source.minX; x <= source.maxX; x += 1) {
    for (let y = source.minY; y <= source.maxY; y += 1) {
      const value = source.mask[x * source.height + y];
      if (!visible(value)) continue;
      const cell = [x - source.minX + PADDING, source.maxY - y + PADDING];
      collectCell(layers, cell, value, projection.baseWidth);
    }
  }
  return layers;
}

function projectedRooms(data, layers, projection) {
  const native = new Map((data.segments || []).filter(Array.isArray).map((room) => [room[0], room]));
  const rooms = [];
  for (const [segment_id, cells] of layers.byId) {
    if (!cells.length || !native.has(segment_id)) invalid("Состав комнат изменился. Выберите цели заново.");
    const segment = native.get(segment_id);
    const nativePoint = finite(segment[1]) && finite(segment[2]) ?
      projection.unrotate(projection.vacuumToMap([segment[1], segment[2]])) : null;
    rooms.push({
      segment_id,
      rings: cellRings(cells).map((ring) => ring.map(projection.rotate)),
      label_point: projection.rotate(interiorLabel(cells, nativePoint, layers.lookup,
        projection.baseWidth, projection.baseHeight, segment_id)),
      cell_count: cells.length,
    });
  }
  return rooms;
}

function areaPolygon(values, projection) {
  if (!Array.isArray(values) || values.length < 8 || !values.slice(0,8).every(finite)) return [];
  return Array.from({length:4}, (_, i) => projection.vacuumToMap(values.slice(i*2,i*2+2)));
}

function mapAnnotations(data, projection) {
  const polygon = (values) => areaPolygon(values, projection);
  const charger = data.charger_position;
  return {
    no_go_rings: (data.no_go || []).map(polygon).filter((ring) => ring.length),
    no_mop_rings: (data.no_mop || []).map(polygon).filter((ring) => ring.length),
    charger_point: Array.isArray(charger) && charger.slice(0,2).every(finite) ?
      projection.vacuumToMap(charger) : null,
  };
}

export function geometryFromMapData(data, robot) {
  const source = verifiedSource(data, robot);
  const projection = transform(source);
  const layers = collectLayers(source, projection, robot.rooms || []);
  const geometry = {
    source: "dreame_segment_mask", map_id: robot.map_id, source_map_id: String(robot.source_map_id),
    width: projection.width, height: projection.height,
    rooms: projectedRooms(data, layers, projection),
    floor_rings: cellRings(layers.floor).map((ring) => ring.map(projection.rotate)),
    wall_rings: cellRings(layers.walls).map((ring) => ring.map(projection.rotate)),
    ...mapAnnotations(data, projection),
    calibration_points: [[0,0],[1000,0],[0,1000]].map((point) => {
      const map = projection.vacuumToMap(point);
      return {vacuum:{x:point[0],y:point[1]},map:{x:map[0],y:map[1]}};
    }),
  };
  Object.defineProperty(geometry, "_projection", {value: projection});
  Object.defineProperty(geometry, "_lookup", {value: layers.lookup});
  return geometry;
}

export function roomPath(roomOrRings) {
  const rings = Array.isArray(roomOrRings) ? roomOrRings : roomOrRings?.rings;
  return (rings || []).map((ring) => ring.length < 3 ? "" :
    `M${ring.map((point) => point.join(",")).join("L")}Z`).join("");
}

export function roomAtPoint(geometry, x, y) {
  if (!geometry?._projection || !geometry?._lookup || !finite(x) || !finite(y)) return null;
  const [u, v] = geometry._projection.unrotate([x, y]);
  const width = geometry._projection.baseWidth, height = geometry._projection.baseHeight;
  if (u < 0 || v < 0 || u >= width || v >= height) return null;
  const id = geometry._lookup[Math.floor(v) * width + Math.floor(u)];
  return geometry.rooms.find((room) => room.segment_id === id) || null;
}

export function calibrationFromGeometry(geometry) {
  if (!geometry?._projection) return null;
  return {
    mapToVacuum: geometry._projection.mapToVacuum,
    vacuumToMap: geometry._projection.vacuumToMap,
  };
}


async function readMapData(hass, url) {
  const controller = new AbortController();
  let timer;
  const deadline = new Promise((_, reject) => {
    timer = setTimeout(() => {
      reject(new Error("Не удалось дождаться данных карты. Повторите загрузку."));
      controller.abort();
    }, 15_000);
  });
  try {
    const request = (async () => {
      if (typeof hass.fetchWithAuth === "function") {
        const response = await hass.fetchWithAuth(url, { signal: controller.signal });
        if (!response.ok) invalid("Home Assistant не предоставил данные карты.");
        return response.json();
      }
      if (typeof hass.callApi === "function") return hass.callApi("GET", url.slice(5));
      invalid("Нет авторизованного подключения к карте.");
    })();
    // The deadline also settles a stalled body reader that ignores AbortSignal.
    return await Promise.race([request, deadline]);
  } finally {
    clearTimeout(timer);
  }
}

export async function loadGeometry(hass, robot) {
  if (!robot?.map_id || !robot.map_mask?.sha256 ||
      !/^\/api\/camera_map_data_proxy\/camera\.[a-z0-9_]+\?saved=true&index=[1-9][0-9]*$/.test(robot.map_data_url || "")) {
    invalid("Нет достоверной геометрии выбранной карты.");
  }
  const owner = hass.connection || hass;
  let cache = caches.get(owner);
  if (!cache) { cache = new Map(); caches.set(owner, cache); }
  const identity = `${robot.entity_id}:${robot.map_id}`;
  if (cache.has(identity)) return cache.get(identity);
  const url = `${robot.map_data_url}&v=${encodeURIComponent(robot.map_id)}`;
  const promise = readMapData(hass, url).then((data) => geometryFromMapData(data, robot));
  cache.set(identity, promise);
  while (cache.size > 8) cache.delete(cache.keys().next().value);
  try { return await promise; }
  catch (error) {
    if (cache.get(identity) === promise) cache.delete(identity);
    throw error;
  }
}
