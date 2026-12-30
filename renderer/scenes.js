/* The scene library. Each scene takes (shot, palette, rnd) and returns
   { svg, update(t, local, p, stage) }.

   Layers carry data-depth (0 = fixed sky, 1 = subject, above 1 = foreground) for parallax.
   Lines with data-draw="from,to" are drawn on by stroke-dashoffset between those seconds.
   Subjects sit between y 420 and y 1120, above the caption band. */
(function () {
  "use strict";

  const FONT = "Outfit, 'Century Gothic', Futura, sans-serif";
  const BASE = {
    ink: "#0A0F14", fog: "#C3D5DB",
    bone: "#F3EEE2", paper: "#E4DAC3", lamp: "#FF9F1C", red: "#E4443B", sea: "#4FD1B5",
  };
  const MOODS = {
    /* sky from top to horizon, haze in front, back = walls and tables, ground, then three shades for buildings */
    dark: { skyTop: "#122A52", skyMid: "#2A5F95", skyLow: "#7FB3C8", haze: "#CFE4EE", back: "#24577A", ground: "#17324A", deep: "#0F2233", slate: "#2C5572", mid: "#417A98" },
    tense: { skyTop: "#3A1747", skyMid: "#8A2F55", skyLow: "#F0804A", haze: "#FFD0B0", back: "#7A3350", ground: "#3F1D3A", deep: "#2A1228", slate: "#5E2F52", mid: "#8C4A63" },
    curious: { skyTop: "#0E4450", skyMid: "#1F7F7F", skyLow: "#A8D8A8", haze: "#D3F0DF", back: "#1F6F6A", ground: "#123F42", deep: "#0C2B2E", slate: "#23605F", mid: "#3A8A80" },
  };
  const moodPalette = (mood) => ({ ...BASE, ...(MOODS[mood] || MOODS.dark) });

  /* Small seeded generator, so every worker draws an identical frame. */
  const random = (seed) => {
    let a = (seed >>> 0) || 1;
    return () => {
      a = (a + 0x6d2b79f5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  };

  const esc = (value) =>
    String(value).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const range = (n) => Array.from({ length: n }, (_, i) => i);
  const layer = (depth, content, extra = "") => `<g data-depth="${depth}" ${extra}>${content}</g>`;
  const halo = (id, x, y, r, colour, strength = 0.7) =>
    `<radialGradient id="${id}" cx="${x}" cy="${y}" r="${r}" gradientUnits="userSpaceOnUse">
       <stop offset="0" stop-color="${colour}" stop-opacity="${strength}"/>
       <stop offset=".4" stop-color="${colour}" stop-opacity="${strength * 0.28}"/>
       <stop offset="1" stop-color="${colour}" stop-opacity="0"/></radialGradient>
     <circle cx="${x}" cy="${y}" r="${r}" fill="url(#${id})"/>`;

  const sky = (P) => layer(0,
    `<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${P.skyTop}"/>
       <stop offset=".28" stop-color="${P.skyMid}"/><stop offset=".45" stop-color="${P.skyLow}"/><stop offset="1" stop-color="${P.skyMid}"/></linearGradient>
     <rect x="-300" y="-300" width="1680" height="2520" fill="url(#sky)"/>`);

  const stars = (rnd, n, low) => range(n).map(() =>
    `<circle cx="${(rnd() * 1300 - 110).toFixed(0)}" cy="${(rnd() * low).toFixed(0)}" r="${(1 + rnd() * 2).toFixed(1)}" fill="#F3EEE2" opacity="${(0.2 + rnd() * 0.6).toFixed(2)}"/>`).join("");

  /* A standing person in a long coat; feet at (x, y). */
  const person = (x, y, height, fill, flip = 1) =>
    `<g transform="translate(${x} ${y}) scale(${(height / 100) * flip} ${height / 100})">
       <path fill="${fill}" d="M-12 0 L-10 -30 L-18 -31 Q-19 -66 -13 -76 Q-9 -81 -4 -82 L-4 -86 A8 9 0 1 1 5 -86 L5 -82
         Q10 -80 14 -75 Q20 -62 18 -31 L10 -30 L12 0 L3 0 L1 -29 L-2 -29 L-3 0Z"/></g>`;

  /* The same person in colour. Each story's lead starts at a different look (shot.look).
     Only a sentence about a red coat (shot.red_coat) puts one on somebody. */
  const LOOKS = [
    { coat: "#F5B83D", fold: "#C98A1E", skin: "#E3B08A", hair: "#4A2C20" },
    { coat: "#A468A8", fold: "#774679", skin: "#F0C7A4", hair: "#B9B2A8" },
    { coat: "#EDE0C4", fold: "#B9A67E", skin: "#7A4E34", hair: "#1D1714" },
    { coat: "#3C93B5", fold: "#276A86", skin: "#A86F4B", hair: "#1D1714" },
  ];
  const walker = (x, y, height, shot, i = 0, flip = 1) => {
    const look = LOOKS[((shot.look || 0) + i) % LOOKS.length];
    const { coat, fold, skin, hair } = shot.red_coat && i === 0 ? { ...look, coat: "#DB3B32", fold: "#982520" } : look;
    return `<g transform="translate(${x} ${y}) scale(${(height / 100) * flip} ${height / 100})" stroke="${BASE.ink}" stroke-width="1.1" stroke-linejoin="round">
       <path fill="#26323F" d="M-12 0 L-10 -33 H10 L12 0 H3 L1 -29 L-2 -29 L-3 0Z"/>
       <path fill="${skin}" d="M-4 -80 L-4 -86 A8 9 0 1 1 5 -86 L5 -80Z"/>
       <path fill="${hair}" d="M-8.4 -92 A9 10 0 0 1 9.6 -92 Q5 -98.5 0 -97 Q-6 -97 -8.4 -92Z"/>
       <path fill="${coat}" d="M-18 -31 Q-19 -66 -13 -76 Q-9 -81 -4 -82 L.5 -77 L5 -82 Q10 -80 14 -75 Q20 -62 18 -31Z"/>
       <path fill="none" stroke="${fold}" stroke-width="1.6" stroke-linecap="round" d="M.5 -76 V-33 M-11.5 -66 L-11 -42 M12 -66 L11.5 -42"/></g>`;
  };

  const people = (shot, y, height, centre = 540, spread = 300) => {
    const count = shot.figures;
    if (count <= 0) return "";
    if (count === 1) return walker(centre, y, height, shot);
    return range(Math.min(count, 3)).map((i) =>
      walker(centre + (i - (Math.min(count, 3) - 1) / 2) * spread, y, height * (i % 2 ? 0.94 : 1), shot, i, i % 2 ? -1 : 1)).join("");
  };

  const fogBank = (P, y, strength = 0.35) =>
    `<g class="fog"><radialGradient id="fog${y}" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="${P.haze}" stop-opacity="${strength}"/>
       <stop offset="1" stop-color="${P.haze}" stop-opacity="0"/></radialGradient>
       ${[[-100, 0, 620], [420, 40, 700], [980, -20, 640]].map(([x, dy, rx]) =>
         `<ellipse cx="${x}" cy="${y + dy}" rx="${rx}" ry="150" fill="url(#fog${y})"/>`).join("")}</g>`;
  const moveFog = (stage, t, speed = 14) =>
    stage.querySelectorAll(".fog").forEach((node, i) =>
      node.setAttribute("transform", `translate(${(Math.sin(t * 0.18 + i * 2) * 60 + t * speed * (i % 2 ? -0.5 : 0.5)).toFixed(1)} 0)`));

  /* Two stacked copies of the same streaks, scrolled in a loop. */
  const RAIN_H = 2100;
  const rain = (rnd, n, colour, opacity = 0.35) => {
    const drops = range(n).map(() => {
      const x = rnd() * 1400 - 100, y = rnd() * RAIN_H, l = 40 + rnd() * 70;
      return `M${x.toFixed(0)} ${y.toFixed(0)}l${(-l * 0.16).toFixed(0)} ${l.toFixed(0)}`;
    }).join("");
    return `<g class="rain" fill="none" stroke="${colour}" stroke-width="2.5" stroke-linecap="round" opacity="${opacity}">
      <path d="${drops}"/><path d="${drops}" transform="translate(0 ${-RAIN_H})"/></g>`;
  };
  const moveRain = (stage, t, speed = 1700) =>
    stage.querySelectorAll(".rain").forEach((node) => {
      const y = (t * speed) % RAIN_H;
      node.setAttribute("transform", `translate(${(-y * 0.0).toFixed(1)} ${y.toFixed(1)})`);
    });

  /* Label plate that always fits inside the frame's safe width. */
  const fitted = (text, max, width) => Math.min(max, Math.floor(width / (Math.max(text.length, 1) * 0.64)));
  const plate = (text, x, y, P, colour) => {
    if (!text) return "";
    const size = fitted(text, 62, 560);
    const w = text.length * size * 0.66 + 64;
    return `<g class="plate"><rect x="${x - w / 2}" y="${y - size * 0.95}" width="${w}" height="${size * 1.7}" rx="10" fill="${colour || P.lamp}"/>
      <text x="${x}" y="${y + size * 0.27}" text-anchor="middle" font-family="${FONT}" font-weight="800" font-size="${size}" fill="${P.ink}">${esc(text)}</text></g>`;
  };
  /* A label near the top stays put while the camera moves, so it never slides under the title. */
  const topPlate = (text, P) => layer(0, `<g class="top">${plate(text, 540, 360, P)}</g>`);
  const popPlate = (stage, local, at = 0.5) =>
    stage.querySelectorAll(".plate").forEach((node) => {
      node.style.opacity = Math.min(1, Math.max(0, (local - at) / 0.15)).toFixed(3);
    });

  const wavePath = (y, amp, length, phase) => {
    let d = "";
    for (let x = -300; x <= 1380; x += 40) {
      const dy = Math.sin(x / length + phase) * amp + Math.sin(x / (length * 0.43) - phase * 1.4) * amp * 0.4;
      d += `${x === -300 ? "M" : "L"}${x} ${(y + dy).toFixed(1)}`;
    }
    return d;
  };
  const seaBody = (P, horizon) =>
    `<linearGradient id="water" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${P.mid}"/><stop offset=".5" stop-color="${P.slate}"/><stop offset="1" stop-color="${P.deep}"/></linearGradient>
     <rect x="-300" y="${horizon}" width="1680" height="1400" fill="url(#water)"/>` +
    range(11).map((i) => `<path class="wave" data-i="${i}" fill="none" stroke="${i % 3 ? P.fog : P.sea}" stroke-width="${2 + i * 0.5}" opacity="${(0.16 + i * 0.022).toFixed(2)}"/>`).join("");
  const moveWaves = (stage, t, horizon) =>
    stage.querySelectorAll(".wave").forEach((node) => {
      const i = Number(node.dataset.i);
      node.setAttribute("d", wavePath(horizon + 16 + i * i * 5.2, 2 + i * 1.5, 46 + i * 15, t * (1.1 + i * 0.05) + i * 1.9));
    });

  /* ---------- objects for the close-up scene, drawn around (0, 0) ---------- */
  const OBJECTS = {
    key: (P) => `<g fill="none" stroke="${P.bone}" stroke-width="34" stroke-linejoin="round"><circle cx="-150" cy="0" r="86"/>
      <path d="M-64 0 H230 V92 M150 0 V70" stroke-linecap="square"/></g>`,
    letter: (P) => `<g transform="rotate(-7)"><rect x="-270" y="-180" width="540" height="360" rx="8" fill="${P.paper}"/>
      <path d="M-270 -172 L0 40 L270 -172" fill="none" stroke="#A99B7C" stroke-width="7"/>
      <path d="M-270 176 L-66 -8 M270 176 L66 -8" stroke="#C4B797" stroke-width="5"/>
      <circle cx="0" cy="42" r="46" fill="${P.red}"/><circle cx="0" cy="42" r="28" fill="none" stroke="#A92D27" stroke-width="7"/></g>`,
    photograph: (P) => `<g transform="rotate(6)"><rect x="-230" y="-280" width="460" height="560" rx="6" fill="${P.bone}"/>
      <rect x="-196" y="-246" width="392" height="410" fill="${P.mid}"/><path d="M-196 100 Q-60 40 60 90 T196 70 V164 H-196Z" fill="${P.slate}"/>
      ${person(-56, 164, 300, P.ink)}${person(70, 164, 280, P.ink, -1)}
      <path d="M-120 214 H120" stroke="#B9AE95" stroke-width="7" stroke-linecap="round"/></g>`,
    watch: (P) => `<circle r="214" fill="${P.lamp}"/><circle r="180" fill="${P.bone}"/>
      <path d="M-34 -248 h68 v40 h-68z" fill="${P.lamp}"/><circle cy="-278" r="40" fill="none" stroke="${P.lamp}" stroke-width="18"/>
      <g stroke="${P.ink}" stroke-linecap="round">${range(12).map((i) => `<path d="M0 -150V-128" stroke-width="10" transform="rotate(${i * 30})"/>`).join("")}
      <path d="M0 0 L20 -112" stroke-width="13"/><path d="M0 0 L60 -58" stroke-width="18"/></g>`,
    lantern: (P) => `<path d="M-90 -196 A90 96 0 0 1 90 -196" fill="none" stroke="${P.bone}" stroke-width="16"/>
      <path d="M-120 -150 L-80 -210 H80 L120 -150Z M-130 210 H130 V252 H-130Z" fill="${P.bone}"/>
      <rect x="-108" y="-150" width="216" height="360" fill="${P.lamp}"/><path d="M-108 -150V210M108 -150V210M0 -150V210" stroke="${P.bone}" stroke-width="14"/>
      <path d="M0 -40 Q58 40 0 96 Q-58 40 0 -40Z" fill="${P.bone}"/>`,
    ticket: (P) => `<g transform="rotate(-8)"><path d="M-280 -140 H280 V-44 A44 44 0 0 0 280 44 V140 H-280 V44 A44 44 0 0 0 -280 -44Z" fill="${P.paper}"/>
      <path d="M110 -140 V140" stroke="${P.ink}" stroke-width="6" stroke-dasharray="10 16"/>
      <path d="M-210 -70 H40 M-210 -10 H-20 M-210 50 H10" stroke="#8E8266" stroke-width="16" stroke-linecap="round"/>
      <circle cx="194" cy="0" r="34" fill="${P.ink}"/></g>`,
    book: (P) => `<g transform="rotate(-4)"><path d="M0 -190 Q-150 -240 -310 -196 V200 Q-150 156 0 206 Q150 156 310 200 V-196 Q150 -240 0 -190Z" fill="${P.paper}"/>
      <path d="M0 -190 V206" stroke="#A99B7C" stroke-width="8"/>
      <g stroke="#8E8266" stroke-width="9" stroke-linecap="round">${range(7).map((i) => `<path d="M-262 ${-130 + i * 44} H${-60 - (i % 3) * 30} M56 ${-130 + i * 44} H${250 - (i % 2) * 50}"/>`).join("")}</g>
      <path d="M56 134 H214" stroke="${P.red}" stroke-width="12" stroke-linecap="round"/></g>`,
    phone: (P) => `<rect x="-140" y="-270" width="280" height="540" rx="34" fill="${P.ink}" stroke="${P.bone}" stroke-width="12"/>
      <rect x="-112" y="-226" width="224" height="430" rx="10" fill="${P.mid}"/><rect x="-86" y="-90" width="172" height="96" rx="16" fill="${P.lamp}"/>
      <path d="M-58 -56 H56 M-58 -26 H20" stroke="${P.ink}" stroke-width="12" stroke-linecap="round"/>`,
    box: (P) => `<path d="M-250 -60 H250 V200 H-250Z" fill="${P.fog}"/><path d="M-250 -60 L-200 -190 H200 L250 -60Z" fill="#B9C9CE"/>
      <path d="M-250 -60 H250" stroke="${P.ink}" stroke-width="10"/><rect x="-44" y="-90" width="88" height="92" rx="10" fill="${P.lamp}"/>
      <circle cy="-52" r="13" fill="${P.ink}"/><path d="M0 -52 V-22" stroke="${P.ink}" stroke-width="12"/>`,
  };

  /* ---------- scenes ---------- */
  const SCENES = {
    harbour(shot, P, rnd) {
      const horizon = 800;
      const lamps = range(10).map((i) => {
        const k = Math.pow(i / 9, 0.8);
        return { x: 130 + 640 * k, y: 650 + 125 * k, s: 0.95 - 0.7 * k };
      });
      return {
        svg: sky(P) + layer(0.15, stars(rnd, 60, 620)) +
          layer(0.3, `<path d="M-300 ${horizon} V730 Q-40 690 200 740 T640 ${horizon}Z" fill="${P.slate}"/>`) +
          layer(0.4, seaBody(P, horizon)) +
          layer(0.5, `<g class="far">${halo("farlamp", 905, 752, 130, P.lamp, 0.9)}<circle cx="905" cy="752" r="8" fill="${P.bone}"/>
            <path d="M905 ${horizon + 6} V1020" stroke="${P.lamp}" stroke-width="12" stroke-dasharray="16 15" opacity=".5"/></g>`) +
          layer(0.8, `<path d="M-300 960 L-300 2220 L1000 2220 L800 812 L770 800 Z" fill="${P.ground}"/>
            ${range(7).map((i) => `<path d="M-300 ${1060 + i * 90} L${806 + i * 11} ${832 + i * 62}" stroke="${P.mid}" stroke-width="4" opacity=".6"/>`).join("")}
            <path d="M-300 948 L772 798 L800 812 L-300 1000Z" fill="${P.fog}" opacity=".75"/>` +
            lamps.map((l, i) => {
              const top = l.y - 230 * l.s, foot = l.y + 160 - 150 * (1 - l.s) ;
              return `${halo("h" + i, l.x, top, 190 * l.s, P.lamp, 0.8)}
                <path d="M${l.x} ${foot} V${top}" stroke="${P.ink}" stroke-width="${16 * l.s}"/>
                <circle cx="${l.x}" cy="${top}" r="${24 * l.s}" fill="${P.lamp}"/><circle cx="${l.x}" cy="${top}" r="${11 * l.s}" fill="${P.bone}"/>`;
            }).join("")) +
          layer(1.15, people(shot, 1150, 430, 330, 210)) +
          layer(1.4, rain(rnd, 80, P.haze, 0.3)),
        update(t, local, p, stage) {
          moveWaves(stage, t, horizon);
          moveRain(stage, t);
          const flicker = 0.75 + 0.25 * Math.sin(t * 2.3) * Math.sin(t * 5.1);
          stage.querySelector(".far").style.opacity = flicker.toFixed(3);
        },
      };
    },

    sea(shot, P, rnd) {
      const horizon = 780;
      const label = shot.label ? `<text x="22" y="-12" text-anchor="middle" font-family="${FONT}" font-weight="800" font-size="34" letter-spacing="3" fill="${P.ink}">${esc(shot.label)}</text>` : "";
      return {
        svg: sky(P) + layer(0.1, stars(rnd, 90, 700)) +
          layer(0.35, seaBody(P, horizon)) +
          layer(0.5, `<g class="lamp">${halo("one", 700, 610, 420, P.lamp, 0.95)}
            <path d="M692 ${horizon + 30} L696 640 H704 L708 ${horizon + 30}Z" fill="${P.deep}"/><circle cx="700" cy="610" r="25" fill="${P.lamp}"/>
            <circle cx="700" cy="610" r="12" fill="${P.bone}"/>
            <path d="M700 ${horizon + 40} V1260" stroke="${P.lamp}" stroke-width="30" stroke-dasharray="12 22" opacity=".45"/></g>`) +
          layer(1, `<g class="boat">${shot.figures > 0 ? walker(30, -24, 250, shot) : ""}
            <path d="M-210 -60 Q30 -20 270 -84 Q226 44 150 58 H-120 Q-186 40 -210 -60Z" fill="${P.bone}"/>
            <path d="M-210 -60 Q30 -20 270 -84 L262 -56 Q30 6 -202 -34Z" fill="${P.red}"/>
            <path d="M-60 -20 L-330 90 M120 -20 L330 110" stroke="${P.fog}" stroke-width="13" stroke-linecap="round"/>
            <g transform="translate(0 44)">${label}</g></g>`) +
          layer(1.3, fogBank(P, 1080, 0.3)),
        update(t, local, p, stage) {
          moveWaves(stage, t, horizon);
          moveFog(stage, t);
          const bob = Math.sin(t * 1.5) * 12;
          stage.querySelector(".boat").setAttribute("transform", `translate(${(330 + 60 * p).toFixed(1)} ${(1000 + bob).toFixed(1)}) rotate(${(Math.sin(t * 1.2) * 3).toFixed(2)})`);
          stage.querySelector(".lamp").style.opacity = (0.85 + 0.15 * Math.sin(t * 3.1)).toFixed(3);
        },
      };
    },

    street(shot, P, rnd) {
      const houses = range(5).map((i) => {
        const x = -180 + i * 290, top = 560 + ((i * 53) % 70);
        const lit = i === 2 || rnd() > 0.7;
        const window_ = (wx, wy, on) => `<rect x="${wx}" y="${wy}" width="68" height="96" fill="${on ? P.lamp : P.deep}"/>
          <path d="M${wx + 34} ${wy} v96 M${wx} ${wy + 46} h68" stroke="${P.slate}" stroke-width="7"/>`;
        return `<path d="M${x} 1140 V${top} L${x + 145} ${top - 110} L${x + 290} ${top} V1140Z" fill="${i % 2 ? P.mid : P.slate}"/>
          <rect x="${x + 206}" y="${top - 150}" width="46" height="120" fill="${P.deep}"/>
          ${window_(x + 46, top + 50, lit)}${window_(x + 172, top + 50, i === 2)}${window_(x + 46, top + 290, false)}
          <path d="M${x + 176} 1140 V${top + 330} a34 34 0 0 1 68 0 V1140Z" fill="${P.deep}"/>`;
      }).join("");
      return {
        svg: sky(P) + layer(0.15, stars(rnd, 40, 420)) + layer(0.6, houses) +
          layer(0.8, `<rect x="-300" y="1138" width="1680" height="1100" fill="${P.ground}"/>
            <path d="M-300 1140 H1380" stroke="${P.fog}" stroke-width="6" opacity=".4"/>
            <ellipse cx="790" cy="1230" rx="330" ry="46" fill="${P.lamp}" opacity=".22"/>`) +
          layer(1, `${halo("street", 790, 520, 430, P.lamp, 0.8)}<path d="M790 1240 V540" stroke="${P.deep}" stroke-width="24"/>
            <path d="M740 540 L758 456 H822 L840 540Z" fill="${P.lamp}"/><path d="M746 456 L790 414 L834 456Z" fill="${P.deep}"/>`) +
          layer(1.15, people(shot, 1230, 470, 400, 200)) +
          layer(1.4, rain(rnd, 100, P.haze, 0.38)),
        update(t, local, p, stage) { moveRain(stage, t); },
      };
    },

    room(shot, P, rnd) {
      return {
        svg: layer(0, `<rect x="-300" y="-300" width="1680" height="2520" fill="${P.skyTop}"/>`) +
          layer(0.35, `<rect x="-300" y="-300" width="1680" height="1480" fill="${P.back}"/>
            ${range(12).map((i) => `<path d="M${-240 + i * 140} -300 V1180" stroke="${P.mid}" stroke-width="5" opacity=".5"/>`).join("")}
            <rect x="150" y="430" width="360" height="470" fill="${P.skyTop}"/>
            <clipPath id="pane"><rect x="150" y="430" width="360" height="470"/></clipPath>
            <g clip-path="url(#pane)">${stars(rnd, 200, 900)}${rain(rnd, 70, P.haze, 0.6)}</g>
            <path d="M330 430 V900 M150 665 H510" stroke="${P.bone}" stroke-width="14"/>
            <rect x="150" y="430" width="360" height="470" fill="none" stroke="${P.bone}" stroke-width="22"/>`) +
          layer(0.8, `<g class="glow">${halo("desk", 800, 800, 520, P.lamp, 0.75)}</g>`) +
          layer(0.95, people(shot, 1240, 560, shot.figures > 1 ? 480 : 420, 330)) +
          layer(1.1, `<rect x="-300" y="1080" width="1680" height="70" fill="#8A5A34"/><rect x="-300" y="1140" width="1680" height="1100" fill="#5F3B22"/>
            <path d="M800 1080 V900 L740 800" fill="none" stroke="${P.fog}" stroke-width="16"/><path d="M660 820 L720 730 L820 770 L806 858Z" fill="${P.lamp}"/>
            <path d="M300 1080 l40 -26 h210 l24 26z" fill="${P.paper}"/>`),
        update(t, local, p, stage) {
          moveRain(stage, t, 900);
          stage.querySelector(".glow").style.opacity = (0.92 + 0.08 * Math.sin(t * 7) * Math.sin(t * 3)).toFixed(3);
        },
      };
    },

    corridor(shot, P) {
      const door = (x1, x2, side) => {
        const at = (x) => { const k = Math.abs(x - 540) / 540; return { top: 700 - 500 * k, foot: 940 + 620 * k }; };
        const a = at(x1), b = at(x2);
        return `<path d="M${x1} ${a.top + 90} L${x2} ${b.top + 90 * (1 + side)} V${b.foot} L${x1} ${a.foot}Z" fill="${P.deep}" stroke="${P.fog}" stroke-width="5" stroke-opacity=".45"/>`;
      };
      return {
        svg: layer(0, `<rect x="-300" y="-300" width="1680" height="2520" fill="${P.ground}"/>`) +
          layer(0.9, `<path d="M-300 -80 L420 590 V1050 L-300 1880Z" fill="${P.slate}"/><path d="M1380 -80 L660 590 V1050 L1380 1880Z" fill="${P.slate}"/>
            <path d="M-300 -80 L420 590 H660 L1380 -80Z" fill="${P.ground}"/><path d="M-300 1880 L420 1050 H660 L1380 1880Z" fill="${P.mid}"/>
            ${door(60, 200, 0.1)}${door(290, 360, 0.05)}${door(1020, 880, 0.1)}${door(790, 720, 0.05)}
            <rect x="420" y="590" width="240" height="460" fill="${P.deep}"/>`) +
          layer(1, `<g class="light">${halo("ajar", 560, 820, 470, P.lamp, 0.85)}</g><path class="gap" fill="${P.lamp}"/>
            <path class="beam" fill="${P.lamp}" opacity=".26"/>`) +
          layer(1.2, people(shot, 1180, 400, 540, 180)),
        update(t, local, p, stage) {
          const w = 14 + 90 * (0.5 - Math.cos(Math.PI * p) / 2);
          stage.querySelector(".gap").setAttribute("d", `M${540 - w / 2} 640 H${540 + w / 2} V1050 H${540 - w / 2}Z`);
          stage.querySelector(".beam").setAttribute("d", `M${540 - w / 2} 1050 H${540 + w / 2} L${600 + w * 4} 1900 H${480 - w * 4}Z`);
          stage.querySelector(".light").style.opacity = (0.4 + 0.6 * p).toFixed(3);
        },
      };
    },

    map(shot, P, rnd) {
      const coast = "M-300 640 C-120 600 40 720 170 660 S330 470 450 540 S520 760 640 740 S760 520 880 470 S1160 520 1380 400";
      const route = "M250 1060 C330 980 300 880 420 850 S600 960 660 860 S700 700 760 640";
      return {
        svg: layer(0, `<rect x="-300" y="-300" width="1680" height="2520" fill="${P.ground}"/>`) +
          layer(0.9, `<path d="${coast} V-300 H-300Z" fill="${P.mid}"/>
            <g stroke="${P.fog}" stroke-width="2" opacity=".22">${range(14).map((i) => `<path d="M${-240 + i * 120} -300 V2220 M-300 ${-180 + i * 150} H1380"/>`).join("")}</g>
            <path d="${coast}" fill="none" stroke="${P.bone}" stroke-width="7" data-draw="0,1.3"/>
            <g fill="none" stroke="${P.sea}" stroke-width="3" opacity=".5"><path d="${coast}" transform="translate(0 46)"/><path d="${coast}" transform="translate(0 100)" opacity=".6"/><path d="${coast}" transform="translate(0 168)" opacity=".35"/></g>
            ${range(16).map(() => { const x = 80 + rnd() * 900, y = 860 + rnd() * 330; return `<text x="${x.toFixed(0)}" y="${y.toFixed(0)}" font-family="${FONT}" font-size="26" fill="${P.fog}" opacity=".55">${2 + Math.floor(rnd() * 17)}</text>`; }).join("")}
            <g transform="translate(180 1010)" stroke="${P.fog}" stroke-width="5" fill="none" opacity=".7"><circle r="52"/><path d="M0 -76 V76 M-76 0 H76"/><path d="M0 -76 L14 0 H-14Z" fill="${P.red}" stroke="none"/></g>`) +
          layer(1, `<path d="${route}" fill="none" stroke="${P.ink}" stroke-width="26"/>
            <path d="${route}" fill="none" stroke="${P.lamp}" stroke-width="13" stroke-linecap="round" data-draw="0.35,1.9"/>
            <circle cx="250" cy="1060" r="20" fill="${P.bone}"/>
            <g class="pin"><circle class="pulse" cx="760" cy="640" r="30" fill="none" stroke="${P.red}" stroke-width="8"/>
              <path d="M760 640 C700 570 706 500 760 500 S820 570 760 640Z" fill="${P.red}"/><circle cx="760" cy="548" r="20" fill="${P.bone}"/></g>`) + topPlate(shot.label, P),
        update(t, local, p, stage) {
          stage.querySelector(".pin").style.opacity = local > 1.5 ? 1 : 0;
          const pulse = ((local - 1.5) % 1 + 1) % 1;
          const ring = stage.querySelector(".pulse");
          ring.setAttribute("r", (30 + 90 * pulse).toFixed(1));
          ring.setAttribute("opacity", (1 - pulse).toFixed(3));
          popPlate(stage, local, 0.7);
        },
      };
    },

    clue(shot, P, rnd) {
      const draw = OBJECTS[shot.object] || OBJECTS.letter;
      return {
        svg: layer(0, `<rect x="-300" y="-300" width="1680" height="2520" fill="${P.back}"/>`) +
          layer(0.5, `<g stroke="${P.mid}" opacity=".55">${range(16).map((i) => `<path d="M-300 ${-200 + i * 150 + rnd() * 30} H1380" stroke-width="${2 + rnd() * 5}"/>`).join("")}</g>
            ${halo("table", 540, 780, 760, P.lamp, 0.5)}`) +
          layer(1, `<ellipse cx="556" cy="970" rx="330" ry="42" fill="${P.deep}" opacity=".7"/>
            <g class="object">${draw(P)}</g>
            <ellipse cx="540" cy="710" rx="365" ry="320" fill="none" stroke="${P.red}" stroke-width="14" stroke-linecap="round"
              transform="rotate(-14 540 710)" data-draw="0.6,1.4"/>
            ${plate(shot.label, 540, 1010, P, P.bone)}`) +
          layer(1.6, range(26).map(() => `<circle class="dust" cx="${(rnd() * 1080).toFixed(0)}" cy="${(rnd() * 1300).toFixed(0)}" r="${(2 + rnd() * 4).toFixed(1)}" fill="${P.bone}" opacity="${(0.1 + rnd() * 0.3).toFixed(2)}"/>`).join(""), 'class="motes"'),
        update(t, local, p, stage) {
          const drop = Math.min(1, local / 0.3);
          const scale = 1.12 - 0.12 * (1 - Math.pow(1 - drop, 3));
          stage.querySelector(".object").setAttribute("transform", `translate(540 710) scale(${(scale * 0.94).toFixed(4)}) rotate(${(1.2 * Math.sin(t * 0.8)).toFixed(2)})`);
          stage.querySelectorAll(".dust").forEach((node, i) =>
            node.setAttribute("transform", `translate(${(Math.sin(t * 0.5 + i) * 22).toFixed(1)} ${(-((t * 16 + i * 40) % 160)).toFixed(1)})`));
          popPlate(stage, local, 0.9);
        },
      };
    },

    board(shot, P, rnd) {
      const pins = [[250, 520], [760, 470], [520, 760], [270, 990], [800, 960]];
      return {
        svg: layer(0, `<rect x="-300" y="-300" width="1680" height="2520" fill="${P.back}"/>`) +
          layer(0.7, `<rect x="40" y="300" width="1000" height="900" rx="12" fill="#A8733F"/><rect x="40" y="300" width="1000" height="900" rx="12" fill="none" stroke="#6E4522" stroke-width="22"/>
            ${halo("board", 540, 700, 700, P.lamp, 0.4)}`) +
          layer(1, pins.map(([x, y], i) => `<g transform="translate(${x} ${y}) rotate(${(rnd() * 14 - 7).toFixed(1)})">
              <rect x="-118" y="-20" width="236" height="${i === 2 ? 170 : 200}" fill="${i % 2 ? P.paper : P.bone}"/>
              ${i % 2 ? `<path d="M-84 34 H84 M-84 74 H50 M-84 114 H70" stroke="#8E8266" stroke-width="11" stroke-linecap="round"/>`
                : `<rect x="-94" y="6" width="188" height="${i === 2 ? 118 : 126}" fill="${P.mid}"/>${person(0, i === 2 ? 124 : 132, 116, P.ink)}`}</g>`).join("") +
            `<path d="M250 520 L760 470 L520 760 L270 990 L800 960 L520 760 L250 520" fill="none" stroke="${P.red}" stroke-width="9" stroke-linejoin="round" data-draw="0.2,2.1"/>` +
            pins.map(([x, y]) => `<circle cx="${x}" cy="${y}" r="17" fill="${P.lamp}"/>`).join("")) + topPlate(shot.label, P),
        update(t, local, p, stage) { popPlate(stage, local, 1.2); },
      };
    },

    figure(shot, P, rnd) {
      const count = Math.max(1, shot.figures);
      return {
        svg: sky(P) +
          layer(0.4, `<path d="M250 1180 V650 A290 290 0 0 1 830 650 V1180Z" fill="${P.lamp}" opacity=".9"/>
            <path d="M310 1180 V660 A230 230 0 0 1 770 660 V1180Z" fill="${P.haze}"/>`) +
          layer(0.7, `<path d="M-300 -300 H1380 V2220 H-300Z M236 1190 V646 A304 304 0 0 1 844 646 V1190Z" fill-rule="evenodd" fill="${P.ground}"/>
            <path d="M236 1190 V646 A304 304 0 0 1 844 646 V1190" fill="none" stroke="${P.mid}" stroke-width="22"/>
            <path d="M236 1190 H844 L1240 2220 H-160Z" fill="${P.lamp}" opacity=".4"/>`) +
          layer(1.05, people({ ...shot, figures: count }, 1215, 640, 540, 250)) +
          layer(1.3, fogBank(P, 1150, 0.4)) + layer(1.5, rain(rnd, 40, P.haze, 0.22)),
        update(t, local, p, stage) { moveFog(stage, t, 20); moveRain(stage, t, 1300); },
      };
    },

    clock(shot, P) {
      const match = /^(\d{1,2}):(\d{2})$/.exec(shot.label || "");
      const minutes = match ? (Number(match[1]) % 12) * 60 + Number(match[2]) : 0;
      return {
        svg: layer(0, `<rect x="-300" y="-300" width="1680" height="2520" fill="${P.back}"/>`) +
          layer(0.4, halo("clock", 540, 760, 820, P.lamp, 0.55)) +
          layer(1, `<circle cx="540" cy="760" r="350" fill="${P.ink}"/><circle cx="540" cy="760" r="322" fill="${P.bone}"/>
            ${range(60).map((i) => `<path d="M540 ${i % 5 ? 462 : 456} V${i % 5 ? 478 : 506}" stroke="${P.ink}" stroke-width="${i % 5 ? 5 : 15}" transform="rotate(${i * 6} 540 760)"/>`).join("")}
            <path class="hour" d="M540 800 V596" stroke="${P.ink}" stroke-width="26" stroke-linecap="round"/>
            <path class="minute" d="M540 820 V500" stroke="${P.ink}" stroke-width="16" stroke-linecap="round"/>
            <path class="second" d="M540 850 V480" stroke="${P.red}" stroke-width="7" stroke-linecap="round"/><circle cx="540" cy="760" r="22" fill="${P.red}"/>
            ${match ? "" : plate(shot.label, 540, 960, P)}`),
        update(t, local, p, stage) {
          const e = 1 - Math.pow(1 - Math.min(1, local / 1.3), 3);
          const now = minutes - 45 * (1 - e);
          const turn = (name, angle) => stage.querySelector(name).setAttribute("transform", `rotate(${angle.toFixed(2)} 540 760)`);
          turn(".hour", now * 0.5);
          turn(".minute", now * 6);
          const whole = Math.floor(local), part = Math.min(1, (local - whole) / 0.12);
          turn(".second", (whole + part) * 6 + 270);
          popPlate(stage, local, 0.6);
        },
      };
    },

    woods(shot, P, rnd) {
      const trunks = (n, width, colour, top) => range(n).map((i) => {
        const x = -260 + (i + rnd() * 0.7) * (1600 / n), w = width * (0.7 + rnd() * 0.6), lean = (rnd() - 0.5) * 60;
        return `<path d="M${x.toFixed(0)} 1300 L${(x + lean).toFixed(0)} ${top} H${(x + lean + w * 0.6).toFixed(0)} L${(x + w).toFixed(0)} 1300Z" fill="${colour}"/>
          <path d="M${(x + lean * 0.5 + w / 2).toFixed(0)} ${(620 + rnd() * 160).toFixed(0)} l${rnd() > 0.5 ? 150 : -150} -${(90 + rnd() * 90).toFixed(0)}" stroke="${colour}" stroke-width="${(w * 0.28).toFixed(0)}" stroke-linecap="round"/>`;
      }).join("");
      return {
        svg: sky(P) + layer(0.1, `${halo("moonlight", 700, 520, 520, P.bone, 0.45)}<circle cx="700" cy="520" r="120" fill="${P.bone}"/>`) +
          layer(0.35, trunks(11, 46, P.mid, -300)) + layer(0.5, fogBank(P, 960, 0.4)) +
          layer(0.7, trunks(6, 90, P.slate, -300)) +
          layer(0.95, `<path class="torch" fill="${P.lamp}" opacity=".34"/><path d="M-300 1180 Q200 1120 620 1170 T1380 1140 V2220 H-300Z" fill="${P.ground}"/>${people(shot, 1200, 400, 420, 190)}`) +
          layer(1.4, `<path d="M-300 -300 H60 Q10 500 96 2220 H-300Z M1380 -300 H1010 Q1080 600 984 2220 H1380Z" fill="${P.deep}"/>`),
        update(t, local, p, stage) {
          moveFog(stage, t, 18);
          const swing = Math.sin(t * 0.9) * 90;
          stage.querySelector(".torch").setAttribute("d", shot.figures > 0 ? `M450 1010 L1240 ${(740 + swing).toFixed(0)} V${(1080 + swing).toFixed(0)}Z` : "M0 0");
        },
      };
    },

    station(shot, P, rnd) {
      return {
        svg: sky(P) + layer(0.15, stars(rnd, 50, 480)) +
          layer(0.45, `<path d="M-300 900 Q200 820 700 880 T1380 850 V1200 H-300Z" fill="${P.slate}"/>`) +
          layer(0.7, `<g class="train"><rect x="0" y="780" width="1500" height="250" rx="24" fill="${P.mid}"/><rect x="0" y="940" width="1500" height="18" fill="${P.red}"/>
            ${range(9).map((i) => `<rect x="${40 + i * 162}" y="826" width="112" height="86" rx="8" fill="${i % 4 === 2 ? P.deep : P.lamp}"/>`).join("")}</g>`) +
          layer(0.95, `<rect x="-300" y="1060" width="1680" height="1200" fill="${P.ground}"/><rect x="-300" y="1060" width="1680" height="20" fill="${P.bone}" opacity=".8"/>
            <path d="M120 1060 V430 M960 1060 V430" stroke="${P.deep}" stroke-width="28"/><path d="M-300 440 L-240 380 H1320 L1380 440Z" fill="${P.deep}"/>
            ${halo("p1", 540, 470, 380, P.lamp, 0.7)}<rect x="500" y="440" width="80" height="22" fill="${P.lamp}"/>
            ${shot.label ? `<rect x="190" y="560" width="700" height="140" rx="10" fill="${P.bone}"/><rect x="204" y="574" width="672" height="112" rx="6" fill="none" stroke="${P.ink}" stroke-width="7"/>
              <text x="540" y="${630 + fitted(shot.label, 82, 620) * 0.35}" text-anchor="middle" font-family="${FONT}" font-weight="800" font-size="${fitted(shot.label, 82, 620)}" fill="${P.ink}">${esc(shot.label)}</text>` : ""}`) +
          layer(1.15, people(shot, 1240, 460, 340, 220)) + layer(1.4, rain(rnd, 60, P.haze, 0.3)),
        update(t, local, p, stage) {
          moveRain(stage, t);
          stage.querySelector(".train").setAttribute("transform", `translate(${(1200 - 2900 * p).toFixed(1)} 0)`);
        },
      };
    },

    document(shot, P, rnd) {
      const label = shot.label || "STATEMENT";
      const size = fitted(label, 104, 560);
      const lines = range(8).filter((i) => i !== 3 && i !== 4).map((i) => {
        const y = 560 + i * 62, end = 480 + rnd() * 330;
        return `<path d="M262 ${y} H${end.toFixed(0)}" stroke="#8E8266" stroke-width="13" stroke-linecap="round" data-draw="${(i * 0.13).toFixed(2)},${(i * 0.13 + 0.5).toFixed(2)}"/>`;
      }).join("");
      return {
        svg: layer(0, `<rect x="-300" y="-300" width="1680" height="2520" fill="${P.back}"/>`) +
          layer(0.5, halo("lampdoc", 620, 700, 860, P.lamp, 0.5)) +
          layer(1, `<g transform="rotate(-2.5 540 780)"><rect x="196" y="396" width="720" height="720" fill="${P.ink}" opacity=".55"/>
              <rect x="176" y="376" width="720" height="720" fill="${P.paper}"/>
              <path d="M262 470 H470" stroke="${P.ink}" stroke-width="20" stroke-linecap="round"/><circle cx="800" cy="470" r="40" fill="none" stroke="${P.red}" stroke-width="9"/>
              ${lines}
              <path d="M246 778 H826" stroke="${P.lamp}" stroke-width="${size * 1.15}" opacity=".85" data-draw="0.55,1.15"/>
              <text x="536" y="${778 + size * 0.36}" text-anchor="middle" font-family="${FONT}" font-weight="800" font-size="${size}" fill="${P.ink}">${esc(label)}</text></g>`),
      };
    },
  };

  window.GLOAM = { SCENES, OBJECTS, moodPalette, random };
})();
