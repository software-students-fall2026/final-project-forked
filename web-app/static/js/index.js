const form = document.getElementById("upload-form");
const imageFile = document.getElementById("image-file");
const canvas = document.getElementById("detection-canvas");
const ctx = canvas.getContext("2d");

const message = document.getElementById("message");
const detectionList = document.getElementById("detection-list");
const submitButton = document.getElementById("submit-button");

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

        console.log(detections);

        drawDetections(image, detections);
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

function drawDetections(image, detections) {
    canvas.width = image.naturalWidth;
    canvas.height = image.naturalHeight;

    canvas.hidden = false;

    ctx.drawImage(image, 0, 0);

    const fontSize = Math.max(16, canvas.width / 60);

    ctx.font = `bold ${fontSize}px Arial`;
    ctx.lineWidth = Math.max(3, canvas.width / 400);
    ctx.textBaseline = "top";

    for (const detection of detections) {
        const [x1, y1, x2, y2] = detection.bbox;

        const width = x2 - x1;
        const height = y2 - y1;

        const confidence = (detection.confidence * 100).toFixed(1);
        const label = `${detection.label} ${confidence}%`;

        ctx.strokeStyle = "#00ff66";
        ctx.strokeRect(x1, y1, width, height);

        const textWidth = ctx.measureText(label).width;
        const labelHeight = fontSize + 8;
        const labelY = Math.max(0, y1 - labelHeight);
        const labelX = Math.max(
            0,
            Math.min(x1, canvas.width - textWidth - 8)
        );

        ctx.fillStyle = "#00ff66";

        ctx.fillRect(
            labelX,
            labelY,
            textWidth + 8,
            labelHeight
        );

        ctx.fillStyle = "#000000";
        ctx.fillText(label, labelX + 4, labelY + 4);
    }
}

function displayDetections(detections) {
    detectionList.replaceChildren();

    for (const detection of detections) {
        const item = document.createElement("li");

        const confidence = (detection.confidence * 100).toFixed(1);

        item.textContent = `${detection.label} - ${detection.category} (${confidence}%)`;

        detectionList.appendChild(item);
    }
}