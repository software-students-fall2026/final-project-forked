// ---- editor state ----
const root = document.getElementById("decorator");
const canvas = document.getElementById("decorate-canvas");
const ctx = canvas.getContext("2d");

const roomSelect = document.getElementById("tray-room");
const trayStickers = document.getElementById("tray-stickers");
const trayModeHint = document.getElementById("tray-mode-hint");
const addModeBtn = document.getElementById("add-mode-btn");
const swapBtn = document.getElementById("swap-btn");
const flipBtn = document.getElementById("flip-btn");
const deleteBtn = document.getElementById("delete-btn");
const downloadBtn = document.getElementById("download-btn");

let photo = null;         // the room photo's Image; its size becomes canvas.width/height
let placements = [];      // every sticker on the canvas, in drawing order (last = on top)
let maskedBoxes = [];     // original [x1, y1, x2, y2] regions cleared when a photo item moves/swaps/deletes
let allTrayStickers = []; // all stickers fetched from /api/stickers, sorted by object type
let selected = null;      // the placement currently selected, or null
let drag = null;          // what the current drag is doing: move / resize / rotate
let swapMode = false;     // false = Add Sticker mode, true = Swap selected item in-place

const HANDLE_R = 8;
const ROTATE_OFFSET = 28;

function updateToolbar() {
  const hasSelection = Boolean(selected);
  if (!hasSelection) swapMode = false;

  if (addModeBtn) {
    addModeBtn.classList.toggle("active", !swapMode);
  }
  if (swapBtn) {
    swapBtn.disabled = !hasSelection;
    swapBtn.classList.toggle("active", swapMode);
  }
  if (trayModeHint) {
    trayModeHint.innerHTML = swapMode
      ? "<strong>Swap Mode:</strong> Filter by object type below and click a sticker to replace your selected item."
      : "<strong>Add Mode:</strong> Filter by object type below and click a sticker to add it to your room.";
  }
  if (flipBtn) flipBtn.disabled = !hasSelection;
  if (deleteBtn) deleteBtn.disabled = !hasSelection;
}

function detachFromPhoto(placement) {
  if (placement && placement.originBbox) {
    maskedBoxes.push(placement.originBbox);
    placement.originBbox = null;
  }
}

function drawSelection(p) {
  const scale = canvas.width / (canvas.getBoundingClientRect().width || canvas.width);
  const r = HANDLE_R * scale;
  const rotDist = ROTATE_OFFSET * scale;

  ctx.save();
  ctx.translate(p.x, p.y);
  ctx.rotate(p.rotation);

  ctx.strokeStyle = swapMode ? "#ff9800" : "#00bcd4";
  ctx.lineWidth = Math.max(2, 2 * scale);
  ctx.setLineDash([6 * scale, 4 * scale]);
  ctx.strokeRect(-p.w / 2, -p.h / 2, p.w, p.h);
  ctx.setLineDash([]);

  // Stem to rotation handle
  ctx.beginPath();
  ctx.moveTo(0, -p.h / 2);
  ctx.lineTo(0, -p.h / 2 - rotDist);
  ctx.stroke();

  // Rotation handle (top center)
  ctx.fillStyle = "#ffffff";
  ctx.beginPath();
  ctx.arc(0, -p.h / 2 - rotDist, r, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  // Resize handle (bottom-right corner)
  ctx.fillRect(p.w / 2 - r, p.h / 2 - r, r * 2, r * 2);
  ctx.strokeRect(p.w / 2 - r, p.h / 2 - r, r * 2, r * 2);

  ctx.restore();
}

function draw(withHandles = true) {
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(photo, 0, 0);

  // Blur-patch any original background item that was moved, swapped, or deleted
  for (const [x1, y1, x2, y2] of maskedBoxes) {
    ctx.save();
    ctx.beginPath();
    ctx.rect(x1, y1, x2 - x1, y2 - y1);
    ctx.clip();
    ctx.filter = "blur(18px)";
    ctx.drawImage(photo, 0, 0);
    ctx.restore();
  }

  for (const p of placements) {
    ctx.save();
    ctx.translate(p.x, p.y);          // move the origin to the sticker's center
    ctx.rotate(p.rotation);
    ctx.scale(p.flipped ? -1 : 1, 1); // flip mirrors around the center
    ctx.drawImage(p.img, -p.w / 2, -p.h / 2, p.w, p.h);
    ctx.restore();
  }
  if (withHandles && selected) drawSelection(selected);
}

function toPhoto(event) {
  const r = canvas.getBoundingClientRect();
  return {
    x: (event.clientX - r.left) * (canvas.width / r.width),
    y: (event.clientY - r.top) * (canvas.height / r.height),
  };
}

function toLocal(p, pt) {
  const dx = pt.x - p.x, dy = pt.y - p.y;
  const c = Math.cos(-p.rotation), s = Math.sin(-p.rotation);
  return { x: dx * c - dy * s, y: dx * s + dy * c };
}

function hitHandle(p, pt) {
  const scale = canvas.width / (canvas.getBoundingClientRect().width || canvas.width);
  const hitR = HANDLE_R * scale * 1.6;
  const rotDist = ROTATE_OFFSET * scale;
  const l = toLocal(p, pt);

  if (Math.hypot(l.x, l.y - (-p.h / 2 - rotDist)) <= hitR) return "rotate";
  if (Math.abs(l.x - p.w / 2) <= hitR && Math.abs(l.y - p.h / 2) <= hitR) return "resize";
  return null;
}

function hitSticker(pt) {
  for (let i = placements.length - 1; i >= 0; i--) {   // topmost first
    const p = placements[i], l = toLocal(p, pt);
    if (Math.abs(l.x) <= p.w / 2 && Math.abs(l.y) <= p.h / 2) return p;
  }
  return null;
}

async function loadImage(src) {
  const img = new Image();
  img.crossOrigin = "anonymous";
  img.src = src;
  await img.decode();
  return img;
}

async function addOrSwapSticker(sticker) {
  const img = await loadImage(sticker.image);
  const aspect = img.naturalHeight / (img.naturalWidth || 1);

  if (swapMode && selected) {
    detachFromPhoto(selected);
    selected.img = img;
    selected.h = selected.w * aspect;
    selected.label = sticker.label;
    selected.category = sticker.category;
    swapMode = false;
  } else {
    const w = Math.min(canvas.width * 0.25, img.naturalWidth || 150);
    const placement = {
      img,
      x: canvas.width / 2,
      y: canvas.height / 2,
      w,
      h: w * aspect,
      rotation: 0,
      flipped: false,
      label: sticker.label,
      category: sticker.category,
    };
    placements.push(placement);
    selected = placement;
  }

  updateToolbar();
  draw();
}

async function preloadRoomItems(roomKey) {
  if (!roomKey) return;
  const res = await fetch(`/api/rooms/${encodeURIComponent(roomKey)}/stickers`);
  if (!res.ok) return;
  const data = await res.json();

  for (const sticker of data.stickers) {
    if (!sticker.bbox) continue;
    const [x1, y1, x2, y2] = sticker.bbox;
    const img = await loadImage(sticker.image);
    const w = x2 - x1;
    const h = y2 - y1;
    placements.push({
      img,
      x: x1 + w / 2,
      y: y1 + h / 2,
      w,
      h,
      rotation: 0,
      flipped: false,
      label: sticker.label,
      category: sticker.category,
      originBbox: [x1, y1, x2, y2],
    });
  }
}

function renderTrayStickers(selectedCategory = "ALL") {
  if (!trayStickers) return;
  trayStickers.innerHTML = "";

  const filtered =
    selectedCategory === "ALL"
      ? allTrayStickers
      : allTrayStickers.filter(
          (s) => (s.category || "Other") === selectedCategory
        );

  for (const sticker of filtered) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "tray-sticker-btn";
    const category = sticker.category || "Other";
    const owner = sticker.owner_name ? ` (${sticker.owner_name})` : "";
    btn.title = `${category}: ${sticker.label || "Sticker"}${owner}`;

    const thumb = document.createElement("img");
    thumb.src = sticker.image;
    thumb.alt = sticker.label || category;
    btn.appendChild(thumb);

    btn.addEventListener("click", () => addOrSwapSticker(sticker));
    trayStickers.appendChild(btn);
  }
}

async function loadStickersByType() {
  if (!roomSelect) return;
  if (trayStickers) trayStickers.innerHTML = "<p>Loading stickers...</p>";

  const res = await fetch("/api/stickers");
  if (!res.ok) {
    if (trayStickers) trayStickers.innerHTML = "<p>Could not load stickers.</p>";
    return;
  }
  const data = await res.json();
  allTrayStickers = data.stickers || [];

  const categories = [
    ...new Set(allTrayStickers.map((s) => s.category || "Other")),
  ].sort((a, b) => a.localeCompare(b));

  roomSelect.innerHTML = "";
  const allOpt = document.createElement("option");
  allOpt.value = "ALL";
  allOpt.textContent = `All Object Types (${allTrayStickers.length})`;
  roomSelect.appendChild(allOpt);

  for (const cat of categories) {
    const count = allTrayStickers.filter(
      (s) => (s.category || "Other") === cat
    ).length;
    const opt = document.createElement("option");
    opt.value = cat;
    opt.textContent = `${cat} (${count})`;
    roomSelect.appendChild(opt);
  }

  renderTrayStickers("ALL");
}

canvas.addEventListener("pointerdown", (event) => {
  const pt = toPhoto(event);

  if (selected) {
    const handle = hitHandle(selected, pt);
    if (handle) {
      drag = {
        type: handle,
        startW: selected.w,
        startH: selected.h,
        startDist: Math.hypot(pt.x - selected.x, pt.y - selected.y) || 1,
      };
      canvas.setPointerCapture(event.pointerId);
      return;
    }
  }

  const hit = hitSticker(pt);
  selected = hit;
  if (hit) {
    placements = placements.filter((p) => p !== hit);
    placements.push(hit);
    drag = { type: "move", offsetX: pt.x - hit.x, offsetY: pt.y - hit.y };
    canvas.setPointerCapture(event.pointerId);
  } else {
    drag = null;
  }

  updateToolbar();
  draw();
});

canvas.addEventListener("pointermove", (event) => {
  if (!drag || !selected) return;
  const pt = toPhoto(event);

  if (drag.type === "move") {
    detachFromPhoto(selected);
    selected.x = pt.x - drag.offsetX;
    selected.y = pt.y - drag.offsetY;
  } else if (drag.type === "resize") {
    const dist = Math.hypot(pt.x - selected.x, pt.y - selected.y);
    const ratio = Math.max(0.15, dist / drag.startDist);
    selected.w = drag.startW * ratio;
    selected.h = drag.startH * ratio;
  } else if (drag.type === "rotate") {
    selected.rotation = Math.atan2(pt.y - selected.y, pt.x - selected.x) + Math.PI / 2;
  }

  draw();
});

canvas.addEventListener("pointerup", () => {
  drag = null;
});

if (addModeBtn) {
  addModeBtn.addEventListener("click", () => {
    swapMode = false;
    updateToolbar();
    draw();
  });
}

if (swapBtn) {
  swapBtn.addEventListener("click", () => {
    if (!selected) return;
    swapMode = true;
    updateToolbar();
    if (roomSelect && selected.category) {
      const hasCategory = [...roomSelect.options].some(
        (opt) => opt.value === selected.category
      );
      if (hasCategory) {
        roomSelect.value = selected.category;
        renderTrayStickers(selected.category);
      }
      roomSelect.focus();
    }
    draw();
  });
}

if (flipBtn) {
  flipBtn.addEventListener("click", () => {
    if (!selected) return;
    selected.flipped = !selected.flipped;
    draw();
  });
}

if (deleteBtn) {
  deleteBtn.addEventListener("click", () => {
    if (!selected) return;
    detachFromPhoto(selected);
    placements = placements.filter((p) => p !== selected);
    selected = null;
    swapMode = false;
    updateToolbar();
    draw();
  });
}

if (downloadBtn) {
  downloadBtn.addEventListener("click", () => {
    draw(false);
    const link = document.createElement("a");
    link.download = "decorated-room.png";
    link.href = canvas.toDataURL("image/png");
    link.click();
    draw(true);
  });
}

if (roomSelect) {
  roomSelect.addEventListener("change", () => {
    renderTrayStickers(roomSelect.value);
  });
}

async function init() {
  photo = await loadImage(root.dataset.photo);
  canvas.width = photo.naturalWidth;
  canvas.height = photo.naturalHeight;
  await preloadRoomItems(root.dataset.roomKey);
  updateToolbar();
  draw();
  await loadStickersByType();
}

init();