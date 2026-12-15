// ---- editor state ----
const root = document.getElementById("decorator");
const canvas = document.getElementById("decorate-canvas");
const ctx = canvas.getContext("2d");

let photo = null;      // the room photo's Image; its size becomes canvas.width/height
let placements = [];   // every sticker on the canvas, in drawing order (last = on top)
let selected = null;   // the placement currently selected, or null
let drag = null;       // what the current drag is doing: move / resize / rotate

function drawSelection(p) {
    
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
    await img.decode()
    return img;
}

async function init() {
    photo = await loadImage(root.dataset.photo);
    canvas.width = photo.naturalWidth;
    canvas.height = photo.naturalHeight;
    draw();
}

init()