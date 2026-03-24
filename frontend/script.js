const backendCandidates = [
  "http://localhost:8000",
  "http://127.0.0.1:8000",
  "http://host.docker.internal:8000",
];
let backendUrl = backendCandidates[0];
let backendResolved = false;

async function resolveBackend() {
  if (backendResolved) return;

  for (const candidate of backendCandidates) {
    try {
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 3000);
      const res = await fetch(`${candidate}/health`, { signal: controller.signal });
      clearTimeout(timeoutId);
      if (res.ok) {
        backendUrl = candidate;
        backendResolved = true;
        return;
      }
    } catch {
      // Try next candidate
    }
  }

  throw new Error("Backend not reachable. Is Docker running?");
}

const uploadBtn = document.getElementById("uploadBtn");
const askBtn = document.getElementById("askBtn");
const uploadStatus = document.getElementById("uploadStatus");
const answerDiv = document.getElementById("answer");
const uploadProgress = document.getElementById("uploadProgress");

uploadBtn.addEventListener("click", async () => {
  const filesInput = document.getElementById("pdfFiles");
  const files = filesInput.files;

  if (!files || files.length === 0) {
    uploadStatus.textContent = "Please select at least one PDF.";
    return;
  }

  uploadBtn.disabled = true;
  uploadStatus.textContent = "Connecting to backend...";
  uploadProgress.value = 0;

  try {
    await resolveBackend();
    const formData = new FormData();
    for (const file of files) {
      formData.append("files", file);
    }

    const data = await new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${backendUrl}/upload`);

      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable) {
          const percent = Math.round((event.loaded / event.total) * 100);
          uploadProgress.value = percent;
          uploadStatus.textContent = `Uploading... ${percent}%`;
        }
      };

      xhr.onload = () => {
        try {
          const json = JSON.parse(xhr.responseText || "{}");
          if (xhr.status >= 200 && xhr.status < 300) {
            resolve(json);
          } else {
            reject(new Error(json.detail || "Upload failed"));
          }
        } catch (err) {
          reject(new Error("Upload failed"));
        }
      };

      xhr.onerror = () => reject(new Error("Network error during upload"));

      xhr.send(formData);
      uploadStatus.textContent = "Indexing...";
    });

    uploadStatus.textContent = `Uploaded: ${data.files.join(", ")}. Chunks added: ${data.chunks_added}.`;
  } catch (err) {
    uploadStatus.textContent = err.message;
  } finally {
    uploadBtn.disabled = false;
    uploadProgress.value = 100;
  }
});

askBtn.addEventListener("click", async () => {
  const question = document.getElementById("questionInput").value.trim();
  if (!question) {
    answerDiv.textContent = "Please type a question.";
    return;
  }

  askBtn.disabled = true;
  answerDiv.textContent = "Thinking...";

  try {
    await resolveBackend();
    const res = await fetch(`${backendUrl}/query`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });

    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Query failed");
    }

    answerDiv.textContent = data.answer;
  } catch (err) {
    answerDiv.textContent = err.message;
  } finally {
    askBtn.disabled = false;
  }
});
