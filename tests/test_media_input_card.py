# Copyright (c) 2026 Alex Mextner.
"""Offline DOM checks for the unified Torrents input and video download queue."""

# Preserve standalone unittest discovery and assertions in the adjacent fixtures.
# ruff: noqa: INP001, PT009, RUF001
from __future__ import annotations

import runpy
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
boundary = types.SimpleNamespace(
    **runpy.run_path(str(Path(__file__).with_name("test_rutracker_focus.py")))
)

SETUP = r"""
const card = document.createElement("media-search-card");
card.setConfig({entry_id:"entry-a"});
const calls = [];
const queue = [];
const hass = {states:{}, async callService(domain, service, data) {
  calls.push({domain,service,data});
  if (!queue.length) throw new Error("Unexpected service: "+service);
  const next = queue.shift();
  return typeof next === "function" ? next() : {response:next};
}};
card.hass = hass;
document.body.append(card);
const tick = () => new Promise(resolve => setImmediate(resolve));
const input = value => {
  const field = card.shadowRoot.getElementById("query");
  field.value = value;
  field.dispatchEvent(new window.Event("input",{bubbles:true}));
};
const submit = () => card.shadowRoot.querySelector("form").dispatchEvent(
  new window.Event("submit",{bubbles:true,cancelable:true})
);
const preview = (id="preview-a") => ({
  ok:true,kind:"video",request_id:id,title:"Example",
  formats:[
    {format_id:"hd",label:"1080p · 2 ГБ",height:1080,filesize:2147483648,preferred:true},
    {format_id:"large",label:"2160p · 16 ГБ",height:2160,filesize:17179869184,preferred:false},
  ],
});
const deferred = () => {
  let resolve, reject;
  const promise = new Promise((yes,no)=>{resolve=yes;reject=no;});
  return {promise,resolve,reject};
};
"""

JOBS_SETUP = r"""
const card = document.createElement("media-video-downloads-card");
card.setConfig({entry_id:"entry-a",refresh_interval:60000});
const calls = [], queue = [];
const hass = {states:{},async callService(domain,service,data) {
  calls.push({domain,service,data});
  if (!queue.length) throw new Error("Unexpected service: "+service);
  const next=queue.shift();
  return typeof next==="function" ? next() : {response:next};
}};
const tick = () => new Promise(resolve=>setImmediate(resolve));
const deferred = () => {
  let resolve,reject;
  const promise=new Promise((yes,no)=>{resolve=yes;reject=no;});
  return {promise,resolve,reject};
};
const job = (title="Example") => ({
  id:"job-a",title,state:"downloading",progress:35,total_bytes:2147483648,
});
const mount = () => {card.hass=hass;document.body.append(card);};
"""


class UnifiedInputTests(unittest.TestCase):
    """Exercise the real custom element with a real DOM and explicit service doubles."""

    run_dom_case = boundary.RealDomFocusTests.run_dom_case

    @classmethod
    def setUpClass(cls) -> None:
        boundary.RealDomFocusTests.setUpClass.__func__(cls)
        cls.card_js = ROOT / "www/community/media-search-card/media-search-card.js"

    def test_dashboard_starts_with_one_unified_input(self) -> None:
        import yaml  # noqa: PLC0415 - same dependency as dashboard validation.

        data = yaml.safe_load((ROOT / "ui-transmission.yaml").read_text())
        cards = data["views"][0]["cards"]
        self.assertEqual(cards[0]["cards"][0]["type"], "custom:media-search-card")
        flattened = [card for stack in cards for card in stack["cards"]]
        types_seen = [card["type"] for card in flattened]
        self.assertEqual(types_seen.count("custom:media-search-card"), 1)
        self.assertNotIn("custom:rutracker-search-card", types_seen)
        self.assertNotIn("custom:transmission-add-card", types_seen)

    def test_enter_searches_titles_and_never_downloads(self) -> None:
        self.run_dom_case(
            SETUP
            + r"""
queue.push({ok:true,kind:"search",status:"done",message:"Найдено: 4"});
input("Example series");submit();await tick();
assert.equal(calls.length,1);
assert.equal(calls[0].domain,"rutracker_transmission");
assert.equal(calls[0].service,"resolve_input");
assert.equal(calls[0].data.input,"Example series");
assert.equal(calls[0].data.media_type,"both");
assert.equal(calls[0].data.entry_id,"entry-a");
assert.equal(calls[0].data.prefer_1080p,true);
assert.equal(calls[0].data.max_size_bytes,10737418240);
assert.match(card.shadowRoot.getElementById("status").textContent,/Найдено: 4/);
assert.equal(card.shadowRoot.querySelectorAll('[data-action="download"]').length,0);
"""
        )

    def test_title_colons_and_mobile_youtube_match_service_classification(self) -> None:
        self.run_dom_case(
            SETUP
            + r"""
const announced=[];
window.addEventListener("media-input-start",event=>announced.push(event.detail));
input("Spider-Man: No Way Home");
assert.equal(card.shadowRoot.getElementById("kind").textContent,"Фильм или сериал");
assert.equal(card.shadowRoot.getElementById("mediaType").hidden,false);
queue.push({ok:true,kind:"search",status:"done"});submit();await tick();
assert.equal(announced.at(-1).mode,"search");
assert.equal(announced.at(-1).query,"Spider-Man: No Way Home");
for (const url of ["m.youtube.com/watch?v=example","music.youtube.com/watch?v=example"]) {
  input(url);
  assert.equal(card.shadowRoot.getElementById("kind").textContent,"YouTube");
  assert.equal(card.shadowRoot.getElementById("mediaType").hidden,true);
  queue.push(preview());submit();await tick();
  assert.equal(announced.at(-1).mode,"link");
}
assert.equal(calls.filter(call=>call.service==="download_video").length,0);
"""
        )

    def test_paste_prepares_video_and_requires_explicit_download(self) -> None:
        self.run_dom_case(
            SETUP
            + r"""
input("https://www.youtube.com/watch?v=example");
assert.equal(calls.length,0);
assert.equal(card.shadowRoot.getElementById("kind").textContent,"YouTube");
queue.push(preview());submit();await tick();
assert.equal(calls.length,1);
const button=card.shadowRoot.querySelector('[data-action="download"]');
assert.ok(button);assert.equal(button.disabled,false);
assert.equal(card.shadowRoot.querySelectorAll("option[value=large]").length,0);
queue.push({ok:true,job:{id:"created"}});
button.click();await tick();
assert.equal(calls.length,2);
assert.equal(calls[1].service,"download_video");
assert.equal(calls[1].data.request_id,"preview-a");
assert.equal(calls[1].data.format_id,"hd");
assert.equal(calls[1].data.allow_other,false);
assert.equal(calls[1].data.entry_id,"entry-a");
assert.match(card.shadowRoot.getElementById("status").textContent,/Добавлено/);
assert.equal(card.shadowRoot.querySelectorAll('[data-action="download"]').length,0);
"""
        )

    def test_magnet_and_topic_prepare_before_bound_add(self) -> None:
        self.run_dom_case(
            SETUP
            + r"""
for (const url of ["magnet:?xt=urn:btih:"+"a".repeat(40),"https://rutracker.org/forum/viewtopic.php?t=123"]) {
  input(url);
  queue.push({ok:true,kind:"torrent",request_id:"torrent-preview",title:"Movie",size_bytes:3000000000});
  submit();await tick();
  assert.equal(calls.at(-1).service,"resolve_input");
  const before=calls.length;
  queue.push({ok:true,title:"Movie"});
  card.shadowRoot.querySelector('[data-action="download"]').click();await tick();
  assert.equal(calls.length,before+1);
  assert.equal(calls.at(-1).service,"add_prepared_torrent");
  assert.equal(calls.at(-1).data.request_id,"torrent-preview");
  assert.equal(calls.at(-1).data.entry_id,"entry-a");
  assert.equal(calls.at(-1).data.paused,false);
}
"""
        )

    def test_late_preview_or_error_cannot_replace_new_query(self) -> None:
        self.run_dom_case(
            SETUP
            + r"""
for (const fails of [false,true]) {
  const old=deferred();queue.push(()=>old.promise);
  input("https://example.org/old");submit();await tick();
  input("https://example.org/new");
  assert.equal(card.shadowRoot.getElementById("submit").disabled,false);
  queue.push(preview("fresh"));submit();await tick();
  if(fails) old.reject(new Error("stale failure"));
  else old.resolve({response:{...preview("old"),title:"stale title"}});
  await tick();
  assert.equal(card._preview.request_id,"fresh");
  assert.doesNotMatch(card.shadowRoot.textContent,/stale/);
  assert.equal(card.shadowRoot.querySelector('[data-action="download"]').disabled,false);
}
"""
        )

    def test_entry_change_invalidates_inflight_preview(self) -> None:
        self.run_dom_case(
            SETUP
            + r"""
const old=deferred();queue.push(()=>old.promise);
input("https://example.org/old");submit();await tick();
card.setConfig({entry_id:"entry-b"});
old.resolve({response:preview("old")});await tick();
assert.equal(card._preview,null);
assert.equal(card.shadowRoot.querySelectorAll('[data-action="download"]').length,0);
queue.push(preview("fresh"));submit();await tick();
assert.equal(calls.at(-1).data.entry_id,"entry-b");
assert.equal(card._preview.request_id,"fresh");
"""
        )

    def test_double_download_and_late_receipt_preserve_new_preview(self) -> None:
        self.run_dom_case(
            SETUP
            + r"""
input("https://example.org/first");queue.push(preview("first"));submit();await tick();
const downloading=deferred();queue.push(()=>downloading.promise);
const button=card.shadowRoot.querySelector('[data-action="download"]');
button.click();button.click();await tick();
assert.equal(calls.filter(call=>call.service==="download_video").length,1);
input("https://example.org/second");queue.push(preview("second"));submit();await tick();
downloading.resolve({response:{ok:true,title:"Old completed request"}});await tick();
assert.equal(card._preview.request_id,"second");
assert.doesNotMatch(card.shadowRoot.getElementById("status").textContent,/Old completed/);
assert.equal(card.shadowRoot.querySelector('[data-action="download"]').disabled,false);
"""
        )

    def test_other_formats_and_untrusted_titles_remain_safe(self) -> None:
        self.run_dom_case(
            SETUP
            + r"""
input("https://example.org/video");
queue.push({...preview(),title:'<img src=x onerror="alert(1)">',formats:[
  {format_id:'other" data-danger="x',label:"<b>Unknown size</b>",height:1080,preferred:false}
]});
submit();await tick();
assert.equal(card.shadowRoot.querySelector('[data-action="download"]').disabled,true);
assert.equal(card.shadowRoot.querySelectorAll("img").length,0);
card.shadowRoot.querySelector('[data-action="variants"]').click();
assert.equal(card.shadowRoot.querySelector('[data-action="download"]').disabled,false);
assert.equal(card.shadowRoot.querySelector("#format option").textContent,"<b>Unknown size</b>");
assert.equal(card.shadowRoot.querySelectorAll("[data-danger]").length,0);
const toggle=card.shadowRoot.querySelector('[data-action="variants"]');
assert.equal(toggle.getAttribute("aria-pressed"),"true");
assert.equal(card.shadowRoot.activeElement,toggle);
queue.push({ok:true,job:{id:"other-created"}});
card.shadowRoot.querySelector('[data-action="download"]').click();await tick();
assert.equal(calls.at(-1).data.allow_other,true);
assert.equal(calls.at(-1).data.format_id,'other" data-danger="x');
"""
        )

    def test_reconnect_reenables_input_and_ignores_detached_request(self) -> None:
        self.run_dom_case(
            SETUP
            + r"""
input("https://example.org/first");
const old=deferred();queue.push(()=>old.promise);submit();await tick();
assert.equal(card.shadowRoot.getElementById("submit").disabled,true);
card.remove();document.body.append(card);
assert.equal(card.shadowRoot.getElementById("query").value,"https://example.org/first");
assert.equal(card.shadowRoot.getElementById("submit").disabled,false);
queue.push(preview("reconnected"));submit();await tick();
old.resolve({response:preview("detached")});await tick();
assert.equal(card._preview.request_id,"reconnected");
assert.equal(card.shadowRoot.getElementById("submit").disabled,false);
assert.equal(calls.filter(call=>call.service==="resolve_input").length,2);
"""
        )

    def test_unrelated_hass_updates_keep_draft_and_keyboard_focus(self) -> None:
        self.run_dom_case(
            SETUP
            + r"""
input("A partly written movie");
const field=card.shadowRoot.getElementById("query");field.focus();field.setSelectionRange(3,8);
card.hass={...hass,states:{"sensor.unrelated":{state:"25"}}};
assert.equal(card.shadowRoot.getElementById("query"),field);
assert.equal(field.value,"A partly written movie");
assert.equal(field.selectionStart,3);assert.equal(field.selectionEnd,8);
assert.equal(card.shadowRoot.activeElement,field);
"""
        )

    def test_service_errors_are_visible_and_new_request_is_enabled(self) -> None:
        self.run_dom_case(
            SETUP
            + r"""
input("https://example.org/video");queue.push({ok:false,error_code:"video_unsupported"});
submit();await tick();
assert.match(card.shadowRoot.getElementById("status").textContent,/Не удалось получить видео/);
assert.equal(card.shadowRoot.getElementById("submit").disabled,false);
assert.equal(card._preview,null);
queue.push({ok:true,kind:"video"});submit();await tick();
assert.match(card.shadowRoot.getElementById("status").textContent,/Не удалось подготовить/);
assert.equal(card.shadowRoot.getElementById("submit").disabled,false);
queue.push({...preview("valid-rows"),formats:[null,{},preview().formats[0]]});submit();await tick();
assert.equal(card.shadowRoot.querySelectorAll("#format option").length,1);
assert.equal(card.shadowRoot.querySelector('[data-action="download"]').disabled,false);
assert.equal(calls.filter(call=>call.service==="download_video").length,0);
"""
        )

    def test_empty_input_or_missing_entry_never_requests_service(self) -> None:
        self.run_dom_case(
            SETUP
            + r"""
submit();await tick();assert.equal(calls.length,0);
card.setConfig({});input("https://example.org/video");submit();await tick();
assert.equal(calls.length,0);
assert.equal(card.shadowRoot.getElementById("submit").disabled,true);
assert.match(card.shadowRoot.getElementById("status").textContent,/не настроена/);
"""
        )

    def test_download_jobs_refresh_immediately_and_coalesce(self) -> None:
        self.run_dom_case(
            JOBS_SETUP
            + r"""
const loading=deferred();queue.push(()=>loading.promise);mount();
card.hass={...hass};card.hass={...hass};await tick();
assert.equal(calls.length,1);assert.equal(calls[0].service,"get_video_downloads");
loading.resolve({response:{ok:true,jobs:[job()]}});await tick();
assert.match(card.shadowRoot.textContent,/Example/);
assert.equal(card.shadowRoot.querySelector("progress").value,35);
const cancel=card.shadowRoot.querySelector("button[data-job]");cancel.focus();
card.hass={...hass,states:{unrelated:{state:"1"}}};
assert.equal(card.shadowRoot.querySelector("button[data-job]"),cancel);
assert.equal(card.shadowRoot.activeElement,cancel);
card.remove();
"""
        )

    def test_completed_download_shows_pending_or_failed_kodi_indexing(self) -> None:
        self.run_dom_case(
            JOBS_SETUP
            + r"""
queue.push({ok:true,jobs:[{...job(),state:"completed",library_status:"pending"}]});
mount();await tick();
assert.match(card.shadowRoot.textContent,/Скачано/);
assert.match(card.shadowRoot.textContent,/Добавляется в Kodi/);
assert.doesNotMatch(card.shadowRoot.textContent,/Готово/);
assert.equal(card.shadowRoot.querySelectorAll("button[data-job],progress").length,0);
queue.push({ok:true,jobs:[{...job(),state:"completed",library_status:"error",library_error:"<b>Kodi недоступен</b>"}]});
await card._refresh();
assert.match(card.shadowRoot.textContent,/Не удалось добавить в Kodi/);
assert.match(card.shadowRoot.textContent,/<b>Kodi недоступен<\/b>/);
assert.equal(card.shadowRoot.querySelectorAll(".job-error b").length,0);
assert.doesNotMatch(card.shadowRoot.textContent,/Готово/);
queue.push({ok:true,jobs:[{...job(),state:"completed",library_status:"indexed"}]});
await card._refresh();
assert.match(card.shadowRoot.textContent,/Готово/);
assert.doesNotMatch(card.shadowRoot.textContent,/Добавляется|Не удалось добавить/);
card.remove();
"""
        )

    def test_late_download_snapshot_cannot_replace_new_entry(self) -> None:
        self.run_dom_case(
            JOBS_SETUP
            + r"""
const old=deferred();queue.push(()=>old.promise);mount();await tick();
queue.push({ok:true,jobs:[job("New entry")]});
card.setConfig({entry_id:"entry-b",refresh_interval:60000});await tick();
old.resolve({response:{ok:true,jobs:[job("Old entry")]}});await tick();
assert.match(card.shadowRoot.textContent,/New entry/);
assert.doesNotMatch(card.shadowRoot.textContent,/Old entry/);
assert.equal(calls.at(-1).data.entry_id,"entry-b");
card.remove();
"""
        )

    def test_cancel_is_scoped_to_entry_even_for_same_job_id(self) -> None:
        self.run_dom_case(
            JOBS_SETUP
            + r"""
queue.push({ok:true,jobs:[job("A")]});mount();await tick();
const cancelA=deferred();queue.push(()=>cancelA.promise);
card.shadowRoot.querySelector("button[data-job]").click();await tick();
queue.push({ok:true,jobs:[job("B")]});
card.setConfig({entry_id:"entry-b",refresh_interval:60000});await tick();
assert.equal(card.shadowRoot.querySelector("button[data-job]").disabled,false);
queue.push({ok:true,job:{...job("B"),state:"cancelled"}},{ok:true,jobs:[{...job("B"),state:"cancelled"}]});
card.shadowRoot.querySelector("button[data-job]").click();await tick();
cancelA.resolve({response:{ok:true}});await tick();
const cancellations=calls.filter(call=>call.service==="cancel_video");
assert.equal(cancellations.length,2);
assert.equal(cancellations[0].data.entry_id,"entry-a");
assert.equal(cancellations[1].data.entry_id,"entry-b");
assert.match(card.shadowRoot.textContent,/Отменено/);
assert.equal(card.shadowRoot.querySelectorAll("button[data-job]").length,0);
card.remove();
"""
        )

    def test_video_category_is_explicit_and_unknown_series_is_disabled(self) -> None:
        self.run_dom_case(
            SETUP
            + r"""
input("https://example.org/video");queue.push(preview());submit();await tick();
assert.equal(card.shadowRoot.getElementById("saveAs").value,"video");
assert.equal(card.shadowRoot.querySelector('#saveAs option[value="series"]').disabled,true);
const saveAs=card.shadowRoot.getElementById("saveAs");saveAs.value="movies";
saveAs.dispatchEvent(new window.Event("change",{bubbles:true}));
queue.push({ok:true,job:{id:"movie"}});
card.shadowRoot.querySelector('[data-action="download"]').click();await tick();
assert.equal(calls.at(-1).data.media_type,"movies");
input("https://example.org/episode");
queue.push({...preview("episode"),media_type:"series",series_available:true});submit();await tick();
assert.equal(card.shadowRoot.getElementById("saveAs").value,"series");
assert.equal(card.shadowRoot.querySelector('#saveAs option[value="series"]').disabled,false);
"""
        )

    def test_failed_initial_poll_does_not_retry_on_every_hass_update(self) -> None:
        self.run_dom_case(
            JOBS_SETUP
            + r"""
queue.push(()=>Promise.reject(new Error("Unavailable")));mount();await tick();
assert.equal(calls.length,1);assert.match(card.shadowRoot.textContent,/Unavailable/);
for(let n=0;n<20;n++)card.hass={...hass,states:{unrelated:{state:String(n)}}};
await tick();assert.equal(calls.length,1);
queue.push({ok:true,jobs:[job("Recovered")]});
window.dispatchEvent(new window.CustomEvent("transmission-refresh"));await tick();
assert.equal(calls.length,2);assert.match(card.shadowRoot.textContent,/Recovered/);
card.remove();
"""
        )

    def test_refresh_events_during_poll_queue_one_followup_without_overlap(
        self,
    ) -> None:
        self.run_dom_case(
            JOBS_SETUP
            + r"""
let active=0,maxActive=0;
const service=hass.callService.bind(hass);
hass.callService=async(...args)=>{
  active++;maxActive=Math.max(active,maxActive);
  try{return await service(...args);}finally{active--;}
};
const old=deferred();queue.push(()=>old.promise);mount();await tick();
for(let n=0;n<10;n++)window.dispatchEvent(new window.CustomEvent("transmission-refresh"));
assert.equal(calls.length,1);
queue.push({ok:true,jobs:[job("Fresh after add")]});
old.resolve({response:{ok:true,jobs:[job("Before add")]}});await tick();await tick();
assert.equal(calls.length,2);assert.equal(maxActive,1);
assert.match(card.shadowRoot.textContent,/Fresh after add/);
assert.doesNotMatch(card.shadowRoot.textContent,/Before add/);
card.remove();
"""
        )

    def test_cancel_during_poll_queues_fresh_terminal_snapshot(self) -> None:
        self.run_dom_case(
            JOBS_SETUP
            + r"""
queue.push({ok:true,jobs:[job()]});mount();await tick();
const old=deferred();queue.push(()=>old.promise);
void card._refresh();await tick();
queue.push({ok:true,job:{...job(),state:"cancelled"}});
card.shadowRoot.querySelector("button[data-job]").click();await tick();
assert.equal(calls.filter(row=>row.service==="get_video_downloads").length,2);
queue.push({ok:true,jobs:[{...job(),state:"cancelled"}]});
old.resolve({response:{ok:true,jobs:[job("Before cancellation")]}});await tick();await tick();
assert.equal(calls.filter(row=>row.service==="get_video_downloads").length,3);
assert.match(card.shadowRoot.textContent,/Отменено/);
assert.equal(card.shadowRoot.querySelectorAll("button[data-job]").length,0);
card.remove();
"""
        )

    def test_old_entry_followup_cannot_refresh_new_entry_twice(self) -> None:
        self.run_dom_case(
            JOBS_SETUP
            + r"""
const old=deferred();queue.push(()=>old.promise);mount();await tick();
window.dispatchEvent(new window.CustomEvent("transmission-refresh"));
queue.push({ok:true,jobs:[job("B")]});
card.setConfig({entry_id:"entry-b",refresh_interval:60000});await tick();
old.resolve({response:{ok:true,jobs:[job("A")]}});await tick();
assert.equal(calls.length,2);
assert.match(card.shadowRoot.textContent,/B/);
card.remove();
"""
        )


class ProviderResultCardTests(unittest.TestCase):
    """Keep provider titles escaped and external result links safe."""

    run_dom_case = boundary.RealDomFocusTests.run_dom_case

    @classmethod
    def setUpClass(cls) -> None:
        boundary.RealDomFocusTests.setUpClass.__func__(cls)

    def test_search_result_cannot_create_active_or_credential_url(self) -> None:
        self.run_dom_case(r"""
const {card,hass,attrs}=resultsCard();
for (const value of ["javascript:alert(1)","data:text/html,<script>alert(1)</script>","https://user:secret@example.org/title"]) {
  attrs.results[0].url=value;attrs.results[0].title="<img src=x onerror=alert(1)>";
  card.hass=hass;
  assert.equal(card.shadowRoot.querySelectorAll("a.title").length,0);
  assert.equal(card.shadowRoot.querySelectorAll("img").length,0);
  assert.equal(card.shadowRoot.querySelector(".title").textContent,"<img src=x onerror=alert(1)>");
}
""")

    def test_pirate_bay_result_keeps_source_label_and_public_link(self) -> None:
        self.run_dom_case(r"""
const {card,hass,attrs}=resultsCard();
Object.assign(attrs.results[0],{id:"tpb-1",provider:"tpb",url:"https://thepiratebay.org/description.php?id=1"});
card.hass=hass;
assert.equal(card.shadowRoot.querySelector("a.title").href,"https://thepiratebay.org/description.php?id=1");
assert.match(card.shadowRoot.querySelector(".meta").textContent,/The Pirate Bay/);
assert.doesNotMatch(card.shadowRoot.querySelector(".meta").textContent,/source:/);
""")

    def test_unified_input_hides_old_rows_until_fresh_matching_search(self) -> None:
        self.run_dom_case(r"""
const {card,hass,attrs}=resultsCard();
const announce=detail=>window.dispatchEvent(new window.CustomEvent("media-input-start",{
  detail:{entity:card.config.entity,...detail}
}));
announce({mode:"link",query:"https://example.org/video"});
assert.equal(card.style.display,"none");
assert.equal(card._availableResult("rt-1"),undefined);
attrs.searched_at="unrelated-fresh-search";card.hass=hass;
assert.equal(card.style.display,"none");
announce({mode:"search",query:"Example"});
card.hass=hass;assert.equal(card.style.display,"none");
attrs.query="Another movie";attrs.searched_at="new-search";card.hass=hass;
assert.equal(card.style.display,"none");
attrs.query="Example";attrs.searched_at="matching-new-search";card.hass=hass;
assert.notEqual(card.style.display,"none");
assert.ok(card._availableResult("rt-1"));
announce({mode:"draft"});assert.equal(card.style.display,"none");
""")

    def test_input_ownership_does_not_leak_to_another_results_entity(self) -> None:
        self.run_dom_case(r"""
const {card,hass,attrs}=resultsCard();
window.dispatchEvent(new window.CustomEvent("media-input-start",{detail:{
  entity:card.config.entity,mode:"link",query:"https://example.org/video"
}}));
assert.equal(card.style.display,"none");
hass.states["sensor.other_results"]={state:"1",attributes:{...attrs}};
card.setConfig({entity:"sensor.other_results"});card.hass=hass;
assert.notEqual(card.style.display,"none");
assert.ok(card._availableResult("rt-1"));
""")


if __name__ == "__main__":
    unittest.main()
