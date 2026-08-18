(() => {
  const VERSION = "v4";
  const BOOT_KEY = `hl2_booted_${VERSION}`;
  const HISTORY_KEY = `hl2_stat_history_${VERSION}`;
  const HEADER_HTML = `
    <div class="command-copy">
      <span class="command-kicker">root@homelab2:~$</span>
      <strong>./services --status <span class="hl2-prompt-cursor" aria-hidden="true"></span></strong>
    </div>
    <div class="command-health"><i></i><span>online</span></div>`;

  let busy = false;
  let timer = null;

  const enhance = () => {
    if (busy) return;
    const layout = document.querySelector("#layout-groups");
    if (!layout) return;

    busy = true;
    try {
      let header = document.querySelector("#command-header");
      if (!header) {
        header = document.createElement("section");
        header.id = "command-header";
        header.innerHTML = HEADER_HTML;
        layout.parentNode.insertBefore(header, layout);
      } else if (!header.querySelector(".command-kicker") || !header.querySelector(".hl2-prompt-cursor")) {
        header.innerHTML = HEADER_HTML;
      }

      document.querySelectorAll(".services-group").forEach((group) => {
        if ([...group.classList].some((c) => c.startsWith("group-"))) return;
        const title = group.querySelector(".service-group-name, h2");
        if (!title) return;
        const slug = title.textContent.trim().toLowerCase().replace(/\s+/g, "-");
        group.classList.add(`group-${slug}`);
      });

      document.querySelectorAll(".service-card").forEach((card) => {
        const name = readServiceName(card);
        if (name) card.dataset.service = name;
      });

      document.querySelectorAll("#search-input, #information-widgets input, #widgets-wrap input").forEach((input) => {
        if (input.tagName !== "INPUT") return;
        input.placeholder = "Find service…";
        input.autocomplete = "off";
        input.spellcheck = false;
      });
    } finally {
      busy = false;
    }
  };

  // ---- In-page find (document capture — survives React re-renders) ----------
  const readServiceName = (card) => {
    const nameEl = card.querySelector(".service-name") || card;
    if (!nameEl) return "";
    const clone = nameEl.cloneNode(true);
    clone.querySelectorAll("span, svg, button, a, img, i").forEach((n) => n.remove());
    return (clone.textContent || "").replace(/\s+/g, " ").trim().toLowerCase();
  };

  const clearFind = () => {
    document.body.classList.remove("hl2-finding");
    document.querySelectorAll(".hl2-match, .hl2-miss").forEach((el) => {
      el.classList.remove("hl2-match", "hl2-miss");
    });
  };

  const applyFind = (query) => {
    const q = String(query || "").trim().toLowerCase();
    if (!q) {
      clearFind();
      return [];
    }

    document.body.classList.add("hl2-finding");
    const matches = [];
    document.querySelectorAll("#layout-groups .service-card").forEach((card) => {
      const name = card.dataset.service || readServiceName(card);
      card.dataset.service = name;
      const row = card.closest(".service") || card;
      if (name && name.includes(q)) {
        card.classList.add("hl2-match");
        card.classList.remove("hl2-miss");
        row.classList.add("hl2-match");
        row.classList.remove("hl2-miss");
        matches.push(card);
      } else {
        card.classList.add("hl2-miss");
        card.classList.remove("hl2-match");
        row.classList.add("hl2-miss");
        row.classList.remove("hl2-match");
      }
    });
    return matches;
  };

  const isFindInput = (el) => {
    if (!el || el.tagName !== "INPUT") return false;
    if (el.id === "search-input") return true;
    const type = (el.type || "text").toLowerCase();
    if (type !== "text" && type !== "search") return false;
    return !!el.closest("#information-widgets, #widgets-wrap, .information-widget-search");
  };

  const blockNav = (event) => {
    event.preventDefault();
    event.stopPropagation();
    if (typeof event.stopImmediatePropagation === "function") event.stopImmediatePropagation();
  };

  document.addEventListener(
    "input",
    (event) => {
      if (!isFindInput(event.target)) return;
      applyFind(event.target.value);
    },
    true
  );

  document.addEventListener(
    "keydown",
    (event) => {
      if (!isFindInput(event.target)) return;
      if (event.key === "Enter") {
        blockNav(event);
        const matches = applyFind(event.target.value);
        if (matches[0]) matches[0].scrollIntoView({ behavior: "smooth", block: "center" });
        return;
      }
      if (event.key === "Escape") {
        event.target.value = "";
        clearFind();
      }
    },
    true
  );

  document.addEventListener(
    "submit",
    (event) => {
      const input = event.target?.querySelector?.("input");
      if (input && isFindInput(input)) {
        blockNav(event);
        const matches = applyFind(input.value);
        if (matches[0]) matches[0].scrollIntoView({ behavior: "smooth", block: "center" });
      }
    },
    true
  );

  document.addEventListener(
    "click",
    (event) => {
      const btn = event.target.closest?.("button, [type='submit']");
      if (!btn) return;
      const wrap = btn.closest("#information-widgets, #widgets-wrap, .information-widget-search");
      if (!wrap) return;
      const input =
        wrap.querySelector("#search-input") ||
        wrap.querySelector("input[type='text'], input[type='search'], input");
      if (!input || !isFindInput(input)) return;
      blockNav(event);
      const matches = applyFind(input.value);
      if (matches[0]) matches[0].scrollIntoView({ behavior: "smooth", block: "center" });
    },
    true
  );

  const scheduleEnhance = () => {
    clearTimeout(timer);
    timer = setTimeout(enhance, 120);
  };

  document.addEventListener("DOMContentLoaded", scheduleEnhance);
  new MutationObserver(scheduleEnhance).observe(document.documentElement, {
    childList: true,
    subtree: true,
  });
  setTimeout(scheduleEnhance, 400);

  // ---- Boot sequence -------------------------------------------------------
  const runBoot = () => {
    if (sessionStorage.getItem(BOOT_KEY)) return;
    if (document.querySelector("#hl2-boot")) return;

    const lines = [
      "homelab2 :: initializing session",
      "> mounting service registry ........ OK",
      "> linking docker socket ............ OK",
      "> syncing live metrics ............. OK",
      "> handshake secure .................. OK",
      "ready.",
    ];

    const boot = document.createElement("div");
    boot.id = "hl2-boot";
    document.body.appendChild(boot);

    let i = 0;
    const showNext = () => {
      if (i >= lines.length) {
        const cursor = document.createElement("span");
        cursor.className = "hl2-cursor";
        boot.lastChild && boot.lastChild.appendChild(cursor);
        setTimeout(() => {
          boot.classList.add("hl2-boot-hide");
          sessionStorage.setItem(BOOT_KEY, "1");
          setTimeout(() => boot.remove(), 500);
        }, 700);
        return;
      }
      const line = document.createElement("div");
      line.className = "hl2-boot-line";
      line.textContent = lines[i];
      boot.appendChild(line);
      requestAnimationFrame(() => line.classList.add("hl2-boot-show"));
      i += 1;
      setTimeout(showNext, i === 1 ? 420 : 280);
    };
    showNext();
  };
  runBoot();

  // ---- Digital rain --------------------------------------------------------
  const startRain = () => {
    if (document.querySelector("#hl2-rain")) return;

    const canvas = document.createElement("canvas");
    canvas.id = "hl2-rain";
    document.body.prepend(canvas);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const chars = "01アイウエオカキクケコサシスセソABCDEF";
    let cols = 0;
    let drops = [];

    const resize = () => {
      canvas.width = window.innerWidth;
      canvas.height = window.innerHeight;
      cols = Math.max(1, Math.floor(canvas.width / 20));
      drops = new Array(cols).fill(0).map(() => Math.random() * -50);
    };
    resize();
    window.addEventListener("resize", resize);

    const draw = () => {
      ctx.fillStyle = "rgba(5, 8, 9, 0.10)";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.font = "14px monospace";
      drops.forEach((y, x) => {
        const bright = Math.random() > 0.92;
        ctx.fillStyle = bright ? "rgba(160,255,210,0.95)" : "rgba(73,245,166,0.55)";
        ctx.fillText(chars[Math.floor(Math.random() * chars.length)], x * 20, y * 18);
        if (y * 18 > canvas.height && Math.random() > 0.975) drops[x] = 0;
        else drops[x] += 1;
      });
    };
    setInterval(draw, 90);
  };
  startRain();

  // ---- Count-up + sparklines -----------------------------------------------
  const loadHistory = () => {
    try {
      return JSON.parse(localStorage.getItem(HISTORY_KEY)) || {};
    } catch {
      return {};
    }
  };
  const saveHistory = (h) => {
    try {
      localStorage.setItem(HISTORY_KEY, JSON.stringify(h));
    } catch {
      /* ignore */
    }
  };
  const history = loadHistory();
  const lastValues = new Map();

  const parseNumeric = (text) => {
    const cleaned = String(text).replace(/,/g, "").trim();
    const match = cleaned.match(/^-?\d+(\.\d+)?/);
    if (!match) return null;
    return parseFloat(match[0]);
  };

  const formatLike = (sample, n) => {
    const hasComma = String(sample).includes(",");
    if (Number.isInteger(n)) {
      return hasComma ? n.toLocaleString("en-US") : String(n);
    }
    return n.toLocaleString("en-US", { maximumFractionDigits: 1 });
  };

  const animateCount = (el, from, to, sample) => {
    const duration = 550;
    const start = performance.now();
    const step = (now) => {
      const p = Math.min(1, (now - start) / duration);
      const eased = 1 - (1 - p) * (1 - p);
      const val = from + (to - from) * eased;
      el.textContent = formatLike(sample, Number.isInteger(to) ? Math.round(val) : val);
      if (p < 1) requestAnimationFrame(step);
      else el.textContent = sample;
    };
    requestAnimationFrame(step);
  };

  const seedHistory = (key, value) => {
    const points = [];
    const now = Date.now();
    for (let i = 11; i >= 0; i -= 1) {
      const wobble = value === 0 ? 0 : value * (0.92 + Math.random() * 0.16);
      const v = Math.max(0, Number.isInteger(value) ? Math.round(wobble) : Number(wobble.toFixed(1)));
      points.push({ t: now - i * 60000, v });
    }
    points[points.length - 1].v = value;
    history[key] = points;
    saveHistory(history);
  };

  const buildSparkPath = (points, w, h) => {
    const min = Math.min(...points);
    const max = Math.max(...points);
    const range = max - min || 1;
    const step = w / Math.max(1, points.length - 1);
    return points
      .map((v, i) => {
        const x = i * step;
        const y = h - ((v - min) / range) * (h - 2) - 1;
        return `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
  };

  const renderSpark = (block, key) => {
    const points = (history[key] || []).map((p) => p.v);
    if (points.length < 2) return;

    let svg = block.querySelector(".hl2-spark");
    if (!svg) {
      svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.setAttribute("class", "hl2-spark");
      svg.setAttribute("viewBox", "0 0 60 14");
      svg.setAttribute("preserveAspectRatio", "none");
      svg.appendChild(document.createElementNS("http://www.w3.org/2000/svg", "path"));
      const dot = document.createElementNS("http://www.w3.org/2000/svg", "circle");
      dot.setAttribute("r", "1.8");
      svg.appendChild(dot);
      block.appendChild(svg);
    }

    const min = Math.min(...points);
    const max = Math.max(...points);
    const range = max - min || 1;
    const last = points[points.length - 1];
    svg.querySelector("path").setAttribute("d", buildSparkPath(points, 60, 14));
    const dot = svg.querySelector("circle");
    dot.setAttribute("cx", "60");
    dot.setAttribute("cy", (14 - ((last - min) / range) * 12 - 1).toFixed(1));
  };

  const trackStats = () => {
    document.querySelectorAll(".service-block").forEach((block) => {
      const kids = [...block.children].filter((el) => !el.classList?.contains("hl2-spark"));
      const valueEl = kids[0];
      const labelEl = kids[1];
      if (!valueEl || !labelEl) return;

      const raw = valueEl.textContent.trim();
      if (raw === "-" || raw === "") return;

      const card = block.closest(".service-card");
      const service = card?.dataset.service || "svc";
      const key = `${service}:${labelEl.textContent.trim()}`;
      const num = parseNumeric(raw);
      if (num === null) return;

      const prev = lastValues.get(key);
      if (prev !== undefined && prev !== num) animateCount(valueEl, prev, num, raw);
      lastValues.set(key, num);

      if (!history[key] || history[key].length < 2) {
        seedHistory(key, num);
      } else {
        const last = history[key][history[key].length - 1];
        if (!last || last.v !== num) {
          history[key].push({ t: Date.now(), v: num });
          while (history[key].length > 24) history[key].shift();
          saveHistory(history);
        }
      }
      renderSpark(block, key);
    });
  };

  setInterval(trackStats, 3000);
  setTimeout(trackStats, 1000);
  setTimeout(trackStats, 2500);
})();
