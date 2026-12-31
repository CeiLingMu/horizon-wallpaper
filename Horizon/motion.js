"use strict";

// Visual effects use only the current wallpaper and values already shown by the HUD.
function createHorizonMotion(photo, reducedMotion) {
  const $ = (id) => document.getElementById(id);
  const options = { aurora: true, rollingdigits: true, taskwave: true, chartcharge: true };
  let paused = false,
    active = false,
    request = 0,
    previous = null,
    elapsed = 0;
  let lastLight = -1,
    updated = -10,
    strengthWave = 0;
  const clamp = (x) => Math.min(1, Math.max(0, x));
  let reduced = reducedMotion.matches;
  const canPlay = () => !paused && !document.hidden && !reduced;

  // A permanent slot keeps the same font, width and baseline while the reel moves.
  // Only the real value is in the text nodes. Prior digits live in a CSS pseudo-element.
  const numbers = new WeakMap();
  function number(el, value, allowRoll = true) {
    const str = String(value);
    const state = numbers.get(el);
    if (state?.value === str) return;
    const shape = str.replace(/\d/g, "#");
    if (!state || state.shape !== shape) {
      const reels = [];
      const parts = Array.from(str, (char, index) => {
        if (!/\d/.test(char)) return char;
        const cell = document.createElement("i"),
          reel = document.createElement("i");
        cell.className = "digit-cell";
        reel.className = "digit-reel";
        reel.textContent = char;
        reel.onanimationend = () => {
          reel.removeAttribute("data-roll");
          reel.removeAttribute("data-trail");
        };
        cell.append(reel);
        reels.push({ reel, index });
        return cell;
      });
      el.replaceChildren(...parts);
      numbers.set(el, { value: str, shape, reels });
      return;
    }
    const parse = (text) => parseFloat(text.replaceAll(",", ""));
    const dir = parse(str) < parse(state.value) ? -1 : 1;
    let stagger = 0;
    for (const { reel, index } of state.reels) {
      if (str[index] === state.value[index]) continue;
      const start = Number(state.value[index]),
        end = Number(str[index]);
      reel.textContent = str[index];
      if (!allowRoll || !canPlay() || !options.rollingdigits) {
        reel.removeAttribute("data-roll");
        continue;
      }
      const steps = Math.min(4, ((end - start) * dir + 10) % 10);
      const trail = Array.from({ length: steps }, (_, i) => (start + i * dir + 10) % 10);
      if (dir < 0) trail.reverse();
      reel.dataset.trail = trail.join("\n");
      reel.dataset.roll = dir > 0 ? "up" : "down";
      reel.style.setProperty("--offset", 100 * steps * dir + "%");
      reel.style.setProperty("--lag", Math.min(120, stagger++ * 22) + "ms");
      reel.style.setProperty("--time", 530 + steps * 70 + "ms");
      // Alternate keyframe names so rapid consecutive updates never force a layout read.
      reel.classList.toggle("alternate");
    }
    state.value = str;
  }

  // A new date, unit, chart, or first observation establishes a baseline.
  const readings = new WeakMap();
  function usage(bar, day, unit) {
    const value = day?.[unit],
      old = readings.get(bar);
    if (!Number.isFinite(value)) {
      readings.delete(bar);
      return;
    }
    if (old && old.date === day.date && old.unit === unit && old.value === value) return;
    readings.set(bar, { date: day.date, unit, value });
    if (!old || old.date !== day.date || old.unit !== unit || value <= old.value || !canPlay()) return;
    if (bar.parentElement.id === "bars") updated = elapsed;
    if (!options.chartcharge) return;
    let band = bar.querySelector(".charge-band");
    if (!band) {
      band = document.createElement("span");
      band.className = "charge-band";
      band.setAttribute("aria-hidden", "true");
      const edge = document.createElement("span");
      edge.className = "charge-edge";
      bar.append(band, edge);
      edge.onanimationend = () => {
        band.remove();
        edge.remove();
      };
      band.onanimationend = (event) => {
        if (event.animationName !== "charge-rise") return;
        const cap = bar.querySelector(".spark-cap");
        // Align the existing Spark with the arrival of the band, if Spark is enabled.
        if (!cap || !options.chartcharge || !canPlay()) return;
        const sweep = cap.querySelector(".spark-glint").getAnimations()[0];
        if (sweep) {
          const phase = Number(sweep.effect.getTiming().delay);
          for (const a of cap.getAnimations({ subtree: true })) a.currentTime = (3200 + phase) % 3200;
        }
      };
      return;
    }
    for (const node of [band, band.nextElementSibling]) {
      for (const animation of node.getAnimations()) animation.currentTime = 0;
    }
  }

  const sky = $("aurora"),
    paint = sky.getContext("2d");
  let colors = [183, 22];
  function pickColors() {
    try {
      const sample = document.createElement("canvas");
      sample.width = 72;
      sample.height = 40;
      const ctx = sample.getContext("2d");
      ctx.drawImage(photo, 0, 0, 72, 40);
      const buf = ctx.getImageData(0, 0, 72, 40).data;
      const hueGroups = [
        [0, 0],
        [0, 0],
      ];
      for (let j = 0; j < buf.length; j += 4) {
        const [r, g, b] = [buf[j], buf[j + 1], buf[j + 2]],
          max = Math.max(r, g, b),
          delta = max - Math.min(r, g, b);
        if (delta < 30 || max < 58) continue;
        const hue =
          (360 + 60 * (max === r ? (g - b) / delta : max === g ? 2 + (b - r) / delta : 4 + (r - g) / delta)) % 360;
        const bucket = hue > 145 && hue < 240 ? 0 : hue > 2 && hue < 62 ? 1 : -1;
        if (bucket < 0) continue;
        hueGroups[bucket][0] += hue * delta;
        hueGroups[bucket][1] += delta;
      }
      colors = hueGroups.map(([h, w], i) => (w ? Math.round(i === 0 ? (h / w + 165) / 2 : h / w) : colors[i]));
    } catch {
      // Some local image origins do not permit pixel reads.
      colors = [183, 22];
    }
    prepareLight();
    lastLight = -1;
  }
  const swatches = [];
  function prepareLight() {
    for (let n = 0; n < 3; n++) {
      const swatch = document.createElement("canvas");
      swatch.width = 2;
      swatch.height = 256;
      const c = swatch.getContext("2d"),
        g = c.createLinearGradient(0, 0, 0, 256);
      const h = n === 0 ? colors[0] : n === 1 ? colors[1] : colors[0] + 31;
      for (const [at, alpha, lum] of [
        [0, 0, 56],
        [0.27, 0.09, 55],
        [0.55, 0.29, 60],
        [0.68, 0.52, 66],
        [0.755, 0.82, 69],
        [0.79, 0.9, 76],
        [0.82, 0.55, 70],
        [0.87, 0.13, 62],
        [1, 0, 53],
      ]) {
        g.addColorStop(at, "hsla(" + h + ",86%," + lum + "%," + alpha + ")");
      }
      c.fillStyle = g;
      c.fillRect(0, 0, 2, 256);
      swatches[n] = swatch;
    }
  }
  prepareLight();
  photo.addEventListener("load", pickColors);
  if (photo.complete && photo.naturalWidth) pickColors();
  function aurora(t) {
    const W = sky.width,
      H = sky.height;
    const S = Math.sin,
      C = Math.cos;
    paint.clearRect(0, 0, W, H);
    paint.globalCompositeOperation = "lighter";
    const loop = (t * 2 * Math.PI) / 32;
    for (let layer = 0; layer < 3; layer++) {
      const a = loop * (layer === 1 ? -1 : 1) + layer * 2;
      const left = layer === 0,
        warm = layer === 1;
      const bend = (left ? 0.18 : warm ? -0.21 : 0.08) + 0.055 * S(a);
      paint.setTransform(1, 0, bend, 1, -bend * H * 0.27, 0);
      for (let x = -96; x < W + 96; x += 2) {
        const u = x / W;
        const body = 0.5 + 0.5 * S(u * 10 + 2 * a + 1.5 * S(4 * u - a));
        const strand = 0.86 + 0.08 * S(72 * u + 3 * a) + 0.035 * S(164 * u + 5 * a) + 0.026 * C(254 * u - 4 * a);
        const edge = left ? 0.24 + 0.08 * S(a) : warm ? 0.83 + 0.12 * S(a) : 0.43 + 0.16 * S(a);
        const mask = Math.exp(-((u - edge) ** 2) / (left ? 0.118 : warm ? 0.096 : 0.19));
        const y = left
          ? 0.23 + 0.092 * S(6.7 * u + a) + 0.055 * S(12 * u - 2 * a) + 0.014 * C(24 * u + a)
          : warm
            ? 0.29 + 0.103 * S(7 * u + a) + 0.055 * C(12 * u + 2 * a)
            : 0.14 + 0.064 * S(9 * u + a) + 0.025 * C(14 * u - a);
        const span = H * (0.37 + 0.19 * body + 0.08 * C(8 * u + a));
        paint.globalAlpha = mask * strand * (0.69 + 0.31 * body) * (left ? 0.78 : warm ? 0.61 : 0.39);
        paint.drawImage(swatches[layer], x, Math.round(y * H - 0.79 * span), 2, Math.round(span));
      }
      paint.resetTransform();
    }
    paint.globalAlpha = 1;
  }

  function wave(t, dt) {
    const on = active && options.taskwave;
    strengthWave += (Number(on) - strengthWave) * (1 - Math.exp(-dt * (on ? 5 : 3.5)));
    const svg = $("waveform");
    svg.style.opacity = strengthWave < 0.005 ? 0 : strengthWave;
    if (strengthWave < 0.005) return;
    const cursor = (t * 0.36) % 1,
      hit = Math.exp(-Math.max(0, t - updated) * 2.8);
    const envelope = (x) => Math.sin(Math.PI * x) ** 0.87;
    const y = (x, i) => {
      const pulse = Math.exp(-((x - cursor) ** 2) / 0.018);
      const f = 28 * x - t * 4.45 + i * 0.96;
      const mod = 0.52 + 0.28 * Math.cos(11 * x - t * 2 + i * 0.72) + 0.56 * pulse;
      return (
        24 +
        strengthWave *
          envelope(x) *
          (1 + 0.26 * hit) *
          (1 - i * 0.15) *
          mod *
          (11.5 * Math.sin(f) + 4.4 * Math.sin(f * 1.87 + 2 * t) + 2.5 * Math.cos(70 * x + 3 * t + i))
      );
    };
    ["frontWave", "echoWave", "backWave"].forEach((id, i) => {
      let d = "";
      for (let j = 0; j <= 140; j++) d += (j ? "L" : "M") + j * 3 + " " + y(j / 140, i).toFixed(2);
      $(id).setAttribute("d", d);
    });
    const dot = $("tracePoint");
    dot.setAttribute("cx", cursor * 420);
    dot.setAttribute("cy", y(cursor, 0));
    dot.setAttribute("opacity", clamp(envelope(cursor) * 2.3));
  }

  // Draw only the active layers, with a lower cadence for the slow ambient light.
  function draw(ts) {
    request = 0;
    if (!canPlay()) return;
    if (previous === null || ts - previous >= 31) {
      const dt = previous === null ? 0 : Math.min(0.1, (ts - previous) / 1000);
      previous = ts;
      elapsed += dt;
      if (options.aurora && elapsed - lastLight >= 0.065) {
        aurora(elapsed);
        lastLight = elapsed;
      }
      if (options.taskwave && (active || strengthWave >= 0.005)) wave(elapsed, dt);
    }
    if (options.aurora || (options.taskwave && (active || strengthWave >= 0.005))) {
      request = requestAnimationFrame(draw);
    } else previous = null;
  }
  function sync() {
    reduced = reducedMotion.matches;
    if (reduced || !options.rollingdigits) {
      document.querySelectorAll(".digit-reel[data-roll]").forEach((el) => {
        el.removeAttribute("data-roll");
        el.removeAttribute("data-trail");
      });
    }
    if (reduced || !options.chartcharge) {
      document.querySelectorAll(".charge-band,.charge-edge").forEach((el) => el.remove());
    }
    sky.hidden = !options.aurora || reduced;
    $("waveSpace").hidden = !options.taskwave || reduced;
    if ($("waveSpace").hidden) {
      strengthWave = 0;
      $("waveform").style.opacity = 0;
    }
    if (request) cancelAnimationFrame(request);
    request = 0;
    previous = null;
    if (canPlay() && (options.aurora || (options.taskwave && (active || strengthWave >= 0.005)))) {
      request = requestAnimationFrame(draw);
    }
  }
  function configure(properties) {
    let changed = false;
    for (const name of Object.keys(options)) {
      if (!properties[name]) continue;
      const value = String(properties[name].value) === "true";
      if (value === options[name]) continue;
      options[name] = value;
      changed = true;
    }
    if (!changed) return;
    sync();
  }
  function setActive(value) {
    if (active === value) return;
    active = value;
    if (!request) sync();
  }
  function setPaused(value) {
    paused = value;
    sync();
  }
  document.addEventListener("visibilitychange", sync);
  reducedMotion.addEventListener?.("change", sync);
  sync();
  return { configure, number, usage, setActive, setPaused };
}
