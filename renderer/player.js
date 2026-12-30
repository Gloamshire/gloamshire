/* Drives one episode. Every frame is a pure function of time:
   window.loadEpisode(data) once, then window.setTime(seconds) for each frame. */
(function () {
  "use strict";

  const { SCENES, moodPalette, random } = window.GLOAM;
  const $ = (id) => document.getElementById(id);
  const clamp = (v, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, v));
  const easeInOut = (p) => 0.5 - Math.cos(Math.PI * clamp(p)) / 2;
  const easeOut = (p) => 1 - Math.pow(1 - clamp(p), 3);

  const CENTRE_X = 540;
  const CENTRE_Y = 820;

  let episode = null;
  let activeShot = -1;
  let activeGroup = -1;
  let scene = null;
  let layers = [];

  function makeGrain() {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 320;
    const context = canvas.getContext("2d");
    const image = context.createImageData(320, 320);
    const next = random(77);
    for (let i = 0; i < image.data.length; i += 4) {
      const value = next() > 0.5 ? 255 : 0;
      image.data[i] = image.data[i + 1] = image.data[i + 2] = value;
      image.data[i + 3] = Math.floor(next() * 255);
    }
    context.putImageData(image, 0, 0);
    $("grain").style.backgroundImage = `url(${canvas.toDataURL("image/png")})`;
  }

  /* Camera move for a shot, as an offset and a zoom. */
  function cameraAt(kind, p) {
    const e = easeInOut(p);
    switch (kind) {
      case "pull_out": return { x: 0, y: 0, zoom: 1.17 - 0.15 * e };
      case "pan_left": return { x: 70 - 140 * e, y: 0, zoom: 1.12 };
      case "pan_right": return { x: -70 + 140 * e, y: 0, zoom: 1.12 };
      case "tilt_up": return { x: 0, y: -60 + 120 * e, zoom: 1.12 };
      case "tilt_down": return { x: 0, y: 60 - 120 * e, zoom: 1.12 };
      default: return { x: 0, y: 0, zoom: 1.02 + 0.15 * e };
    }
  }

  function applyCamera(shot, local, p) {
    const camera = cameraAt(shot.camera, p);
    /* A second cut on the same sentence is a tighter reframing. */
    const cutIn = shot.variant % 2 === 1 ? 0.2 : 0;
    let shakeX = 0;
    let shakeY = 0;
    if (shot.sfx === "impact" && local < 0.4) {
      const strength = 16 * Math.pow(1 - local / 0.4, 2);
      shakeX = Math.sin(local * 95) * strength;
      shakeY = Math.cos(local * 81) * strength;
    }
    for (const layer of layers) {
      const zoom = 1 + (camera.zoom - 1 + cutIn) * layer.depth;
      const x = CENTRE_X + camera.x * layer.depth + shakeX;
      const y = CENTRE_Y + camera.y * layer.depth + shakeY;
      layer.node.setAttribute(
        "transform",
        `translate(${x.toFixed(2)} ${y.toFixed(2)}) scale(${zoom.toFixed(5)}) translate(${-CENTRE_X} ${-CENTRE_Y})`
      );
    }
  }

  function showShot(index) {
    activeShot = index;
    const shot = episode.shots[index];
    const build = SCENES[shot.scene] || SCENES.figure;
    scene = build(shot, moodPalette(episode.mood), random(shot.seed));
    $("stage").innerHTML =
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 1920">${scene.svg}</svg>`;
    layers = [...$("stage").querySelectorAll("[data-depth]")].map((node) => ({
      node,
      depth: Number(node.dataset.depth),
    }));
    /* pathLength lets every drawn line share one dash scale. */
    scene.draw = [...$("stage").querySelectorAll("[data-draw]")].map((node) => {
      const [from, to] = node.dataset.draw.split(",").map(Number);
      const length = node.getTotalLength();
      node.style.strokeDasharray = `${length} ${length + 40}`;
      return { node, from, to, length };
    });
  }

  function fitCaption(box) {
    let size = 92;
    box.style.fontSize = `${size}px`;
    /* 740 px leaves room for the outline and the pop on the current word. */
    const tooWide = () => [...box.children].some((word) => word.offsetWidth > 740);
    const lines = () => new Set([...box.children].map((word) => word.offsetTop)).size;
    while (size > 48 && (lines() > 2 || tooWide())) {
      size -= 4;
      box.style.fontSize = `${size}px`;
    }
  }

  function updateCaption(t) {
    const index = episode.groups.findIndex((g) => t >= g.start && t < g.end);
    const box = $("caption");
    if (index !== activeGroup) {
      activeGroup = index;
      box.replaceChildren();
      if (index >= 0) {
        for (const word of episode.groups[index].words) {
          const span = document.createElement("span");
          span.textContent = word.text;
          box.append(span);
        }
        fitCaption(box);
      }
    }
    if (index < 0) return;
    const group = episode.groups[index];
    let current = 0;
    group.words.forEach((word, i) => { if (t >= word.start) current = i; });
    [...box.children].forEach((span, i) => {
      const age = t - group.words[i].start;
      const pop = i === current ? 1 + 0.07 * (1 - clamp(age / 0.14)) : 1;
      span.style.color = i === current ? "#FF9F1C" : "#F3EEE2";
      span.style.transform = `scale(${pop.toFixed(4)})`;
    });
  }

  function updateOverlays(t) {
    let covered = 0;
    const hook = $("hook");
    const line = episode.hooks.findIndex((h) => t >= h.start && t < h.end);
    hook.style.display = line >= 0 ? "block" : "none";
    if (line >= 0) {
      const { text, start, end: until } = episode.hooks[line];
      if (hook.textContent !== text) hook.textContent = text;
      hook.className = line > 0 ? "second" : "";
      hook.style.transform = `scale(${(1.08 - 0.08 * easeOut((t - start) / 0.25)).toFixed(4)})`;
      covered = clamp((until - t) / 0.15);
      hook.style.opacity = covered.toFixed(3);
    }

    const fact = episode.fact;
    const factVisible = Boolean(fact) && t >= fact.start && t < fact.end;
    $("fact").style.display = factVisible ? "block" : "none";
    if (factVisible) {
      const shown = Math.min(easeOut((t - fact.start) / 0.35), clamp((fact.end - t) / 0.25));
      covered = Math.max(covered, shown);
      $("fact").style.opacity = shown.toFixed(3);
      $("fact").style.transform = `translateX(${(-60 * (1 - shown)).toFixed(2)}px)`;
    }
    /* The hook and the fact card sit where a scene's top label does, so the label gives way. */
    $("stage").querySelectorAll(".top").forEach((node) => { node.style.opacity = (1 - covered).toFixed(3); });

    const end = episode.end_card;
    const endProgress = easeOut((t - end.start) / 0.45);
    $("end").style.opacity = endProgress.toFixed(3);
    $("end").style.transform = `translateY(${(40 * (1 - endProgress)).toFixed(2)}px)`;
    $("dim").style.opacity = (0.8 * endProgress).toFixed(3);

    const shot = episode.shots[activeShot];
    const local = t - shot.start;
    const flash = shot.sfx === "impact" && shot.variant === 0 ? 0.22 * (1 - clamp(local / 0.16)) : 0;
    $("flash").style.opacity = flash.toFixed(3);

    const next = random(Math.round(t * 1000) + 11);
    $("grain").style.backgroundPosition = `${Math.floor(next() * 320)}px ${Math.floor(next() * 320)}px`;
  }

  window.loadEpisode = async function (data) {
    episode = data;
    activeShot = -1;
    activeGroup = -1;
    makeGrain();
    const tag = $("tag");
    tag.textContent = `${data.label} `;
    const note = document.createElement("span");
    note.textContent = "(fiction)";
    tag.append(note);
    $("hook").textContent = data.hooks[0].text;
    $("fact").querySelector("span").textContent = data.fact ? data.fact.text : "";
    $("end").querySelector(".question").textContent = data.end_card.question;
    $("end").querySelector(".big").textContent = data.end_card.big;
    $("end").querySelector(".small").textContent = data.end_card.small;
    await document.fonts.load('800 90px "Outfit"');
    await document.fonts.ready;
    window.setTime(0);
    return true;
  };

  window.setTime = function (seconds) {
    const t = clamp(seconds, 0, episode.duration - 0.0001);
    let index = episode.shots.findIndex((s) => t >= s.start && t < s.end);
    if (index < 0) index = episode.shots.length - 1;
    if (index !== activeShot) showShot(index);

    const shot = episode.shots[index];
    const local = t - shot.start;
    const p = clamp(local / (shot.end - shot.start));
    applyCamera(shot, local, p);
    for (const line of scene.draw) {
      const amount = easeInOut((local - line.from) / (line.to - line.from));
      line.node.style.strokeDashoffset = (line.length * (1 - amount)).toFixed(2);
    }
    if (scene.update) scene.update(t, local, p, $("stage"));
    updateCaption(t);
    updateOverlays(t);
    return true;
  };
})();
