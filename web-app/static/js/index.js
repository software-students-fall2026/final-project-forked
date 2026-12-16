const form = document.getElementById("upload-form");
const imageFile = document.getElementById("image-file");
const canvas = document.getElementById("detection-canvas");
const ctx = canvas.getContext("2d");

const message = document.getElementById("message");
const detectionList = document.getElementById("detection-list");
const submitButton = document.getElementById("submit-button");

const editor = document.getElementById("editor");
const addButton = document.getElementById("add-button");
const deleteButton = document.getElementById("delete-button");
const saveButton = document.getElementById("save-button");
const selectionControls = document.getElementById("selection-controls");
const labelInput = document.getElementById("label-input");
const categorySelect = document.getElementById("category-select");

const COLORS = {
  unchanged: "#00ff66",
  changed: "#ffaa00",
  added: "#33aaff",
  selected: "#ff3366",
};

let photo = null;
let roomId = null; // the stored room photo these boxes belong to
let boxes = []; // {id, label, category, confidence, bbox, status}
let selected = -1; // index into boxes, -1 = nothing selected
let drag = null; // {mode: "move" | "resize", lastX, lastY}
let addMode = false;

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
    roomId = data.room_id || null;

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

    const confidence =
      detection.confidence == null
        ? "added by you"
        : `${(detection.confidence * 100).toFixed(1)}%`;

    item.textContent = `${detection.label} - ${detection.category} (${confidence})`;

    detectionList.appendChild(item);
  }
}

// ---- Box editor: select, move, resize, rename, add, delete, save ----

async function loadCategories() {
  if (categorySelect.options.length > 0) return;
  let names = ["other"];
  try {
    const response = await fetch("/api/categories");
    const data = await response.json();
    if (response.ok) names = data.categories;
  } catch (error) {
    console.error(error);
  }
  categorySelect.replaceChildren(
    ...names.map((name) => new Option(name, name)),
  );
  redraw();
}

function startEditor(image, detections) {
  photo = image;
  boxes = detections.map((d) => ({
    id: d.id,
    label: d.label,
    category: d.category,
    confidence: d.confidence,
    bbox: [...d.bbox],
    status: "unchanged",
  }));
  selected = -1;
  setAddMode(false);
  canvas.width = image.naturalWidth;
  canvas.height = image.naturalHeight;
  canvas.hidden = false;
  editor.hidden = false;
  addButton.disabled = !roomId;
  loadCategories();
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
    if (
      boxes[i].status !== "deleted" &&
      x >= x1 &&
      x <= x2 &&
      y >= y1 &&
      y <= y2
    ) {
      return i;
    }
  }
  return -1;
}

function markChanged(box) {
  if (box.status === "unchanged") box.status = "changed";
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

function setAddMode(on) {
  addMode = on;
  canvas.style.cursor = on ? "crosshair" : "";
  addButton.textContent = on ? "Drag on the photo..." : "Add object";
}

canvas.addEventListener("pointerdown", (event) => {
  const [x, y] = photoPoint(event);
  if (addMode) {
    boxes.push({
      id: null,
      label: "new item",
      category: "other",
      confidence: null,
      bbox: [x, y, x, y],
      status: "added",
    });
    selected = boxes.length - 1;
    drag = { mode: "resize" };
  } else if (selected >= 0 && onCorner(boxes[selected], x, y)) {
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
    box.bbox[2] = Math.max(box.bbox[0] + 1, x);
    box.bbox[3] = Math.max(box.bbox[1] + 1, y);
  }
  markChanged(box);
  redraw();
});

canvas.addEventListener("pointerup", () => {
  if (drag && selected >= 0) {
    const box = boxes[selected];
    clampBox(box);
    const [x1, y1, x2, y2] = box.bbox;
    if (box.status === "added" && (x2 - x1 < 10 || y2 - y1 < 10)) {
      boxes.splice(selected, 1); // a click, not a drag: drop the empty box
      selected = -1;
    }
  }
  drag = null;
  setAddMode(false);
  redraw();
});

addButton.addEventListener("click", () => {
  selected = -1;
  setAddMode(!addMode);
  redraw();
});

deleteButton.addEventListener("click", () => {
  if (selected < 0) return;
  if (boxes[selected].status === "added") boxes.splice(selected, 1);
  else boxes[selected].status = "deleted";
  selected = -1;
  redraw();
});

labelInput.addEventListener("input", () => {
  if (selected < 0) return;
  boxes[selected].label = labelInput.value;
  markChanged(boxes[selected]);
  redraw();
});

categorySelect.addEventListener("change", () => {
  if (selected < 0) return;
  boxes[selected].category = categorySelect.value;
  markChanged(boxes[selected]);
  redraw();
});

saveButton.addEventListener("click", async () => {
  const pending = boxes.filter((b) => b.status !== "unchanged");
  const changes = pending.map((box) => {
    if (box.status === "deleted") return { action: "delete", id: box.id };
    const fields = { label: box.label, category: box.category, bbox: box.bbox };
    if (box.status === "added") {
      return { action: "add", room_id: roomId, ...fields };
    }
    return { action: "update", id: box.id, ...fields };
  });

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
    data.ids.forEach((id, i) => {
      pending[i].id = id;
    });
    boxes = boxes.filter((b) => b.status !== "deleted");
    boxes.forEach((b) => {
      b.status = "unchanged";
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
  if (!photo) return;
  ctx.drawImage(photo, 0, 0);
  const fontSize = Math.max(16, canvas.width / 60);
  ctx.font = `bold ${fontSize}px Arial`;
  ctx.textBaseline = "top";
  ctx.lineWidth = Math.max(3, canvas.width / 400);

  boxes.forEach((box, i) => {
    if (box.status === "deleted") return;
    const [x1, y1, x2, y2] = box.bbox;
    let color = COLORS[box.status];
    if (i === selected) color = COLORS.selected;

    ctx.strokeStyle = color;
    ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);

    const text = box.label || "(no label)";
    const width = ctx.measureText(text).width + 8;
    const labelY = Math.max(0, y1 - fontSize - 8);
    ctx.fillStyle = color;
    ctx.fillRect(x1, labelY, width, fontSize + 8);
    ctx.fillStyle = "#000000";
    ctx.fillText(text, x1 + 4, labelY + 4);

    if (i === selected) {
      ctx.fillStyle = color;
      ctx.fillRect(x2 - handle() / 2, y2 - handle() / 2, handle(), handle());
    }
  });

  selectionControls.hidden = selected < 0;
  if (selected >= 0) {
    if (document.activeElement !== labelInput) {
      labelInput.value = boxes[selected].label;
    }
    categorySelect.value = boxes[selected].category;
  }
  deleteButton.disabled = selected < 0;
  saveButton.disabled = !boxes.some((b) => b.status !== "unchanged");
}