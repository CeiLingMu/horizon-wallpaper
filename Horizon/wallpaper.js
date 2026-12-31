"use strict";
const $ = id => document.getElementById(id);
const pad = n => String(n).padStart(2, "0");
const time = d => pad(d.getHours()) + ":" + pad(d.getMinutes());
const days = ["SUN","MON","TUE","WED","THU","FRI","SAT"];
const photo = $("landscape");
const original = photo.getAttribute("src");
let parallax = true, strength = 10, paused = false, snapshot = null, loading = false;
let frame = 0, mouseX = 0, mouseY = 0;
let customZone = false, utcMinutes = 0;
let syncSeconds = 5, quotaMinutes = 5, idleMinutes = 10, offlineSeconds = 35;
let refreshTimer, refreshMs, receivedTiming = false, sendingTiming = false, appliedTiming = "";
const editableLabels = document.querySelectorAll("[data-setting]");
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const motion = createHorizonMotion(photo, reducedMotion);
const hudFrame = document.querySelector(".hud-frame");
const scene = document.querySelector(".scene");
let iconLayout = "auto", iconWidth = 12;
let cloneFit = true, fullImage = false, layoutKey = "";

// Measure only when the overlay or its settings change. Keep the data rows anchored.
const headline = document.querySelector("h1");
function fitHeadline() {
  headline.style.removeProperty("--title-limit");
  if (!headline.textContent) return;
  const main = headline.closest("main");
  const style = getComputedStyle(main);
  const textStyle = getComputedStyle(headline);
  const size = parseFloat(textStyle.fontSize);
  const line = parseFloat(textStyle.lineHeight);
  const range = document.createRange();
  range.selectNodeContents(headline);
  const width = headline.parentElement.getBoundingClientRect().width;
  const textWidth = range.getBoundingClientRect().width;
  const free = main.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom)
    - main.querySelector("header").offsetHeight - main.querySelector(".lower").offsetHeight;
  const factor = Math.min(1, width / Math.max(1, textWidth), (line + free - 24) / line);
  if (factor < 1) headline.style.setProperty("--title-limit", Math.max(12, Math.floor(size*factor))+"px");
}
const titleObserver = new ResizeObserver(fitHeadline);
for (const el of document.querySelectorAll(".hud-frame,header,.caption,.dashboard,footer")) titleObserver.observe(el);

function fitDisplay() {
  const w = innerWidth, h = innerHeight;
  if (!w || !h) return;
  const areas = snapshot?.displayAreas || [];
  const ratio = window.devicePixelRatio || 1;
  const key = JSON.stringify([w,h,areas,cloneFit,fullImage,iconLayout,iconWidth,ratio]);
  if (layoutKey === key) return;
  layoutKey = key;
  let left = 0, top = 0, right = w, bottom = h;
  let imageLeft = 0, imageTop = 0;
  let iconRight = 0;
  // Independently assigned screens can share an aspect ratio but differ in resolution.
  const matches = ([sw, sh]) => Math.abs(sw-w*ratio) <= 2 && Math.abs(sh-h*ratio) <= 2;
  const exact = cloneFit ? [] : areas.filter(matches);
  for (const [sw, sh, wl, wt, wr, wb, strip = 0] of exact.length ? exact : areas) {
    if (!(sw > 0 && sh > 0 && wr > wl && wb > wt)) continue;
    if (!cloneFit && Math.abs(sw / sh / (w / h) - 1) > .015) continue;
    // Map each monitor's center crop and Windows work area onto the rendered canvas.
    const cover = Math.max(sw / w, sh / h);
    const x = (w - sw / cover) / 2, y = (h - sh / cover) / 2;
    imageLeft = Math.max(imageLeft, x);
    imageTop = Math.max(imageTop, y);
    left = Math.max(left, x + wl / cover);
    if (iconLayout === "auto" && Number.isFinite(strip) && strip > 0) {
      iconRight = Math.max(iconRight, x + (wl + strip) / cover);
    }
    top = Math.max(top, y + wt / cover);
    right = Math.min(right, x + wr / cover);
    bottom = Math.min(bottom, y + wb / cover);
  }
  // Reflow the overlay only. Multiple clones use the furthest mapped icon edge.
  const available = Math.max(1, right - left);
  const inset = iconLayout === "manual" ? available * iconWidth / 100 :
    Math.min(available * .5, Math.max(0, iconRight - left));
  left += inset;
  const width = Math.max(1, right - left), height = Math.max(1, bottom - top);
  const scale = Math.min(1, width / 560, height / 485);
  hudFrame.classList.toggle("icon-safe", inset > 0);
  hudFrame.style.setProperty("--icon-inset", inset/scale+"px");
  Object.assign(hudFrame.style, {left:left+"px", top:top+"px", width:width/scale+"px",
    height:height/scale+"px", transform:"scale("+scale+")"});
  scene.style.inset = fullImage ? imageTop+"px "+imageLeft+"px" : "0";
  scene.classList.toggle("full-image", fullImage);
}
function move() {
  frame = 0;
  const amount = parallax && !reducedMotion.matches ? strength : 0;
  photo.style.setProperty("--zoom", 1 + 2 * (amount + (amount ? 2 : 0)) / Math.min(innerWidth, innerHeight));
  photo.style.setProperty("--x", (amount * mouseX) + "px");
  photo.style.setProperty("--y", (amount * mouseY) + "px");
}
function point(x, y) {
  mouseX = x; mouseY = y;
  if (!frame && !paused) frame = requestAnimationFrame(move);
}
window.addEventListener("mousemove", e => {
  if (parallax) point(2 * e.clientX / innerWidth - 1, 2 * e.clientY / innerHeight - 1);
});
document.addEventListener("mouseleave", () => point(0, 0));
window.addEventListener("resize", () => { fitDisplay(); move(); });
reducedMotion.addEventListener?.("change", move);

// Drift uses a small set of pre-rendered light sprites and a capped frame rate.
const drift = (() => {
  const canvas = $("drift");
  const ctx = canvas.getContext("2d");
  let enabled = true, request = 0, last = 0, elapsed = 0;
  let width = 0, height = 0, count = 0;
  let seed = 48274;
  function random() {
    seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
    return seed / 4294967296;
  }
  const stars = Array.from({length:119}, (_, i) => ({
    x:random(), y:random(), phase:random()*2*Math.PI, speed:.55+random()*.88,
    depth:random()**2.2, wobble:6+random()*19, sparkle:i%11===0
  }));
  const sprite = document.createElement("canvas");
  sprite.width = sprite.height = 64;
  const brush = sprite.getContext("2d");
  const glow = brush.createRadialGradient(32,32,0,32,32,32);
  glow.addColorStop(0, "rgba(255,255,255,.84)");
  glow.addColorStop(.26, "rgba(238,246,255,.31)");
  glow.addColorStop(1, "rgba(226,239,255,0)");
  brush.fillStyle = glow;
  brush.fillRect(0,0,64,64);
  brush.fillStyle = "#fff";
  brush.beginPath();
  brush.arc(32,32,7.5,0,Math.PI*2);
  brush.fill();

  function resize() {
    width = innerWidth;
    height = innerHeight;
    // Keep the canvas bounded even on a high-DPI or spanned desktop.
    const scale = Math.min(2, devicePixelRatio, Math.sqrt(3840*2160 / Math.max(1,width*height)));
    canvas.width = Math.round(width*scale);
    canvas.height = Math.round(height*scale);
    ctx.setTransform(scale,0,0,scale,0,0);
    ctx.fillStyle = "#fff";
    count = Math.round(.62*Math.min(192,Math.max(60,width*height/10600)));
  }
  function draw(t) {
    ctx.clearRect(0,0,width,height);
    for (let i=0; i<count; i++) {
      const p = stars[i];
      const distance = t*p.speed*(3+11*p.depth);
      const x = (p.x*(width+80)+distance*.52+p.wobble*Math.sin(t*.29+p.phase)+40)%(width+80)-40;
      const y = (p.y*(height+80)-distance%(height+80)+height+80)%(height+80)-40;
      const mask = Math.min(1,(y/height-.055)/.12,(.79-y/height)/.27);
      if (!(mask>0)) continue;
      const wave = .5+.5*Math.cos(p.phase+t*(.75+p.speed*.58));
      const r = (.65+1.25*p.depth)*.81;
      const alpha = mask*(.25+.72*wave)*.76;
      ctx.globalAlpha = alpha;
      ctx.drawImage(sprite,x-4*r,y-4*r,8*r,8*r);
      if (!p.sparkle || wave < .61) continue;
      ctx.globalAlpha = alpha*wave**7;
      const s = 4+r;
      ctx.beginPath();
      ctx.moveTo(x-s,y); ctx.lineTo(x-.75,y-.75); ctx.lineTo(x,y-s*.82);
      ctx.lineTo(x+.75,y-.75); ctx.lineTo(x+s,y); ctx.lineTo(x+.75,y+.75);
      ctx.lineTo(x,y+s*.82); ctx.lineTo(x-.75,y+.75); ctx.fill();
    }
  }
  function animate(ts) {
    request = requestAnimationFrame(animate);
    if (last && ts-last<32) return;
    if (last) elapsed += Math.min(.1,(ts-last)/1000);
    last = ts;
    draw(elapsed);
  }
  function update(value = enabled) {
    enabled = value;
    canvas.hidden = !enabled || reducedMotion.matches;
    if (canvas.hidden || paused || document.hidden) {
      cancelAnimationFrame(request);
      request = last = 0;
      return;
    }
    if (!request) {
      resize();
      request = requestAnimationFrame(animate);
    }
  }
  window.addEventListener("resize", () => { if (request) resize(); });
  document.addEventListener("visibilitychange", () => update());
  reducedMotion.addEventListener?.("change", () => update());
  update();
  return update;
})();

function addSpark(bar) {
  const cap = document.createElement("span");
  cap.className = "spark-cap";
  cap.setAttribute("aria-hidden", "true");
  const glint = document.createElement("span");
  glint.className = "spark-glint";
  cap.append(glint);
  for (let i=0; i<5; i++) {
    const mote = document.createElement("span");
    mote.className = "spark-mote";
    const start = .15+i*.118;
    mote.style.left = ((1-Math.cos(Math.PI*start/.74))*50)+"%";
    mote.style.setProperty("--start", (start*3.2)+"s");
    mote.style.setProperty("--rise", -(9+i*7%13)+"px");
    mote.style.setProperty("--drift", (i*5%9-3)+"px");
    cap.append(mote);
  }
  bar.append(cap);
}

let requestedImage = "", imageGeneration = 0, currentBlob = "", failedWith = null;
function imageUrl(value) {
  // Wallpaper Engine can pass an encoded drive prefix, e.g. C%3A/Pictures/a%20b.png.
  if (/^[a-z]%3a(?:[\/\\]|%2f|%5c)/i.test(value)) value = decodeURIComponent(value);
  const path = value.replace(/\\/g, "/");
  if (/^file:/i.test(path)) return new URL(path);
  const encodePath = text => text.split("/").map(encodeURIComponent).join("/");
  if (/^[A-Za-z]:\//.test(path)) return new URL("file:///" + path.slice(0, 2) + encodePath(path.slice(2)));
  const encoded = encodePath(path);
  return new URL(path.startsWith("//") ? "file:" + encoded : encoded, location.href);
}
function preloadImage(url) {
  return new Promise((resolve, reject) => {
    const probe = new Image();
    probe.onload = resolve;
    probe.onerror = reject;
    probe.src = url;
  });
}
async function setBackground(value) {
  requestedImage = value || "";
  const generation = ++imageGeneration;
  failedWith = null;
  const notice = $("image-error");
  notice.hidden = true;
  let source = original, blob = "", control;
  try {
    if (value) {
      const url = imageUrl(value);
      source = url.href;
      try {
        await preloadImage(source);
      } catch {
        if (generation !== imageGeneration) return;
        control = snapshot?.timingControl;
        if (!control || url.protocol !== "file:" || url.hostname) throw new Error();
        const filename = decodeURIComponent(url.pathname).replace(/^\/([A-Za-z]:\/)/, "$1");
        const response = await fetch("http://127.0.0.1:" + control.port + "/" + encodeURIComponent(control.token) + "/image", {
          method:"POST", body:JSON.stringify(filename), credentials:"omit", referrerPolicy:"no-referrer"
        });
        if (!response.ok) throw new Error();
        blob = URL.createObjectURL(await response.blob());
        source = blob;
        await preloadImage(source);
      }
    }
    if (generation !== imageGeneration) return;
    photo.src = source;
    if (currentBlob) URL.revokeObjectURL(currentBlob);
    currentBlob = blob;
    blob = "";
  } catch {
    if (generation === imageGeneration) {
      failedWith = control?.token || "";
      notice.textContent = "Background could not be opened. Check the image is available locally and the Horizon sync helper is running.";
      notice.hidden = false;
    }
  } finally {
    if (blob) URL.revokeObjectURL(blob);
  }
}
function intervalValue(setting, fallback, min, max) {
  const value = Number(setting?.value);
  return Number.isFinite(value) ? Math.max(min, Math.min(max, Math.round(value))) : fallback;
}
async function sendTiming() {
  const control = snapshot?.timingControl;
  if (!receivedTiming || sendingTiming || !control) return;
  const body = JSON.stringify({syncSeconds, quotaMinutes});
  const key = control.token + body;
  if (key === appliedTiming) return;
  sendingTiming = true;
  const abort = new AbortController();
  const timeout = setTimeout(() => abort.abort(), 3000);
  try {
    const response = await fetch("http://127.0.0.1:" + Number(control.port) + "/" + encodeURIComponent(control.token), {
      method: "POST", body, signal: abort.signal, credentials: "omit", referrerPolicy: "no-referrer"
    });
    if (response.ok) appliedTiming = key;
  } catch {
    // A restarted helper advertises a fresh endpoint in the next snapshot.
  } finally {
    clearTimeout(timeout);
    sendingTiming = false;
  }
  if (appliedTiming === key && (control.token !== snapshot?.timingControl?.token ||
      body !== JSON.stringify({syncSeconds, quotaMinutes}))) sendTiming();
}
window.wallpaperPropertyListener = {
  applyUserProperties(p) {
    motion.configure(p);
    if (p.clonefit) cloneFit = String(p.clonefit.value) === "true";
    if (p.fullimage) fullImage = String(p.fullimage.value) === "true";
    if (p.iconlayout) iconLayout = ["manual","off"].includes(p.iconlayout.value) ? p.iconlayout.value : "auto";
    if (p.iconwidth) iconWidth = intervalValue(p.iconwidth, iconWidth, 0, 50);
    if (p.clonefit || p.fullimage || p.iconlayout || p.iconwidth) fitDisplay();
    if (p.backgroundimage) setBackground(p.backgroundimage.value);
    if (p.parallax) parallax = p.parallax.value === true || p.parallax.value === "true";
    if (p.strength) strength = Math.max(0, Math.min(30, Number(p.strength.value) || 0));
    if (p.driftparticles) drift(String(p.driftparticles.value) === "true");
    if (p.sparkglow) document.body.classList.toggle("spark-off", String(p.sparkglow.value) !== "true");
    if (p.orbitglow) {
      const enabled = String(p.orbitglow.value) === "true";
      document.body.classList.toggle("orbit-off", !enabled);
      if (!enabled) document.querySelectorAll(".orbit-wave").forEach(el => el.classList.remove("radiate"));
    }
    if (p.petguides) document.querySelector(".dock").style.visibility = String(p.petguides.value) === "true" ? "visible" : "hidden";
    if (p.titlesize) {
      const percent = intervalValue(p.titlesize, 100, 50, 200);
      hudFrame.style.setProperty("--title-scale", String(percent / 100));
    }
    for (const label of editableLabels) {
      const setting = p[label.dataset.setting];
      if (!setting) continue;
      label.textContent = String(setting.value ?? "").trim();
      label.title = label.textContent;
    }
    document.querySelector(".caption").hidden = !document.querySelector("[data-setting=subtitletext]").textContent;
    if (p.showclock) document.querySelector(".clock").hidden = String(p.showclock.value) !== "true";
    if (p.titlesize || p.titletext || p.subtitletext || p.showclock) fitHeadline();
    if (p.customzone) customZone = String(p.customzone.value) === "true";
    if (p.utcminutes) utcMinutes = Math.min(840, Math.max(-720, Math.round(Number(p.utcminutes.value) || 0)));
    if (p.showclock || p.customzone || p.utcminutes) updateClock(new Date());
    if (p.syncseconds || p.quotaminutes) {
      const nextSync = intervalValue(p.syncseconds, syncSeconds, 2, 60);
      quotaMinutes = intervalValue(p.quotaminutes, quotaMinutes, 1, 60);
      if (nextSync !== syncSeconds) {
        syncSeconds = nextSync;
        scheduleReads();
        refresh();
      }
      receivedTiming = true;
      sendTiming();
    }
    idleMinutes = intervalValue(p.idleminutes, idleMinutes, 1, 120);
    offlineSeconds = intervalValue(p.offlineseconds, offlineSeconds, 5, 300);
    if (p.usagedays) setUsageDays(Number(p.usagedays.value));
    if (p.idleminutes || p.offlineseconds || p.syncseconds || p.usagedays) tick();
    move();
  },
  setPaused(value) {
    paused = value;
    motion.setPaused(value);
    drift();
    document.body.classList.toggle("paused", value);
    if (!value) { move(); refresh(); tick(); }
  }
};
function refresh() {
  if (paused || loading) return;
  loading = true;
  const script = document.createElement("script");
  script.onload = script.onerror = () => { loading = false; script.remove(); };
  script.src = "status.js?t=" + Date.now();
  document.head.appendChild(script);
}
function scheduleReads() {
  const delay = 1000 * (snapshot?.codexAvailable && document.body.classList.contains("live") ?
    syncSeconds : Math.min(syncSeconds, 2));
  if (delay !== refreshMs) {
    clearInterval(refreshTimer);
    refreshMs = delay;
    refreshTimer = setInterval(refresh, delay);
  }
}
window.redshiftUpdate = data => {
  if (data && Number.isFinite(data.at)) snapshot = data;
  if (failedWith !== null && snapshot?.timingControl && failedWith !== snapshot.timingControl.token) setBackground(requestedImage);
  fitDisplay();
  sendTiming();
  tick();
};
const rollingFields = new Set(["tokens","ag-tokens","cost-value","ag-cost-value","count","ag-count"]);
function change(id, value, animate = false) {
  const el = $(id);
  if (rollingFields.has(id)) return motion.number(el, value);
  if (el.textContent === value) return;
  el.textContent = value;
  if (animate) { el.classList.remove("changed"); void el.offsetWidth; el.classList.add("changed"); }
}
let usageDays;
function setUsageDays(value) {
  const days = [7, 14, 30].includes(value) ? value : 7;
  if (days === usageDays) return;
  usageDays = days;
  for (const prefix of ["", "ag-"]) {
    const chart = $(prefix + "bars");
    chart.replaceChildren(...Array.from({length:days}, () => document.createElement("i")));
    addSpark(chart.lastElementChild);
    chart.style.columnGap = (11.2 / days) + "%";
    change(prefix + "period-label", days + " DAYS");
    change(prefix + "cost-label", days + "-DAY API EST.");
  }
  $("bars").setAttribute("aria-label", "Daily input and output tokens over the last " + days + " local calendar days");
}
setUsageDays(7);
function plot(usage, prefix, unit) {
  const nodes = $(prefix + "bars").children;
  const peak = Math.max(0, ...usage.map(day => Number(day[unit]) || 0));
  const magnitude = 10 ** Math.floor(Math.log10(Math.max(1, peak)));
  const top = peak > 0 ? ([1, 2, 5, 10].find(n => n * magnitude >= peak) || 10) * magnitude : 0;
  const compact = value => {
    const unit = value >= 1e9 ? [1e9, "B"] : value >= 1e6 ? [1e6, "M"] : value >= 1e3 ? [1e3, "K"] : [1, ""];
    return Number((value / unit[0]).toFixed(2)) + unit[1];
  };
  change(prefix + "scale-max", top ? compact(top) : "--");
  change(prefix + "scale-mid", top ? compact(top / 2) : "--");
  Array.from(nodes).forEach((bar, n) => {
    const day = usage[n];
    const value = day?.[unit] || 0;
    if (n === nodes.length-1) {
      bar.classList.toggle("has-sample", !!day && Number.isFinite(day[unit]));
      motion.usage(bar, day, unit);
    }
    bar.style.height = value ? Math.min(100, value / Math.max(1, top) * 100) + "%" : "2px";
    bar.style.opacity = value ? ".95" : ".28";
    bar.title = day ? day.date + " · " + value.toLocaleString("en") + " " + unit : "Daily usage unavailable";
    if (day && unit === "tokens" && day.tokens == null && day.responses > 0) {
      bar.title = day.date + " · Token count unavailable";
    }
  });
}
function windowLabel(minutes, slot) {
  if (!(minutes > 0)) return slot === "primary" ? "Primary" : "Secondary";
  if (minutes === 10080) return "Weekly";
  const [size, unit] = minutes % 1440 === 0 ? [1440, "Day"] :
    minutes % 60 === 0 ? [60, "Hour"] : [1, "Minute"];
  const count = minutes / size;
  return count + " " + unit + (count === 1 ? "" : "s");
}
function resetText(epoch, now) {
  if (!epoch) return "Reset time unknown";
  if (epoch <= now) return "Last reported · reset passed";
  const d = new Date(epoch * 1000);
  return "Resets " + pad(d.getMonth()+1) + "/" + pad(d.getDate()) + " " + time(d);
}
function ring(radius, style) {
  const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
  circle.setAttribute("cx", "50");
  circle.setAttribute("cy", "50");
  circle.setAttribute("r", radius);
  circle.setAttribute("pathLength", "100");
  circle.setAttribute("class", style);
  return circle;
}
// Keep the dial mounted across refreshes so its lights never jump back to the start.
function addOrbitGlow(dial, count, prefix) {
  function svg(parent, tag, attrs = {}) {
    const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
    parent.appendChild(el);
    return el;
  }
  function stops(gradient, values) {
    for (const [offset, opacity] of values) {
      svg(gradient, "stop", {offset, "stop-color":"white", "stop-opacity":opacity});
    }
  }
  const defs = svg(dial, "defs");
  const haze = svg(defs, "radialGradient", {id:prefix+"orbit-haze"});
  stops(haze, [[0,1],[.14,.96],[.29,.52],[.55,.16],[1,0]]);
  const art = svg(dial, "g", {class:"orbit-glow", stroke:"none"});
  svg(art, "circle", {class:"orbit-wave", cx:50, cy:50, r:45, stroke:"white"});

  function light(radius, span, outer) {
    const id = outer ? "orbit-outer" : "orbit-inner";
    const group = svg(art, "g", {class:"orbit-light " + id});
    const x = 50 + radius * Math.cos(span);
    const y = 50 + radius * Math.sin(span) * (outer ? -1 : 1);
    const gradient = svg(defs, "linearGradient", {
      id:prefix+id+"-trail", gradientUnits:"userSpaceOnUse", x1:x, y1:y, x2:50+radius, y2:50
    });
    stops(gradient, [[0,0],[.16,.075],[.37,.26],[.65,.59],[.85,.9],[1,1]]);
    const d = "M"+x+" "+y+" A"+radius+" "+radius+" 0 0 "+(outer?1:0)+" "+(50+radius)+" 50";
    for (const [width, opacity] of [[5,.07],[3.4,.12],[2.25,.95]]) {
      svg(group, "path", {d, opacity, stroke:"url(#"+prefix+id+"-trail)", "stroke-width":width, "stroke-linecap":"round"});
    }
    const tip = svg(group, "g", {transform:"translate("+(50+radius)+" 50) scale(1.37)"});
    svg(tip, "circle", {class:"orbit-halo", fill:"url(#"+prefix+"orbit-haze)", r:outer?5.7:4.9});
    svg(tip, "circle", {fill:"white", r:outer?1.42:1.28});
  }
  light(44.75, 1.03, true);
  if (count > 1) light(20.9, 1.34, false);
}

function buildDial(area, count) {
  const dial = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  dial.setAttribute("viewBox", "0 0 100 100");
  dial.setAttribute("class", "quota-dial");
  dial.setAttribute("aria-hidden", "true");
  dial.append(ring(48, "dial-scale"), ring(48, "dial-orbit"));
  const legend = document.createElement("div");
  legend.className = "quota-legend";
  for (let i = 0; i < count; i++) {
    const radius = 39 - i * 12;
    dial.append(ring(radius, "dial-track"), ring(radius, "dial-arc"));
    const item = document.createElement("div");
    item.className = "window";
    item.innerHTML = '<div class="qhead"><span></span><b></b></div><div class="reset"></div>';
    legend.appendChild(item);
  }
  addOrbitGlow(dial, count, area.id + "-");
  area.replaceChildren(dial, legend);
  return dial;
}

function replay(el, name) {
  el.classList.remove(name);
  el.getBoundingClientRect();
  el.classList.add(name);
  el.onanimationend = () => el.classList.remove(name);
}

const quotaKeys = new Map();
function quotas(groups, now, source, observed, prefix = "") {
  const page = groups.length ? Math.floor(now / 10) % groups.length : 0;
  const group = groups[page];
  const key = JSON.stringify([group, page, groups.length, source, observed, group?.windows.map(w => !!w.reset && w.reset <= now)]);
  if (key === quotaKeys.get(prefix)) return;
  quotaKeys.set(prefix, key);
  const plan = [group?.plan, group?.name, groups.length > 1 ? (page+1) + "/" + groups.length : ""].filter(Boolean).join(" · ").toUpperCase();
  change(prefix + "plan", plan || "LIMITS");
  $(prefix + "plan").title = plan;
  const area = $(prefix + "windows");
  if (!group?.windows.length) {
    const msg = document.createElement("div"); msg.className = "missing";
    msg.textContent = group?.credits || (snapshot ? "Quota unavailable" : "Waiting for quota data");
    area.replaceChildren(msg); return;
  }
  const windows = [...group.windows].sort((a, b) => (a.minutes || Infinity) - (b.minutes || Infinity));
  let dial = area.querySelector(".quota-dial");
  if (!dial || dial.querySelectorAll(".dial-arc").length !== windows.length) {
    dial = buildDial(area, windows.length);
  }
  const arcs = dial.querySelectorAll(".dial-arc");
  const items = area.querySelectorAll(".window");
  let changed = false;
  windows.forEach((w, i) => {
    const arc = arcs[i];
    const identity = JSON.stringify([group.name, group.plan, page, w.slot, w.minutes]);
    const sameWindow = identity === arc.dataset.window;
    const before = arc.getAttribute("stroke-dasharray");
    const after = w.left + " 100";
    if (!sameWindow || before !== after) {
      // Initial load and rotating between quota groups are not usage changes.
      if (sameWindow) changed = true;
      arc.dataset.window = identity;
      arc.style.setProperty("--arc-from", sameWindow ? before : "0 100");
      arc.setAttribute("stroke-dasharray", after);
      replay(arc, "sweep");
    }
    const item = items[i];
    const ringLabel = windows.length === 1 ? "" : i === 0 ? "Outer · " : "Inner · ";
    item.querySelector("span").textContent = ringLabel + windowLabel(w.minutes, w.slot);
    motion.number(item.querySelector("b"), Number(w.left.toFixed(1)) + "%", sameWindow);
    item.querySelector(".reset").textContent = resetText(w.reset, now);
    item.title = (source || "") + (observed ? " · " + new Date(observed * 1000).toLocaleString("en-US") : "");
  });
  if (changed && !reducedMotion.matches && !document.body.classList.contains("orbit-off")) {
    replay(dial.querySelector(".orbit-wave"), "radiate");
  }
}
function updateClock(date) {
  if (customZone) {
    const shifted = new Date(date.getTime() + utcMinutes * 60000);
    const iso = shifted.toISOString();
    change("clock", iso.slice(11, 16), true);
    change("date", iso.slice(0, 10).replace(/-/g, ".") + "  /  " + days[shifted.getUTCDay()]);
  } else {
    change("clock", time(date), true);
    change("date", date.getFullYear() + "." + pad(date.getMonth()+1) + "." + pad(date.getDate()) + "  /  " + days[date.getDay()]);
  }
}
function recent(at, now, seconds) {
  return Number.isFinite(at) && at > 0 && at <= now + 5 && now - at < seconds;
}
function showCost(cost, prefix = "") {
  const amount = $(prefix + "cost-usd");
  const hasPrice = Number.isFinite(cost?.usd) && (cost.priced > 0 || cost.freeReviews > 0 || cost.skipped === 0);
  const dollars = hasPrice ? cost.usd.toLocaleString("en-US", {minimumFractionDigits:2, maximumFractionDigits:2}) : "—";
  const value = cost?.skipped ? (hasPrice ? dollars + " · PARTIAL" : "UNPRICED") : dollars;
  $(prefix + "dollar-symbol").hidden = !hasPrice;
  change(prefix + "cost-value", value);
  amount.setAttribute("aria-label", hasPrice ? "USD " + value : value);
  if (!cost) {
    amount.title = "Waiting for local usage history";
    return;
  }
  const covered = cost.priced + (cost.freeReviews || 0);
  const total = covered + cost.skipped;
  const notes = ["Standard API token estimate · " + usageDays + " local dates through " + cost.through,
    covered + " of " + total + " responses covered"];
  if (cost.freeReviews) notes.push(cost.freeReviews + " free ChatGPT safety reviews ($0)");
  if (cost.skipped) notes.push(cost.skipped + " excluded (model or usage details): " + cost.missingModels.join(", "));
  amount.title = notes.join("\n");
}
function showUsage(provider, prefix, unit) {
  // Older helpers may only have a week of data. Wait for a full window.
  const history = provider.dailyUsage;
  const days = Array.isArray(history) && history.length >= usageDays ? history.slice(-usageDays) : [];
  plot(days, prefix, unit);
  const total = days.reduce((sum, day) => sum + (day[unit] || 0), 0);
  const label = unit.toUpperCase();
  const value = days.length ? total.toLocaleString("en-US") : "—";
  change(prefix + "tokens", value + (prefix ? " RECORDED " : " TOTAL ") + label);
  const lifetime = unit === "tokens" ? provider.totalTokens : provider.totalResponses;
  $(prefix + "tokens").title = Number.isSafeInteger(lifetime)
    ? lifetime.toLocaleString("en-US") + " " + unit + " recorded across all local history"
    : "All-time usage unavailable";
  let cost = provider.costByDays?.[usageDays];
  if (!cost && usageDays === 7) cost = provider.sevenDayCost;
  if (!cost && usageDays === 30) cost = provider.thirtyDayCost;
  showCost(days.length ? cost : null, prefix);
}
function showAntigravity(ag, date) {
  const today = ag.dailyUsage?.[ag.dailyUsage.length - 1];
  if (!today) {
    change("ag-period", "TODAY");
    change("ag-count", "—");
    $("ag-count").title = "";
    change("ag-unit", "Waiting for local usage");
    change("ag-heading", "ANTIGRAVITY USAGE");
    showUsage(ag, "ag-", "tokens");
    return;
  }
  const localDay = date.getFullYear() + "-" + pad(date.getMonth()+1) + "-" + pad(date.getDate());
  change("ag-period", today.date === localDay ? "TODAY" : today.date);
  const unit = Number.isSafeInteger(today.tokens) ? "tokens" : "responses";
  const amount = today[unit];
  change("ag-unit", "Antigravity " + unit);
  change("ag-count", Intl.NumberFormat("en", {notation:"compact",maximumFractionDigits:1,minimumFractionDigits:amount>=1000?1:0}).format(amount));
  $("ag-count").title = amount.toLocaleString("en") + " " + unit;
  change("ag-heading", unit === "tokens" ? "ANTIGRAVITY TOKEN USAGE" : "ANTIGRAVITY RESPONSES");
  $("ag-bars").setAttribute("aria-label", "Antigravity " + unit + " over the last " + usageDays + " local calendar days");
  showUsage(ag, "ag-", unit);
}
function snapshotTime(stamp) {
  return new Date(stamp * 1000).toLocaleString("en-US", {month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit"});
}
function tick() {
  if (paused) return;
  const date = new Date(), now = Math.floor(date.getTime() / 1000);
  updateClock(date);
  const heartbeatGrace = Math.max(offlineSeconds, 2 * Math.max(syncSeconds, snapshot?.syncSeconds || 0) + 5);
  const live = recent(snapshot?.at, now, heartbeatGrace);
  const available = !!(snapshot?.codexReadAt || snapshot?.codexAt || snapshot?.quotaAt || Number.isSafeInteger(snapshot?.totalTokens));
  const quota = snapshot?.agQuota;
  const hasQuota = !!quota?.groups?.length;
  const history = snapshot?.antigravity;
  const ag = history?.dailyUsage?.length && Number.isSafeInteger(history.totalResponses) ? history : (hasQuota ? {} : null);
  document.body.classList.toggle("has-ag-quota", hasQuota);
  document.querySelector(".ag-quota").hidden = !hasQuota;
  const lastQuota = hasQuota && (!live || quota.stale || !recent(quota.at, now, (snapshot.quotaMinutes || quotaMinutes) * 60 + 60));
  if (hasQuota) {
    quotas(quota.groups, now, "Antigravity Desktop", quota.at, "ag-");
    const note = lastQuota ? "Snapshot " + snapshotTime(quota.at) : "";
    if ($("ag-qnote").textContent !== note) $("ag-qnote").textContent = note;
  }
  const mode = available ? (ag ? "both" : "codex") : (ag ? "antigravity" : "idle");
  document.body.dataset.mode = mode;
  document.body.classList.toggle("live", live);
  scheduleReads();
  const codexQuiet = available && (!live || snapshot.codexAvailable === false ||
    !recent(snapshot.codexAt || snapshot.quotaAt || snapshot.codexReadAt, now, idleMinutes * 60));
  const agQuiet = ag && (ag.observedAt ? (!live || snapshot.agAvailable === false ||
    !recent(ag.observedAt, now, idleMinutes * 60)) : lastQuota);
  document.body.classList.toggle("codex-quiet", !!codexQuiet);
  document.body.classList.toggle("ag-quiet", !!agQuiet);
  change("status", (!live || (codexQuiet || !available) && (agQuiet || !ag)) ? "Last known" :
    codexQuiet || agQuiet ? "Live + last known" : "Connected");
  const activityLabel = (name, stamp, quiet) => name + (quiet ? " · Last known" : " · Connected") +
    (stamp ? " · " + new Date(stamp * 1000).toLocaleString("en-US") : "");
  if (available) document.querySelector("[data-setting=brandtext]").title =
    activityLabel("Codex", snapshot.codexAt || snapshot.quotaAt || snapshot.codexReadAt, codexQuiet);
  if (ag) {
    $("provider-brand").title = activityLabel("Antigravity", ag.observedAt || quota?.at, agQuiet);
    showAntigravity(ag, date);
  }
  change("ag-mark-title", ag ? $("provider-brand").title : "Antigravity · Waiting for first sync");
  motion.setActive(!!(available && !codexQuiet && Array.isArray(snapshot.tasks) && snapshot.tasks.length));
  if (mode === "idle") return;
  const tasks = available && Array.isArray(snapshot.tasks) ? snapshot.tasks : [];
  change("task-unit", codexQuiet ? "LAST SEEN" : "ACTIVE");
  change("count", available ? pad(tasks.length) : "—", true);
  const page = tasks.length ? Math.floor(now / 5) % tasks.length : 0;
  change("task", tasks.length ? (tasks.length > 1 ? (page+1) + "/" + tasks.length + " · " : "") + tasks[page] :
    available ? "No active tasks" : "Waiting for local data", true);
  $("task").title = tasks.join("\n");
  showUsage(snapshot, "", "tokens");
  const observed = snapshot?.quotaAt || 0;
  const cached = snapshot?.quotaSource === "Session snapshot" || codexQuiet;
  quotas(snapshot?.groups || [], now, snapshot?.quotaSource, observed);
  const footer = snapshot ? new Date(snapshot.at*1000) : null;
  change("synctime", footer ? time(footer) + ":" + pad(footer.getSeconds()) : "--:--:--");
  $("synctime").title = footer ? "Last local sync · " + footer.toLocaleString("en-US") : "Last local sync";
  const note = $("qnote");
  if (note) note.textContent = observed && cached ? "Snapshot " + snapshotTime(observed) : "";
}
fitDisplay(); move(); tick(); refresh();
setInterval(tick, 1000);
