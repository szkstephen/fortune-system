const state = {
  mode: "mine",
  customProfile: null,
  requestId: 0,
};

const areaMeta = {
  "工作": { mark: "事", className: "work" },
  "人际": { mark: "和", className: "social" },
  "财运": { mark: "财", className: "wealth" },
  "情感": { mark: "缘", className: "love" },
  "情绪": { mark: "心", className: "mood" },
  "健康": { mark: "养", className: "health" },
};
const areaOrder = ["工作", "人际", "财运", "情感", "情绪", "健康"];
const svgNamespace = "http://www.w3.org/2000/svg";

const elements = {
  targetDate: document.querySelector("#target-date"),
  customPanel: document.querySelector("#custom-panel"),
  customForm: document.querySelector("#custom-form"),
  loading: document.querySelector("#loading"),
  error: document.querySelector("#error-state"),
  errorMessage: document.querySelector("#error-message"),
  content: document.querySelector("#fortune-content"),
  modeLabel: document.querySelector("#mode-label"),
  heroDate: document.querySelector("#hero-date"),
  heroSummary: document.querySelector("#hero-summary"),
  overallScore: document.querySelector("#overall-score"),
  yiList: document.querySelector("#yi-list"),
  jiList: document.querySelector("#ji-list"),
  fortuneRadar: document.querySelector("#fortune-radar"),
  areaGrid: document.querySelector("#area-grid"),
};

function toLocalISO(date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function shiftDate(days) {
  const current = new Date(`${elements.targetDate.value}T12:00:00`);
  current.setDate(current.getDate() + days);
  elements.targetDate.value = toLocalISO(current);
  loadFortune();
}

function scoreTone(score) {
  if (score >= 3.5) return "high";
  if (score <= 2.5) return "low";
  return "steady";
}

function scoreSummary(score) {
  if (score >= 4) return "气象舒展，适合把精力放在真正重要的事上。";
  if (score >= 3.5) return "整体向好，顺着节奏推进会比用力过猛更有效。";
  if (score > 2.5) return "运势平稳，守住节奏、处理好细节就是今天的赢面。";
  if (score > 2) return "今天适合收一收力度，先稳住状态，再处理外部变化。";
  return "外部阻力偏强，把目标拆小、保留余地更重要。";
}

function formatDate(dateString, weekday) {
  const value = new Date(`${dateString}T12:00:00`);
  return `${value.getFullYear()} 年 ${value.getMonth() + 1} 月 ${value.getDate()} 日 · ${weekday}`;
}

function renderTags(container, items) {
  container.replaceChildren(...items.map((item) => {
    const span = document.createElement("span");
    span.textContent = item;
    return span;
  }));
}

function radarPoint(centerX, centerY, radius, index) {
  const angle = (-90 + index * 60) * Math.PI / 180;
  return [
    centerX + Math.cos(angle) * radius,
    centerY + Math.sin(angle) * radius,
  ];
}

function pointsAttribute(points) {
  return points.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
}

function appendSvgElement(parent, tagName, attributes = {}) {
  const element = document.createElementNS(svgNamespace, tagName);
  Object.entries(attributes).forEach(([name, value]) => element.setAttribute(name, value));
  parent.append(element);
  return element;
}

function renderRadarChart(areas, overallScore) {
  const centerX = 280;
  const centerY = 215;
  const radius = 142;
  const svg = appendSvgElement(document.createDocumentFragment(), "svg", {
    viewBox: "0 0 560 430",
    role: "img",
    "aria-labelledby": "radar-title radar-description",
  });

  const title = appendSvgElement(svg, "title", { id: "radar-title" });
  title.textContent = "六维运势雷达图";
  const description = appendSvgElement(svg, "desc", { id: "radar-description" });
  description.textContent = `${areaOrder.map((name) => `${name}${areas[name]?.score.toFixed(1) || "--"}分`).join("，")}，综合${overallScore.toFixed(1)}分。`;

  for (let level = 1; level <= 5; level += 1) {
    appendSvgElement(svg, "polygon", {
      class: "radar-grid-line",
      points: pointsAttribute(areaOrder.map((_name, index) => radarPoint(centerX, centerY, radius * level / 5, index))),
    });
  }

  areaOrder.forEach((_name, index) => {
    const [endX, endY] = radarPoint(centerX, centerY, radius, index);
    appendSvgElement(svg, "line", {
      class: "radar-axis-line",
      x1: centerX,
      y1: centerY,
      x2: endX,
      y2: endY,
    });
  });

  const scorePoints = areaOrder.map((name, index) => {
    const score = Math.max(0, Math.min(5, areas[name]?.score || 0));
    return radarPoint(centerX, centerY, radius * score / 5, index);
  });
  appendSvgElement(svg, "polygon", {
    class: "radar-score-shape",
    points: pointsAttribute(scorePoints),
  });
  scorePoints.forEach(([x, y]) => {
    appendSvgElement(svg, "circle", { class: "radar-score-point", cx: x, cy: y, r: 4 });
  });

  const labelPositions = [
    [280, 38], [463, 111], [463, 326], [280, 411], [97, 326], [97, 111],
  ];
  areaOrder.forEach((name, index) => {
    const [x, y] = labelPositions[index];
    const label = appendSvgElement(svg, "text", {
      class: "radar-label",
      x,
      y,
      "text-anchor": "middle",
    });
    label.textContent = `${name} ${areas[name]?.score.toFixed(1) || "--"}`;
  });

  appendSvgElement(svg, "circle", {
    class: "radar-center-disc",
    cx: centerX,
    cy: centerY,
    r: 26,
  });
  const score = appendSvgElement(svg, "text", {
    class: `radar-center-score tone-${scoreTone(overallScore)}`,
    x: centerX,
    y: centerY - 2,
    "text-anchor": "middle",
  });
  score.textContent = overallScore.toFixed(1);
  const scale = appendSvgElement(svg, "text", {
    class: "radar-center-scale",
    x: centerX,
    y: centerY + 13,
    "text-anchor": "middle",
  });
  scale.textContent = "/ 5 · 综合";

  elements.fortuneRadar.replaceChildren(svg);
}

function renderAreas(areas) {
  const cards = areaOrder.filter((name) => areas[name]).map((name) => {
    const area = areas[name];
    const meta = areaMeta[name] || { mark: "观", className: "steady" };
    const canonicalScore = area.score;
    const card = document.createElement("article");
    card.className = `area-card area-${meta.className}`;

    const header = document.createElement("div");
    header.className = "area-header";
    header.innerHTML = `
      <span class="area-mark" aria-hidden="true">${meta.mark}</span>
      <div><h3>${name}</h3><span class="area-status">${scoreTone(canonicalScore) === "high" ? "宜发挥" : scoreTone(canonicalScore) === "low" ? "宜收敛" : "宜稳行"}</span></div>
      <strong class="area-score tone-${scoreTone(canonicalScore)}">${canonicalScore.toFixed(1)}</strong>
    `;

    const meter = document.createElement("div");
    meter.className = "score-meter";
    meter.setAttribute("aria-label", `${name}评分 ${canonicalScore.toFixed(1)} 分`);
    const fill = document.createElement("span");
    fill.style.width = `${canonicalScore * 20}%`;
    meter.append(fill);

    const text = document.createElement("p");
    text.textContent = area.text;

    const evidence = document.createElement("details");
    evidence.className = "area-evidence";
    const evidenceSummary = document.createElement("summary");
    evidenceSummary.textContent = "查看依据";
    const evidenceList = document.createElement("ul");
    (area.evidence || []).forEach((item) => {
      const row = document.createElement("li");
      const source = document.createElement("span");
      source.className = `evidence-source evidence-${item.polarity || "neutral"}`;
      source.textContent = item.source || "综合";
      const description = document.createElement("span");
      description.textContent = item.text;
      row.append(source, description);
      evidenceList.append(row);
    });
    evidence.append(evidenceSummary, evidenceList);

    card.append(header, meter, text);
    if (area.evidence?.length) card.append(evidence);
    return card;
  });
  elements.areaGrid.replaceChildren(...cards);
}

function render(result) {
  elements.heroDate.textContent = formatDate(result.date, result.weekday);
  elements.modeLabel.textContent = state.mode === "mine" ? "我的每日运程" : "自定义命盘测算";
  elements.overallScore.textContent = result.overall_score.toFixed(1);
  elements.heroSummary.textContent = result.overall_summary || scoreSummary(result.overall_score);
  document.querySelector(".score-seal").dataset.tone = scoreTone(result.overall_score);
  renderTags(elements.yiList, result.yi);
  renderTags(elements.jiList, result.ji);
  renderRadarChart(result.areas, result.overall_score);
  renderAreas(result.areas);
}

function setView(view, message = "") {
  elements.loading.hidden = view !== "loading";
  elements.error.hidden = view !== "error";
  elements.content.hidden = view !== "content";
  if (view === "error") elements.errorMessage.textContent = message;
}

async function loadFortune() {
  if (state.mode === "custom" && !state.customProfile) {
    setView("content");
    return;
  }

  const requestId = ++state.requestId;
  setView("loading");
  const targetDate = elements.targetDate.value;
  const options = {};
  let url = `/api/fortune?date=${encodeURIComponent(targetDate)}`;

  if (state.mode === "custom") {
    url = "/api/fortune/custom";
    options.method = "POST";
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify({ ...state.customProfile, target_date: targetDate });
  }

  try {
    const response = await fetch(url, options);
    const result = await response.json();
    if (requestId !== state.requestId) return;
    if (!response.ok) throw new Error(result.error || "服务暂时不可用");
    render(result);
    setView("content");
  } catch (error) {
    if (requestId !== state.requestId) return;
    setView("error", error.message || "请稍后重试");
  }
}

document.querySelectorAll(".mode-button").forEach((button) => {
  button.addEventListener("click", () => {
    state.mode = button.dataset.mode;
    document.querySelectorAll(".mode-button").forEach((item) => {
      const active = item === button;
      item.classList.toggle("is-active", active);
      item.setAttribute("aria-selected", String(active));
    });
    elements.customPanel.hidden = state.mode !== "custom";
    if (state.mode === "mine" || state.customProfile) loadFortune();
  });
});

elements.customForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const data = new FormData(elements.customForm);
  state.customProfile = {
    birth_date: data.get("birth_date"),
    birth_time: data.get("birth_time"),
    gender: data.get("gender"),
  };
  loadFortune();
});

elements.targetDate.addEventListener("change", loadFortune);
document.querySelector("#previous-day").addEventListener("click", () => shiftDate(-1));
document.querySelector("#next-day").addEventListener("click", () => shiftDate(1));
document.querySelector("#today-button").addEventListener("click", () => {
  elements.targetDate.value = document.body.dataset.today;
  loadFortune();
});
document.querySelector("#retry-button").addEventListener("click", loadFortune);

loadFortune();
