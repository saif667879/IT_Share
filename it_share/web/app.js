(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);

  // DOM elements
  const pinOverlay = $("pinOverlay");
  const pinForm = $("pinForm");
  const pinInput = $("pinInput");
  const pinError = $("pinError");

  const connBadge = $("connBadge");
  const connLabel = $("connLabel");
  const themeToggle = $("themeToggle");
  const themeIconSun = $("themeIconSun");
  const themeIconMoon = $("themeIconMoon");

  const fileInput = $("fileInput");
  const pickFilesBtn = $("pickFilesBtn");
  const overallProgressBox = $("overallProgressBox");
  const overallStatusText = $("overallStatusText");
  const overallSpeedText = $("overallSpeedText");
  const overallProgressBar = $("overallProgressBar");
  const overallCountText = $("overallCountText");
  const cancelUploadBtn = $("cancelUploadBtn");
  const uploadList = $("uploadList");

  const sharedCountBadge = $("sharedCountBadge");
  const downloadAllZipBtn = $("downloadAllZipBtn");
  const sharedEmptyState = $("sharedEmptyState");
  const sharedList = $("sharedList");

  const clipboardInput = $("clipboardInput");
  const sendClipboardBtn = $("sendClipboardBtn");
  const copyClipboardBtn = $("copyClipboardBtn");
  const toastEl = $("toast");

  let ws = null;
  let reconnectTimer = null;
  let toastTimer = null;
  let activeXhr = null;
  let uploadCancelled = false;
  let isUploading = false;

  // ── Theme handling (auto prefers-color-scheme + manual toggle) ───────
  function getEffectiveTheme() {
    const saved = localStorage.getItem("it_share_theme");
    if (saved === "dark" || saved === "light") return saved;
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function applyTheme(mode) {
    if (mode === "dark" || mode === "light") {
      document.documentElement.setAttribute("data-theme", mode);
    } else {
      document.documentElement.removeAttribute("data-theme");
    }
    const effective = getEffectiveTheme();
    themeIconSun.classList.toggle("hidden", effective !== "dark");
    themeIconMoon.classList.toggle("hidden", effective === "dark");
  }

  applyTheme(localStorage.getItem("it_share_theme"));
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
    if (!localStorage.getItem("it_share_theme")) applyTheme(null);
  });

  themeToggle.addEventListener("click", () => {
    const next = getEffectiveTheme() === "dark" ? "light" : "dark";
    localStorage.setItem("it_share_theme", next);
    applyTheme(next);
  });

  // ── Helpers ──────────────────────────────────────────────────────────
  function showToast(msg) {
    toastEl.textContent = msg;
    toastEl.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.add("hidden"), 2600);
  }

  function formatBytes(bytes) {
    if (!bytes || bytes <= 0) return "0 B";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let idx = 0;
    let val = bytes;
    while (val >= 1024 && idx < units.length - 1) {
      val /= 1024;
      idx++;
    }
    return idx === 0 ? `${Math.round(val)} B` : `${val.toFixed(1)} ${units[idx]}`;
  }

  function kindBadgeLabel(kind) {
    const map = {
      image: "IMG",
      video: "VID",
      audio: "AUD",
      pdf: "PDF",
      archive: "ZIP",
      document: "DOC",
      other: "FILE",
    };
    return map[kind] || "FILE";
  }

  function setConnState(state, text) {
    connBadge.classList.remove("connected", "disconnected");
    if (state) connBadge.classList.add(state);
    connLabel.textContent = text;
  }

  // ── PIN Authentication ───────────────────────────────────────────────
  function showPinModal() {
    pinOverlay.classList.remove("hidden");
    pinError.classList.add("hidden");
    pinInput.value = "";
    setTimeout(() => pinInput.focus(), 60);
  }

  function hidePinModal() {
    pinOverlay.classList.add("hidden");
  }

  pinForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const pin = pinInput.value.trim();
    if (!pin) return;
    try {
      const resp = await fetch("/api/auth/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pin }),
      });
      if (!resp.ok) {
        pinError.classList.remove("hidden");
        pinInput.select();
        return;
      }
      hidePinModal();
      showToast("تم فتح الاتصال بنجاح");
      await loadInitialData();
      connectWebSocket();
    } catch {
      pinError.classList.remove("hidden");
    }
  });

  // ── Shared Files (PC -> Phone) ───────────────────────────────────────
  function renderSharedFiles(files) {
    const list = Array.isArray(files) ? files : [];
    sharedCountBadge.textContent = String(list.length);
    downloadAllZipBtn.classList.toggle("hidden", list.length === 0);
    sharedEmptyState.classList.toggle("hidden", list.length > 0);
    sharedList.classList.toggle("hidden", list.length === 0);

    sharedList.innerHTML = "";
    for (const f of list) {
      const li = document.createElement("li");
      li.className = "file-item";

      let iconEl;
      if (f.has_thumb) {
        iconEl = document.createElement("img");
        iconEl.className = "file-thumb";
        iconEl.src = `/api/shared/${encodeURIComponent(f.id)}/thumb`;
        iconEl.alt = "";
        iconEl.loading = "lazy";
        iconEl.onerror = () => {
          const fallback = document.createElement("div");
          fallback.className = "file-icon-box";
          fallback.textContent = kindBadgeLabel(f.kind);
          iconEl.replaceWith(fallback);
        };
      } else {
        iconEl = document.createElement("div");
        iconEl.className = "file-icon-box";
        iconEl.textContent = kindBadgeLabel(f.kind);
      }

      const meta = document.createElement("div");
      meta.className = "file-meta";

      const nameEl = document.createElement("div");
      nameEl.className = "file-name";
      nameEl.dir = "auto";
      nameEl.textContent = f.name;

      const subEl = document.createElement("div");
      subEl.className = "file-sub";
      subEl.textContent = f.size_label || formatBytes(f.size);

      meta.appendChild(nameEl);
      meta.appendChild(subEl);

      const dlBtn = document.createElement("a");
      dlBtn.className = "btn btn-primary btn-sm";
      dlBtn.href = `/api/shared/${encodeURIComponent(f.id)}/download`;
      dlBtn.setAttribute("download", f.name);
      dlBtn.textContent = "تحميل";

      li.appendChild(iconEl);
      li.appendChild(meta);
      li.appendChild(dlBtn);
      sharedList.appendChild(li);
    }
  }

  // ── Streaming Upload (Phone -> PC) ───────────────────────────────────
  pickFilesBtn.addEventListener("click", () => {
    if (isUploading) {
      showToast("انتظر اكتمال الرفع الحالي أو اضغط إلغاء");
      return;
    }
    fileInput.value = "";
    fileInput.click();
  });

  fileInput.addEventListener("change", () => {
    const selected = Array.from(fileInput.files || []);
    if (selected.length > 0) {
      startBatchUpload(selected);
    }
  });

  cancelUploadBtn.addEventListener("click", () => {
    uploadCancelled = true;
    if (activeXhr) {
      activeXhr.abort();
      activeXhr = null;
    }
  });

  function uploadSingleFileStream(file, onProgress) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      activeXhr = xhr;
      xhr.open("POST", "/api/upload/stream", true);
      xhr.setRequestHeader("X-File-Name", encodeURIComponent(file.name));
      xhr.setRequestHeader("Content-Type", "application/octet-stream");

      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable) {
          onProgress(ev.loaded, ev.total);
        }
      };

      xhr.onload = () => {
        activeXhr = null;
        if (xhr.status >= 200 && xhr.status < 300) {
          onProgress(file.size, file.size);
          resolve();
        } else if (xhr.status === 401) {
          showPinModal();
          reject(new Error("PIN_REQUIRED"));
        } else {
          reject(new Error(`HTTP ${xhr.status}`));
        }
      };

      xhr.onerror = () => {
        activeXhr = null;
        reject(new Error("NETWORK_ERROR"));
      };

      xhr.onabort = () => {
        activeXhr = null;
        reject(new Error("CANCELLED"));
      };

      xhr.send(file);
    });
  }

  async function startBatchUpload(files) {
    isUploading = true;
    uploadCancelled = false;

    const totalBytes = files.reduce((sum, f) => sum + (f.size || 0), 0);
    let completedBytes = 0;
    let completedCount = 0;
    const startTime = performance.now();

    overallProgressBox.classList.remove("hidden");
    uploadList.classList.remove("hidden");
    uploadList.innerHTML = "";
    overallStatusText.textContent = "جاري الإرسال إلى الكمبيوتر...";
    overallProgressBar.style.width = "0%";
    overallSpeedText.textContent = "0.0 MB/s";
    overallCountText.textContent = `0 / ${files.length}`;
    cancelUploadBtn.disabled = false;

    const rows = files.map((file) => {
      const li = document.createElement("li");
      li.className = "file-item";

      const badge = document.createElement("div");
      badge.className = "file-icon-box";
      badge.textContent = (file.name.split(".").pop() || "FILE").slice(0, 4).toUpperCase();

      const meta = document.createElement("div");
      meta.className = "file-meta";

      const nameEl = document.createElement("div");
      nameEl.className = "file-name";
      nameEl.dir = "auto";
      nameEl.textContent = file.name;

      const subEl = document.createElement("div");
      subEl.className = "file-sub";
      const sizeSpan = document.createElement("span");
      sizeSpan.textContent = formatBytes(file.size);
      const statusSpan = document.createElement("span");
      statusSpan.textContent = "بالانتظار";
      subEl.appendChild(sizeSpan);
      subEl.appendChild(statusSpan);

      const track = document.createElement("div");
      track.className = "file-progress-track";
      const bar = document.createElement("div");
      bar.className = "file-progress-fill";
      bar.style.width = "0%";
      track.appendChild(bar);

      meta.appendChild(nameEl);
      meta.appendChild(subEl);
      meta.appendChild(track);

      li.appendChild(badge);
      li.appendChild(meta);
      uploadList.appendChild(li);

      return { file, bar, statusSpan };
    });

    for (const row of rows) {
      if (uploadCancelled) {
        row.statusSpan.textContent = "ملغي";
        row.statusSpan.className = "status-error";
        continue;
      }

      row.statusSpan.textContent = "جاري الإرسال...";
      let currentFileLoaded = 0;

      try {
        await uploadSingleFileStream(row.file, (loaded, total) => {
          currentFileLoaded = loaded;
          const pct = total > 0 ? Math.min(100, Math.round((loaded / total) * 100)) : 100;
          row.bar.style.width = `${pct}%`;

          const aggLoaded = completedBytes + loaded;
          const overallPct = totalBytes > 0 ? Math.min(100, Math.round((aggLoaded / totalBytes) * 100)) : 100;
          overallProgressBar.style.width = `${overallPct}%`;

          const elapsedSec = Math.max(0.1, (performance.now() - startTime) / 1000);
          const mbps = aggLoaded / (1024 * 1024) / elapsedSec;
          overallSpeedText.textContent = `${mbps.toFixed(1)} MB/s`;
        });

        completedBytes += row.file.size;
        completedCount += 1;
        row.bar.style.width = "100%";
        row.statusSpan.textContent = "تم الإرسال ✓";
        row.statusSpan.className = "status-done";
        overallCountText.textContent = `${completedCount} / ${files.length}`;
      } catch (err) {
        if (err.message === "CANCELLED") {
          row.statusSpan.textContent = "ملغي";
          row.statusSpan.className = "status-error";
        } else {
          row.statusSpan.textContent = "فشل الإرسال";
          row.statusSpan.className = "status-error";
        }
        completedBytes += currentFileLoaded;
      }
    }

    isUploading = false;
    cancelUploadBtn.disabled = true;
    if (uploadCancelled) {
      overallStatusText.textContent = `تم إلغاء الإرسال (${completedCount} من ${files.length})`;
      showToast("تم إلغاء الإرسال");
    } else if (completedCount === files.length) {
      overallProgressBar.style.width = "100%";
      overallStatusText.textContent = `اكتمل إرسال ${completedCount} ملف بنجاح ✓`;
      showToast(`تم إرسال ${completedCount} ملف بجودة أصلية`);
    } else {
      overallStatusText.textContent = `تم إرسال ${completedCount} من ${files.length} ملف`;
    }
  }

  // ── Clipboard Sync ───────────────────────────────────────────────────
  sendClipboardBtn.addEventListener("click", async () => {
    const text = clipboardInput.value;
    try {
      const resp = await fetch("/api/clipboard", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, source: "phone" }),
      });
      if (resp.status === 401) {
        showPinModal();
        return;
      }
      if (resp.ok) {
        showToast("تم إرسال النص إلى الكمبيوتر");
      }
    } catch {
      showToast("تعذر إرسال النص");
    }
  });

  copyClipboardBtn.addEventListener("click", async () => {
    const text = clipboardInput.value;
    if (!text) {
      showToast("لا يوجد نص للنسخ");
      return;
    }
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
      } else {
        clipboardInput.select();
        document.execCommand("copy");
      }
      showToast("تم النسخ إلى الحافظة ✓");
    } catch {
      clipboardInput.select();
      document.execCommand("copy");
      showToast("تم النسخ إلى الحافظة ✓");
    }
  });

  // ── Initial Fetch & Live WebSocket ───────────────────────────────────
  async function loadInitialData() {
    const infoResp = await fetch("/api/info");
    const info = await infoResp.json();
    if (info.pin_required && !info.authenticated) {
      showPinModal();
      return false;
    }
    hidePinModal();

    const [sharedResp, clipResp] = await Promise.all([
      fetch("/api/shared"),
      fetch("/api/clipboard"),
    ]);
    if (sharedResp.status === 401 || clipResp.status === 401) {
      showPinModal();
      return false;
    }
    const sharedData = await sharedResp.json();
    const clipData = await clipResp.json();
    renderSharedFiles(sharedData.files || []);
    if (typeof clipData.text === "string") {
      clipboardInput.value = clipData.text;
    }
    return true;
  }

  function connectWebSocket() {
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
      return;
    }
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    ws = new WebSocket(`${proto}//${window.location.host}/ws`);

    ws.onopen = () => {
      setConnState("connected", "متصل بالكمبيوتر");
    };

    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.event === "init") {
          renderSharedFiles(msg.data.shared_files || []);
          if (msg.data.clipboard && typeof msg.data.clipboard.text === "string") {
            clipboardInput.value = msg.data.clipboard.text;
          }
        } else if (msg.event === "shared_updated") {
          renderSharedFiles(msg.data.files || []);
        } else if (msg.event === "clipboard_updated") {
          if (typeof msg.data.text === "string") {
            clipboardInput.value = msg.data.text;
            if (msg.data.source === "pc") {
              showToast("وصل نص جديد من الكمبيوتر");
            }
          }
        } else if (msg.event === "pin_changed") {
          if (msg.data.pin_required) {
            loadInitialData();
          }
        }
      } catch {
        // Ignore malformed messages
      }
    };

    ws.onclose = (ev) => {
      ws = null;
      if (ev.code === 4401) {
        setConnState("disconnected", "يتطلب رمز PIN");
        showPinModal();
        return;
      }
      setConnState("disconnected", "إعادة الاتصال...");
      clearTimeout(reconnectTimer);
      reconnectTimer = setTimeout(connectWebSocket, 2000);
    };

    ws.onerror = () => {
      setConnState("disconnected", "انقطع الاتصال");
    };
  }

  // Boot
  (async () => {
    try {
      const ok = await loadInitialData();
      if (ok) connectWebSocket();
    } catch {
      setConnState("disconnected", "تعذر الاتصال بالخادم");
    }
  })();
})();
