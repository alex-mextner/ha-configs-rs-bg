// Isolated production-component fixture; all service data is synthetic.
// This is not a signed-in Home Assistant page and makes no network requests.
class FixtureHaCard extends HTMLElement {
  connectedCallback() {
    if (this.shadowRoot) return;
    const root = this.attachShadow({mode:"open"});
    const style=document.createElement("style");
    style.textContent=":host{display:block;background:var(--card-background-color);border-radius:12px;box-shadow:0 1px 4px #0002;overflow:hidden}h2{font:500 20px Arial,sans-serif;margin:0;padding:20px 16px 16px}";
    root.append(style);
    if(this.getAttribute("header")) {
      const title=document.createElement("h2");title.textContent=this.getAttribute("header");root.append(title);
    }
    root.append(document.createElement("slot"));
  }
}
customElements.define("ha-card",FixtureHaCard);

window.mountMediaFixture=async(mode)=>{
  document.getElementById("fixture").replaceChildren();
  window.fixtureCalls=[];
  const torrent={
    id:7,name:"Пример фильма · 1080p",hash_string:"a".repeat(40),
    status:"downloading",percent_done:0.65,size_when_done:3251688241,
    downloaded_ever:2113597356,rate_download:1400000,rate_upload:80000,
  };
  const hass={
    states:{
      "input_text.rutracker_search_query":{state:""},
      "input_select.rutracker_media_type":{state:"both"},
      "sensor.transmission_status":{state:"downloading",attributes:{}},
      "sensor.transmission_total_torrents":{state:"1",attributes:{}},
      "sensor.transmission_download_speed":{state:"1.4",attributes:{unit_of_measurement:"MB/s"}},
      "sensor.transmission_upload_speed":{state:"0.08",attributes:{unit_of_measurement:"MB/s"}},
    },
    async callService(domain,service,data){
      window.fixtureCalls.push({domain,service,data});
      if(domain!=="rutracker_transmission")throw new Error("Unexpected fixture domain");
      if(service==="get_torrents")return {response:{torrents:[torrent],playback_supported:true}};
      if(service==="get_video_downloads")return {response:{ok:true,jobs:[{
        id:"video-fixture",title:"Пример видео по ссылке",state:"downloading",
        progress:37,total_bytes:1610612736,
      }]}};
      if(service==="resolve_input")return {response:{
        ok:true,kind:"video",request_id:"fixture-only",title:"Пример полнометражного фильма",
        provider:"YouTube",media_type:"video",series_available:false,
        message:"Проверьте вариант и нажмите «Скачать».",
        formats:[
          {format_id:"hd",label:"1080p · 2,4 ГБ",height:1080,filesize:2576980377,preferred:true},
          {format_id:"uhd",label:"2160p · 12,5 ГБ",height:2160,filesize:13421772800,preferred:false},
        ],
      }};
      throw new Error("A visual fixture must not request a mutation: "+service);
    },
  };
  const add=(tag,config)=>{
    const card=document.createElement(tag);card.setConfig(config);card.hass=hass;
    document.getElementById("fixture").append(card);return card;
  };
  const torrentConfig={entry_id:"visual-fixture",refresh_interval:60000};
  if(mode==="before"){
    add("transmission-torrents-card",torrentConfig);
    add("rutracker-search-card",{default_media_type:"both"});
  }else{
    add("media-search-card",{entry_id:"visual-fixture",media_type:"both"});
    add("media-video-downloads-card",{entry_id:"visual-fixture",refresh_interval:60000});
    add("transmission-torrents-card",torrentConfig);
  }
  await new Promise(resolve=>setTimeout(resolve,40));
  document.body.dataset.fixtureReady=mode;
};
