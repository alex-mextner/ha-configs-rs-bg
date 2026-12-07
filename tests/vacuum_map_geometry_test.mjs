import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFile} from "node:fs/promises";
import test from "node:test";

const source = await readFile(new URL("../www/vacuum-control/vacuum-map-geometry.js", import.meta.url), "utf8");
const map = await import("data:text/javascript;base64," + Buffer.from(source).toString("base64"));

// Synthetic cells only: room 3 surrounds room 2's bounding box, without owning
// any of its cells. Room 1 has a hole; room 5 has diagonal and disconnected cells.
const rows = [
  [1,1,1,0,3,3,3,3,0,0],
  [1,0,1,0,3,2,2,3,0,5],
  [1,1,1,0,3,2,2,3,5,0],
  [0,0,0,0,3,3,3,3,0,0],
  [0,0,0,0,0,0,0,0,5,5],
];
function fixture(rotation = 0) {
  const width = rows[0].length, height = rows.length, data = {};
  const mask = new Uint8Array(width * height);
  rows.forEach((row, imageY) => row.forEach((id, x) => {
    if (!id) return;
    const y = height - imageY - 1;
    (data[id] ||= []).push(x, y, 1);
    mask[x * height + y] = id;
  }));
  const robot = {
    entity_id:"vacuum.fixture", map_id:"7:mask-a", source_map_id:"7",
    map_data_url:"/api/camera_map_data_proxy/camera.fixture_map_1?saved=true&index=1",
    map_mask:{width,height,grid_size:50,left:-25,top:-25,original_left:0,original_top:0,rotation,
      sha256:createHash("sha256").update(mask).digest("hex")},
    rooms:[{id:1,name:"Room one"},{id:2,name:"Toilet"},{id:3,name:"Hallway"},{id:5,name:"Room five"}],
  };
  return {robot,data:{map_id:7,saved_map:true,size:[-25,-25,0,0,width,height,50,rotation],data,
    segments:robot.rooms.map((room) => [room.id,250,100])}};
}

function signedArea(ring) {
  return ring.reduce((sum, p, i) => {
    const q = ring[(i+1)%ring.length];return sum+p[0]*q[1]-q[0]*p[1];
  },0)/2;
}

test("mask digest agrees with the standard implementation, including partial blocks", () => {
  for (const bytes of [new Uint8Array(),new TextEncoder().encode("abc"),Uint8Array.from({length:1025},(_,i)=>i%251)]) {
    assert.equal(map.maskSha256(bytes),createHash("sha256").update(bytes).digest("hex"));
  }
});

test("exact masks keep concave rooms, holes and diagonal components separate at every rotation", () => {
  for (const rotation of [0,90,180,270]) {
    const {robot,data} = fixture(rotation);
    const geometry = map.geometryFromMapData(data,robot);
    const projection = map.calibrationFromGeometry(geometry);
    rows.forEach((row,imageY) => row.forEach((id,x) => {
      const point = projection.vacuumToMap([x*50,(rows.length-imageY-1)*50]);
      assert.equal(map.roomAtPoint(geometry,...point)?.segment_id || 0,id,`${rotation}: ${x},${imageY}`);
    }));
    for (const room of geometry.rooms) {
      assert.equal(Math.abs(room.rings.reduce((sum,ring)=>sum+signedArea(ring),0)),room.cell_count);
      assert.equal(map.roomAtPoint(geometry,...room.label_point)?.segment_id,room.segment_id);
      assert.match(map.roomPath(room),/^M/);
    }
    assert.equal(geometry.rooms.find((room)=>room.segment_id===1).rings.length,2);
    assert.equal(geometry.rooms.find((room)=>room.segment_id===5).rings.length,3);
    assert.equal(map.roomAtPoint(geometry,-1,-1),null);
    for (const point of [[0,0],[-125,75],[275,150]]) {
      const roundtrip = projection.mapToVacuum(projection.vacuumToMap(point));
      roundtrip.forEach((value,i)=>assert.ok(Math.abs(value-point[i])<1e-8));
    }
  }
});

test("walls are drawn separately and never become a clickable room", () => {
  const {robot,data} = fixture();
  data.data[101] = [3,0,1];
  const mask = new Uint8Array(50);
  for (const [id,runs] of Object.entries(data.data)) {
    for(let i=0;i<runs.length;i+=3) mask[runs[i]*5+runs[i+1]]=Number(id);
  }
  robot.map_mask.sha256=createHash("sha256").update(mask).digest("hex");
  const geometry=map.geometryFromMapData(data,robot);
  const point=map.calibrationFromGeometry(geometry).vacuumToMap([150,0]);
  assert.equal(map.roomAtPoint(geometry,...point),null);
  assert.ok(geometry.wall_rings.length);
});

test("a changed mask with the same map id is refused before exposing targets", () => {
  const {robot,data} = fixture();
  data.data[2][0] += 1;
  assert.throws(()=>map.geometryFromMapData(data,robot));
  const other=fixture();
  other.data.map_id=8;
  assert.throws(()=>map.geometryFromMapData(other.data,other.robot),/Карта изменилась/);
  const missing=fixture();missing.robot.rooms.push({id:99,name:"Not a real segment"});
  assert.throws(()=>map.geometryFromMapData(missing.data,missing.robot),/Состав комнат/);
});

test("matching cells cannot authorize a shifted or rotated coordinate frame", () => {
  for (const index of [0,1,2,3,7]) {
    const {robot,data} = fixture();
    data.size[index] += index === 7 ? 90 : 1000;
    assert.throws(()=>map.geometryFromMapData(data,robot),/Карта обновилась/);
  }
  const missing=fixture();delete missing.robot.map_mask.left;
  assert.throws(()=>map.geometryFromMapData(missing.data,missing.robot),/Карта обновилась/);
});

test("authorized saved-map requests are cached by verified map identity without polling", async () => {
  const {robot,data} = fixture();let calls=0;
  const hass={connection:{},async fetchWithAuth(url){calls++;assert.match(url,/saved=true&index=1&v=7%3A/);return {ok:true,async json(){return data;}};}};
  const [first,second]=await Promise.all([map.loadGeometry(hass,robot),map.loadGeometry(hass,robot)]);
  assert.equal(first,second);assert.equal(calls,1);
  await map.loadGeometry(hass,{...robot,map_id:"7:mask-b"});assert.equal(calls,2);
  await assert.rejects(map.loadGeometry(hass,{...robot,map_data_url:"https://elsewhere.invalid/"}));
});

for (const phase of ["response", "body"]) {
  test("map read deadline aborts a stalled " + phase + " and allows the same map to recover", async (t) => {
    const { robot, data } = fixture();
    let expire, timerClears = 0, calls = 0, bodyReads = 0, firstSignal;
    t.mock.method(globalThis, "setTimeout", (callback, milliseconds) => {
      assert.ok(milliseconds > 0 && milliseconds <= 30000);
      expire = callback;
      return 1;
    });
    t.mock.method(globalThis, "clearTimeout", () => { timerClears += 1; });
    const never = new Promise(() => {});
    const hass = { connection: {}, async fetchWithAuth(_url, options) {
      calls += 1;
      if (calls === 1) {
        firstSignal = options?.signal;
        if (phase === "response") return never;
        return { ok: true, json() { bodyReads += 1; return never; } };
      }
      return { ok: true, async json() { return data; } };
    } };
    const first = map.loadGeometry(hass, robot);
    const shared = map.loadGeometry(hass, robot);
    await Promise.resolve();
    assert.equal(calls, 1);
    assert.equal(typeof expire, "function", "Every map read must have a bounded deadline");
    if (phase === "body") assert.equal(bodyReads, 1);
    const rejected = Promise.all([
      assert.rejects(first, /дождаться данных карты/),
      assert.rejects(shared, /дождаться данных карты/),
    ]);
    expire();
    await rejected;
    assert.equal(firstSignal.aborted, true);
    assert.equal(timerClears, 1);
    const recovered = await map.loadGeometry(hass, robot);
    assert.equal(recovered.rooms.length, robot.rooms.length);
    assert.equal(calls, 2);
    assert.equal(timerClears, 2);
    assert.equal(await map.loadGeometry(hass, robot), recovered);
    assert.equal(calls, 2);
  });
}

test("an older map deadline cannot evict a newer verified request with the same key", async (t) => {
  const { robot, data } = fixture();
  const callbacks = new Map();
  let timerId = 0, calls = 0;
  t.mock.method(globalThis, "setTimeout", (callback) => {
    callbacks.set(++timerId, callback);
    return timerId;
  });
  t.mock.method(globalThis, "clearTimeout", (id) => callbacks.delete(id));
  const hass = { connection: {}, async fetchWithAuth() {
    calls += 1;
    return calls === 1 ? new Promise(() => {}) : { ok: true, async json() { return data; } };
  } };
  const stalled = map.loadGeometry(hass, robot);
  const expireOld = callbacks.get(1);
  assert.equal(typeof expireOld, "function");
  const rejected = assert.rejects(stalled, /дождаться данных карты/);
  for (let index = 0; index < 8; index += 1) {
    await map.loadGeometry(hass, { ...robot, map_id: "7:other-" + index });
  }
  const current = await map.loadGeometry(hass, robot);
  assert.equal(calls, 10);
  expireOld();
  await rejected;
  assert.equal(await map.loadGeometry(hass, robot), current);
  assert.equal(calls, 10);
});

test("verified map retry bypasses an immutable rejected HTTP response at the same URL", async () => {
  const { robot, data } = fixture();
  const changed = structuredClone(data);
  changed.size[7] = 90;
  let networkPayload = changed;
  const httpCache = new Map(), requests = [];
  const hass = { connection: {}, async fetchWithAuth(url, options = {}) {
    requests.push({ url, cache: options.cache });
    let payload = networkPayload;
    if (options.cache !== "no-store") {
      if (httpCache.has(url)) payload = httpCache.get(url);
      else httpCache.set(url, payload);
    }
    return { ok: true, async json() { return structuredClone(payload); } };
  } };
  await assert.rejects(map.loadGeometry(hass, robot), /Карта обновилась/);
  networkPayload = data;
  const recovered = await map.loadGeometry(hass, robot);
  assert.equal(recovered.rooms.length, robot.rooms.length);
  assert.equal(requests.length, 2);
  assert.equal(requests[0].url, requests[1].url);
  assert.ok(requests.every((request) => request.cache === "no-store"));
});

test("verified map reads reject an API fallback without request cache and abort controls", async () => {
  const { robot, data } = fixture();
  let apiCalls = 0;
  const hass = { connection: {}, async callApi() { apiCalls += 1; return data; } };
  await assert.rejects(map.loadGeometry(hass, robot), /авторизованного подключения к карте/);
  assert.equal(apiCalls, 0);
});
