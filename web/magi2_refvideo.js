import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

// BSAI Magi2 RefVideo 节点：
//   1. 「加载图片 / 加载视频」两个上传按钮
//   2. 节点底部固定的首帧预览区：上传后立刻本地出图（视频用 <video>+canvas 解首帧），
//      执行完再用后端抽出的那一帧覆盖，所见即所得
//   3. 预览区左下角标注来源文件名 / 取帧时间点，避免"不知道传的是什么"

const UPLOAD_API = "/upload/image";
const PREVIEW_H = 300;

function joined(data) {
  if (!data) return "";
  return data.subfolder ? `${data.subfolder}/${data.name}` : data.name;
}

function humanSize(n) {
  if (n > 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  if (n > 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${n} B`;
}

function viewUrl(info) {
  const q = [
    `filename=${encodeURIComponent(info.filename)}`,
    `subfolder=${encodeURIComponent(info.subfolder || "")}`,
    `type=${encodeURIComponent(info.type || "input")}`,
    `t=${Date.now()}`,
  ].join("&");
  return api.apiURL(`/view?${q}`);
}

// 在浏览器里从视频里解一帧出来（不上传、不排队，纯本地 DOM 操作）
function localVideoFrame(file, timeSec) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const v = document.createElement("video");
    v.preload = "auto";
    v.muted = true;
    v.playsInline = true;
    v.src = url;

    let done = false;
    const finish = (ok, val) => {
      if (done) return;
      done = true;
      URL.revokeObjectURL(url);
      try {
        v.pause();
        v.removeAttribute("src");
      } catch (e) {}
      ok ? resolve(val) : reject(val);
    };

    const grab = () => {
      try {
        const c = document.createElement("canvas");
        c.width = v.videoWidth || 640;
        c.height = v.videoHeight || 360;
        c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
        const img = new Image();
        img.onload = () => finish(true, img);
        img.onerror = (e) => finish(false, e);
        img.src = c.toDataURL("image/png");
      } catch (e) {
        finish(false, e);
      }
    };

    v.addEventListener("loadeddata", () => {
      const t = Math.min(Math.max(timeSec || 0, 0), Math.max((v.duration || 0) - 0.05, 0));
      if (t > 0.01) {
        v.addEventListener("seeked", grab, { once: true });
        try {
          v.currentTime = t;
        } catch (e) {
          grab();
        }
      } else {
        grab();
      }
    });
    v.addEventListener("error", () => finish(false, new Error("视频解码失败（浏览器可能不支持该编码）")));

    setTimeout(() => finish(false, new Error("读取超时")), 20000);
  });
}

app.registerExtension({
  name: "BSAI.Magi2.RefVideoUpload",
  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== "BSAI_Magi2_RefVideo") return;

    // ---- 固定预留预览区高度 ----
    const origComputeSize = nodeType.prototype.computeSize;
    nodeType.prototype.computeSize = function (out) {
      const s = origComputeSize ? origComputeSize.call(this, out) : [320, 200];
      return [Math.max(s[0], 360), s[1] + PREVIEW_H];
    };

    // ---- 把首帧画在节点底部 ----
    const origDrawBg = nodeType.prototype.onDrawBackground;
    nodeType.prototype.onDrawBackground = function (ctx) {
      if (origDrawBg) origDrawBg.apply(this, arguments);
      if (this.flags && this.flags.collapsed) return;

      const w = this.size[0];
      const h = this.size[1];
      const pad = 10;
      const boxW = w - pad * 2;
      const boxH = PREVIEW_H - pad * 2;
      const x = pad;
      const y = h - PREVIEW_H + pad;

      ctx.save();
      ctx.fillStyle = "#101010";
      ctx.strokeStyle = "#2b2b2b";
      ctx.lineWidth = 1;
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(x, y, boxW, boxH, 6);
      else ctx.rect(x, y, boxW, boxH);
      ctx.fill();
      ctx.stroke();

      const img = this.refImg;
      if (img && img.complete !== false && img.naturalWidth > 0) {
        const scale = Math.min(boxW / img.naturalWidth, boxH / img.naturalHeight);
        const dw = img.naturalWidth * scale;
        const dh = img.naturalHeight * scale;
        ctx.drawImage(img, x + (boxW - dw) / 2, y + (boxH - dh) / 2, dw, dh);
      } else {
        ctx.fillStyle = "#666";
        ctx.font = "13px sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(
          this.refLoading ? "正在读取首帧…" : "首帧预览（点上面按钮上传图片或视频）",
          x + boxW / 2,
          y + boxH / 2
        );
        ctx.textAlign = "left";
        ctx.textBaseline = "alphabetic";
      }

      // 左下角来源标签，直接看得出传的是什么
      const cap = this.refCaption;
      if (cap) {
        ctx.font = "12px sans-serif";
        const tw = ctx.measureText(cap).width;
        ctx.fillStyle = "rgba(0,0,0,0.72)";
        ctx.fillRect(x + 6, y + boxH - 22, Math.min(tw + 14, boxW - 12), 18);
        ctx.fillStyle = "#d8d8d8";
        ctx.fillText(cap.slice(0, 90), x + 13, y + boxH - 9);
      }
      ctx.restore();
    };

    // ---- 执行完收下后端抽出的帧 ----
    nodeType.prototype.onExecuted = function (message) {
      this.imgs = null;
      this.refLoading = false;

      const images = message && message.images;
      if (Array.isArray(images) && images.length > 0) {
        const info = images[0];
        const img = new Image();
        this.refLoading = true;
        img.onload = () => {
          this.refImg = img;
          this.imgs = [img];
          this.refLoading = false;
          app.graph.setDirtyCanvas(true, true);
        };
        img.onerror = () => {
          this.refLoading = false;
          app.graph.setDirtyCanvas(true, true);
        };
        img.src = viewUrl(info);
        this.imgs = [img];
      }
      app.graph.setDirtyCanvas(true, true);
    };

    const onNodeCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const res = onNodeCreated ? onNodeCreated.apply(this, arguments) : undefined;
      const node = this;

      const setWidget = (name, value) => {
        const w = node.widgets?.find((x) => x.name === name);
        if (!w) return;
        if (Array.isArray(w.options?.values) && value && !w.options.values.includes(value)) {
          w.options.values.push(value);
        }
        w.value = value;
        try {
          w.callback?.(value, app.canvas, node);
        } catch (e) {}
        app.graph.setDirtyCanvas(true, true);
      };

      const getWidget = (name) => node.widgets?.find((x) => x.name === name)?.value;

      const showImage = (img, caption) => {
        node.refImg = img;
        node.refCaption = caption;
        node.refLoading = false;
        app.graph.setDirtyCanvas(true, true);
      };

      const pick = (kind) => {
        const input = document.createElement("input");
        input.type = "file";
        input.accept = kind === "image" ? "image/*" : "video/*";
        input.style.display = "none";
        document.body.appendChild(input);

        input.addEventListener("change", async () => {
          const file = input.files && input.files[0];
          if (input.parentNode) input.parentNode.removeChild(input);
          if (!file) return;

          node.refLoading = true;
          node.refCaption = `${file.name}  (${humanSize(file.size)})`;
          app.graph.setDirtyCanvas(true, true);

          // 先本地出图，用户立刻知道传的是什么
          try {
            if (kind === "image") {
              const url = URL.createObjectURL(file);
              const img = new Image();
              img.onload = () => {
                showImage(img, `${file.name}  ${img.naturalWidth}x${img.naturalHeight}`);
                URL.revokeObjectURL(url);
              };
              img.onerror = () => URL.revokeObjectURL(url);
              img.src = url;
            } else {
              const t = Number(getWidget("time_sec") || 0);
              const img = await localVideoFrame(file, t);
              showImage(img, `${file.name}  @${t.toFixed(1)}s  ${img.naturalWidth}x${img.naturalHeight}`);
            }
          } catch (e) {
            node.refCaption = `${file.name}（本地预览失败：${String(e?.message || e).slice(0, 40)}）`;
            app.graph.setDirtyCanvas(true, true);
          }

          // 再上传到后端
          const fd = new FormData();
          fd.append("image", file);
          fd.append("type", "input");
          fd.append("subfolder", "magi2_ref_src");

          try {
            const resp = await api.fetchApi(UPLOAD_API, { method: "POST", body: fd });
            if (!resp.ok) {
              const txt = await resp.text().catch(() => "");
              throw new Error(`HTTP ${resp.status} ${txt.slice(0, 200)}`);
            }
            const data = await resp.json();
            const val = joined(data);
            setWidget(kind === "image" ? "ref_image" : "video", val);
            console.log(`[Magi2] 已上传 ${file.name} (${humanSize(file.size)}) -> ${val}`);
            node.refCaption = `${val}  (${humanSize(file.size)})`;
            app.graph.setDirtyCanvas(true, true);
          } catch (e) {
            const msg = String(e?.message || e);
            if (/Failed to fetch|NetworkError|Load failed/i.test(msg)) {
              alert(
                `[Magi2] 连不上 ComfyUI 后端。\n` +
                `文件: ${file.name} (${humanSize(file.size)})\n\n` +
                `确认 127.0.0.1:8181 还在运行、页面是硬刷新过的，然后重试。`
              );
            } else {
              alert(`[Magi2] 上传失败：${msg}`);
            }
            console.error("[Magi2] upload error", e);
          } finally {
            node.refLoading = false;
            app.graph.setDirtyCanvas(true, true);
          }
        });

        input.click();
      };

      const addBtn = (label, kind) => {
        const w = this.addWidget("button", label, null, () => pick(kind), { serialize: false });
        if (w) {
          w.serialize = false;
          w.options = { ...(w.options || {}), serialize: false };
        }
        return w;
      };

      addBtn("加载图片", "image");
      addBtn("加载视频", "video");

      // 打开已有工作流时，如果 ref_image 已经有值，直接把那张图显示出来，
      // 不用重新跑一遍才知道接的是哪张图
      const previewFromInput = (rel, caption) => {
        if (!rel) return;
        const parts = String(rel).replace(/\\/g, "/").split("/");
        const name = parts.pop();
        const sub = parts.join("/");
        const img = new Image();
        img.onload = () => showImage(img, caption || `${name}（已接入）`);
        img.src = api.apiURL(
          `/view?filename=${encodeURIComponent(name)}&subfolder=${encodeURIComponent(sub)}&type=input&t=${Date.now()}`
        );
      };

      setTimeout(() => {
        const ri = node.widgets?.find((x) => x.name === "ref_image")?.value;
        if (ri) previewFromInput(ri, `${String(ri).split("/").pop()}（已接入）`);
        else {
          const vv = node.widgets?.find((x) => x.name === "video")?.value;
          if (vv) node.refCaption = `视频: ${String(vv).split("/").pop()}  运行后显示首帧`;
        }
        app.graph.setDirtyCanvas(true, true);
      }, 60);

      requestAnimationFrame(() => {
        try {
          const s = node.computeSize();
          node.setSize([Math.max(node.size[0], s[0]), s[1]]);
        } catch (e) {}
      });

      return res;
    };
  },
});
