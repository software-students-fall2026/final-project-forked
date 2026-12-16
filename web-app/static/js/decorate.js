// ---- editor state ----
const root = document.getElementById("decorator");
const canvas = document.getElementById("decorate-canvas");
const ctx = canvas.getContext("2d");

const flipBtn = document.getElementById("flip-btn");
const deleteBtn = document.getElementById("delete-btn");
const downloadBtn = document.getElementById("download-btn");

let photo = null;      // the room photo's Image; its size becomes canvas.width/height
let placements = [];   // every sticker on the canvas, in drawing order (last = on top)
let selected = null;   // the placement currently selected, or null
let drag = null;       // what the current drag is doing: move / resize / rotate

const HANDLE_R = 8;
const ROTATE_OFFSET = 28;

function updateToolbar() {
  const hasSelection = Boolean(selected);
  if (flipBtn) flipBtn.disabled = !hasSelection;
  if (deleteBtn) deleteBtn.disabled = !hasSelection;
}

function drawSelection(p) {
  const scale = canvas.width / (canvas.getBoundingClientRect().width || canvas.width);
  const r = HANDLE_R * scale;
  const rotDist = ROTATE_OFFSET * scale;

  ctx.save();
  ctx.translate(p.x, p.y);
  ctx.rotate(p.rotation);

  ctx.strokeStyle = "#00bcd4";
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

// and the reverse, for placing handles on screen
function toWorld(p, lx, ly) {
  const c = Math.cos(p.rotation), s = Math.sin(p.rotation);
  return { x: p.x + lx * c - ly * s, y: p.y + lx * s + ly * c };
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
  img.src = src;
  await img.decode();
  return img;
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
    placements = placements.filter((p) => p !== selected);
    selected = null;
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

async function init() {
  photo = await loadImage(root.dataset.photo);
  canvas.width = photo.naturalWidth;
  canvas.height = photo.naturalHeight;
  updateToolbar();
  draw();
}

init();