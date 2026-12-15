const form = document.getElementById("upload-form");
const imageFile = document.getElementById("image-file");
const canvas = document.getElementById("detection-canvas");
const ctx = canvas.getContext("2d");

const message = document.getElementById("message");
const detectionList = document.getElementById("detection-list");
const submitButton = document.getElementById("submit-button");

const editor = document.getElementById("editor");
const deleteButton = document.getElementById("delete-button");
const saveButton = document.getElementById("save-button");

let photo = null;
let boxes = []; // {id, label, category, confidence, bbox, changed, deleted}
let selected = -1; // index into boxes, -1 = nothing selected
let drag = null; // {mode: "move" | "resize", lastX, lastY}

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  const file = imageFile.files[0];

  if (!file) {
    message.textContent = "Please select an image.";
    return;
  }

  const formData = new FormData(form);

  message.textContent = "Detecting objects...";
  submitButton.disabled = true;
  imageFile.disabled = true;
  detectionList.replaceChildren();
  canvas.hidden = true;
  editor.hidden = true;

  const imageURL = URL.createObjectURL(file);

  try {
    const image = new Image();
    image.src = imageURL;
    await image.decode();

    const response = await fetch(form.action, {
      method: "POST",
      body: formData,
    });

    const data = await response.json();

    if (!response.ok) {
      message.textContent = data.error || "Detection failed.";
      return;
    }

    const detections = data.results[0];

    startEditor(image, detections);
    displayDetections(detections);

    message.textContent = `Detected ${detections.length} objects.`;
  } catch (error) {
    console.error(error);
    message.textContent = "Unable to process image.";
  } finally {
    URL.revokeObjectURL(imageURL);
    submitButton.disabled = false;
    imageFile.disabled = false;
  }
});

function displayDetections(detections) {
  detectionList.replaceChildren();

  for (const detection of detections) {
    const item = document.createElement("li");

    const confidence = (detection.confidence * 100).toFixed(1);

    item.textContent = `${detection.label} - ${detection.category} (${confidence}%)`;

    detectionList.appendChild(item);
  }
}

// Box editor: select, move, resize (bottom-right corner), delete, save

function startEditor(image, detections) {
  photo = image;
  boxes = detections.map((d) => ({
    id: d.id,
    label: d.label,
    category: d.category,
    confidence: d.confidence,
    bbox: [...d.bbox],
    changed: false,
    deleted: false,
  }));
  selected = -1;
  canvas.width = image.naturalWidth;
  canvas.height = image.naturalHeight;
  canvas.hidden = false;
  editor.hidden = false;
  redraw();
}

// Mouse position in photo pixels (the canvas is shown smaller than the photo).
function photoPoint(event) {
  const rect = canvas.getBoundingClientRect();
  return [
    ((event.clientX - rect.left) * canvas.width) / rect.width,
    ((event.clientY - rect.top) * canvas.height) / rect.height,
  ];
}

const handle = () => Math.max(12, canvas.width / 60);

function onCorner(box, x, y) {
  const [, , x2, y2] = box.bbox;
  return Math.abs(x - x2) <= handle() && Math.abs(y - y2) <= handle();
}

function boxAt(x, y) {
  for (let i = boxes.length - 1; i >= 0; i--) {
    const [x1, y1, x2, y2] = boxes[i].bbox;
    if (!boxes[i].deleted && x >= x1 && x <= x2 && y >= y1 && y <= y2) {
      return i;
    }
  }
  return -1;
}

// Round a box and keep it inside the photo.
function clampBox(box) {
  let [x1, y1, x2, y2] = box.bbox.map(Math.round);
  const width = x2 - x1;
  const height = y2 - y1;
  x1 = Math.max(0, Math.min(x1, canvas.width - width));
  y1 = Math.max(0, Math.min(y1, canvas.height - height));
  box.bbox = [
    x1,
    y1,
    Math.min(x1 + width, canvas.width),
    Math.min(y1 + height, canvas.height),
  ];
}

canvas.addEventListener("pointerdown", (event) => {
  const [x, y] = photoPoint(event);
  if (selected >= 0 && onCorner(boxes[selected], x, y)) {
    drag = { mode: "resize" };
  } else {
    selected = boxAt(x, y);
    drag = selected >= 0 ? { mode: "move", lastX: x, lastY: y } : null;
  }
  if (drag) canvas.setPointerCapture(event.pointerId);
  redraw();
});

canvas.addEventListener("pointermove", (event) => {
  if (!drag) return;
  const [x, y] = photoPoint(event);
  const box = boxes[selected];
  if (drag.mode === "move") {
    const dx = x - drag.lastX;
    const dy = y - drag.lastY;
    box.bbox = [
      box.bbox[0] + dx,
      box.bbox[1] + dy,
      box.bbox[2] + dx,
      box.bbox[3] + dy,
    ];
    drag.lastX = x;
    drag.lastY = y;
  } else {
    box.bbox[2] = Math.max(box.bbox[0] + 10, x);
    box.bbox[3] = Math.max(box.bbox[1] + 10, y);
  }
  box.changed = true;
  redraw();
});

canvas.addEventListener("pointerup", () => {
  if (drag) clampBox(boxes[selected]);
  drag = null;
  redraw();
});

deleteButton.addEventListener("click", () => {
  if (selected < 0) return;
  boxes[selected].deleted = true;
  selected = -1;
  redraw();
});

saveButton.addEventListener("click", async () => {
  const changes = [];
  for (const box of boxes) {
    if (box.deleted) {
      changes.push({ action: "delete", id: box.id });
    } else if (box.changed) {
      changes.push({ action: "update", id: box.id, bbox: box.bbox });
    }
  }
  saveButton.disabled = true;
  message.textContent = "Saving...";
  try {
    const response = await fetch("/api/corrections", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ changes }),
    });
    const data = await response.json();
    if (!response.ok) {
      message.textContent = data.error || "Could not save changes.";
      return;
    }
    boxes = boxes.filter((b) => !b.deleted);
    boxes.forEach((b) => {
      b.changed = false;
    });
    selected = -1;
    displayDetections(boxes);
    message.textContent = `Saved ${data.saved} change(s).`;
  } catch (error) {
    console.error(error);
    message.textContent = "Could not save changes.";
  } finally {
    redraw();
  }
});

function redraw() {
  ctx.drawImage(photo, 0, 0);
  const fontSize = Math.max(16, canvas.width / 60);
  ctx.font = `bold ${fontSize}px Arial`;
  ctx.textBaseline = "top";
  ctx.lineWidth = Math.max(3, canvas.width / 400);

  boxes.forEach((box, i) => {
    if (box.deleted) return;
    const [x1, y1, x2, y2] = box.bbox;
    let color = "#00ff66";
    if (i === selected) color = "#ff3366";
    else if (box.changed) color = "#ffaa00";

    ctx.strokeStyle = color;
    ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);

    const width = ctx.measureText(box.label).width + 8;
    const labelY = Math.max(0, y1 - fontSize - 8);
    ctx.fillStyle = color;
    ctx.fillRect(x1, labelY, width, fontSize + 8);
    ctx.fillStyle = "#000000";
    ctx.fillText(box.label, x1 + 4, labelY + 4);

    if (i === selected) {
      ctx.fillStyle = color;
      ctx.fillRect(x2 - handle() / 2, y2 - handle() / 2, handle(), handle());
    }
  });

  deleteButton.disabled = selected < 0;
  saveButton.disabled = !boxes.some((b) => b.changed || b.deleted);
}