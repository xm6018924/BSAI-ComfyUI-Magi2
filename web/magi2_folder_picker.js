import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

// BSAI Magi2 BatchFolder：把 folder 从"手填长路径"变成"点按钮选目录"
//   · 节点底部多一个「📁 选择文件夹」按钮
//   · 点开是资源管理器式目录浏览（盘符 / 面包屑 / 上一级 / 直接输路径）
//   · 每个目录右侧标出里面有几个分镜 JSON，一眼看出该选哪个
//   · 选定后写回 folder 控件；也能一键在资源管理器里打开

const API_LIST = "/bsai_magi2/fs/list";
const API_DRIVES = "/bsai_magi2/fs/drives";
const API_OPEN = "/bsai_magi2/fs/open";
const API_PICK = "/bsai_magi2/fs/pick";
const LAST_KEY = "bsai_magi2_last_dir";

let styled = false;

function injectStyle() {
  if (styled) return;
  styled = true;
  const css = [
    ".bsai-fp-mask{position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:99999;display:flex;align-items:center;justify-content:center;font:13px/1.5 system-ui,'Microsoft YaHei',sans-serif;}",
    ".bsai-fp-box{width:780px;max-width:92vw;height:600px;max-height:88vh;background:#1b1c20;color:#e6e6e6;border:1px solid #3a3c44;border-radius:10px;box-shadow:0 18px 60px rgba(0,0,0,.6);display:flex;flex-direction:column;overflow:hidden;}",
    ".bsai-fp-hd{padding:12px 14px 9px;border-bottom:1px solid #2c2e35;}",
    ".bsai-fp-title{font-size:15px;font-weight:600;margin-bottom:9px;color:#fff;}",
    ".bsai-fp-drives{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px;}",
    ".bsai-fp-drive{padding:3px 10px;border:1px solid #3d4757;border-radius:5px;background:#242833;cursor:pointer;color:#cfe3ff;}",
    ".bsai-fp-drive:hover{background:#2d3746;}",
    ".bsai-fp-nav{display:flex;gap:8px;align-items:center;}",
    ".bsai-fp-up{padding:4px 9px;border:1px solid #3d4757;border-radius:5px;background:#242833;cursor:pointer;color:#cfe3ff;white-space:nowrap;}",
    ".bsai-fp-up:hover{background:#2d3746;}",
    ".bsai-fp-path{flex:1;background:#111318;border:1px solid #3a3c44;border-radius:5px;color:#e6e6e6;padding:5px 8px;font:12px/1.4 Consolas,monospace;min-width:0;}",
    ".bsai-fp-go{padding:4px 10px;border:1px solid #3d4757;border-radius:5px;background:#242833;cursor:pointer;color:#dfe6f2;}",
    ".bsai-fp-crumb{display:flex;gap:2px;flex-wrap:wrap;margin-top:8px;font-size:12px;color:#8d939f;}",
    ".bsai-fp-crumb span{cursor:pointer;padding:1px 4px;border-radius:3px;}",
    ".bsai-fp-crumb span:hover{background:#2a3040;color:#fff;}",
    ".bsai-fp-body{flex:1;overflow:auto;padding:6px 0;background:#16171b;}",
    ".bsai-fp-row{display:flex;align-items:center;gap:9px;padding:7px 16px;cursor:pointer;border-left:3px solid transparent;}",
    ".bsai-fp-row:hover{background:#22252d;border-left-color:#4a6ea8;}",
    ".bsai-fp-ico{width:16px;text-align:center;opacity:.9;}",
    ".bsai-fp-name{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}",
    ".bsai-fp-badge{font-size:11px;padding:1px 7px;border-radius:9px;background:#233a2b;color:#7fe0a3;white-space:nowrap;}",
    ".bsai-fp-badge.zero{background:#2a2c33;color:#7b808b;}",
    ".bsai-fp-ft{padding:10px 14px;border-top:1px solid #2c2e35;display:flex;align-items:center;gap:10px;background:#1b1c20;}",
    ".bsai-fp-info{flex:1;font-size:12px;color:#9aa1ad;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}",
    ".bsai-fp-info b{color:#7fe0a3;}",
    ".bsai-fp-btn{padding:5px 13px;border-radius:5px;border:1px solid #3d4757;background:#242833;color:#dfe6f2;cursor:pointer;}",
    ".bsai-fp-btn:hover{background:#2d3746;}",
    ".bsai-fp-btn.primary{background:#2f6fd0;border-color:#3b7de0;color:#fff;font-weight:600;}",
    ".bsai-fp-btn.primary:hover{background:#3a7de0;}",
    ".bsai-fp-err{padding:12px 16px;color:#ff8f8f;font-size:12px;}",
  ].join("\n");
  const style = document.createElement("style");
  style.textContent = css;
  document.head.appendChild(style);
}

async function fetchJson(url) {
  const r = await api.fetchApi(url, { cache: "no-store" });
  const txt = await r.text();
  if (!r.ok) {
    let msg = txt.slice(0, 300);
    try {
      msg = JSON.parse(txt).error || msg;
    } catch (e) {}
    throw new Error(msg);
  }
  return JSON.parse(txt);
}

function setFolder(node, path) {
  const w = node.widgets?.find((x) => x.name === "folder");
  if (!w) {
    alert("[Magi2] 这个节点上没有 folder 控件");
    return false;
  }
  w.value = path;
  try {
    w.callback?.(path, app.canvas, node);
  } catch (e) {}
  app.graph.setDirtyCanvas(true, true);
  return true;
}

// ---- 轻提示（原生选择框弹出期间用） ----
let toastEl = null;
let toastTimer = null;
function toast(msg, onClick) {
  if (!toastEl) {
    toastEl = document.createElement("div");
    toastEl.style.cssText =
      "position:fixed;left:50%;transform:translateX(-50%);bottom:42px;z-index:100000;" +
      "background:#242833;color:#e6e6e6;border:1px solid #3d4757;border-radius:8px;" +
      "padding:10px 16px;font:13px/1.5 system-ui,'Microsoft YaHei',sans-serif;" +
      "box-shadow:0 8px 28px rgba(0,0,0,.5);max-width:70vw;cursor:default;";
    document.body.appendChild(toastEl);
  }
  toastEl.textContent = msg;
  toastEl.style.cursor = onClick ? "pointer" : "default";
  toastEl.onclick = onClick || null;
  toastEl.style.display = "block";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    if (toastEl) toastEl.style.display = "none";
  }, onClick ? 9000 : 4000);
}

// 主路径：让本机桌面弹 Windows 原生「选择文件夹」窗口（资源管理器那种）
async function pickNative(node, onFallback) {
  const cur = String(node.widgets?.find((x) => x.name === "folder")?.value || "").trim();
  toast("已在本机弹出「选择文件夹」窗口，请在桌面窗口中选中后回到这里", () =>
    onFallback(node, cur)
  );
  try {
    const url = API_PICK + (cur ? "?initial=" + encodeURIComponent(cur) : "");
    const r = await fetchJson(url);
    if (r && r.path) {
      setFolder(node, r.path);
      localStorage.setItem(LAST_KEY, r.path);
      toast("已选定：" + r.path);
    } else if (r && r.error) {
      if (/已经有一个/.test(r.error)) {
        toast(r.error);
        return;
      }
      toast("原生窗口不可用（" + r.error + "），改用页面内浏览");
      onFallback(node, cur);
    } else {
      toast("已取消");
    }
  } catch (e) {
    toast("原生窗口调用失败，改用页面内浏览");
    onFallback(node, cur);
  }
}

function openPicker(node, startPath) {
  injectStyle();
  const cur = String(node.widgets?.find((x) => x.name === "folder")?.value || "").trim();
  let here = (startPath || cur || localStorage.getItem(LAST_KEY) || "").trim();

  const mask = document.createElement("div");
  mask.className = "bsai-fp-mask";
  const box = document.createElement("div");
  box.className = "bsai-fp-box";
  box.innerHTML =
    '<div class="bsai-fp-hd">' +
    '  <div class="bsai-fp-title">选择分镜 JSON 所在文件夹</div>' +
    '  <div class="bsai-fp-drives"></div>' +
    '  <div class="bsai-fp-nav">' +
    '    <button class="bsai-fp-up" title="上一级">↑ 上一级</button>' +
    '    <input class="bsai-fp-path" spellcheck="false" placeholder="直接输入或粘贴绝对路径，回车跳转" />' +
    '    <button class="bsai-fp-go">转到</button>' +
    "  </div>" +
    '  <div class="bsai-fp-crumb"></div>' +
    "</div>" +
    '<div class="bsai-fp-body"></div>' +
    '<div class="bsai-fp-ft">' +
    '  <div class="bsai-fp-info"></div>' +
    '  <button class="bsai-fp-btn open">在资源管理器打开</button>' +
    '  <button class="bsai-fp-btn cancel">取消</button>' +
    '  <button class="bsai-fp-btn primary ok">选定此文件夹</button>' +
    "</div>";
  mask.appendChild(box);
  document.body.appendChild(mask);

  const drivesEl = box.querySelector(".bsai-fp-drives");
  const pathEl = box.querySelector(".bsai-fp-path");
  const crumbEl = box.querySelector(".bsai-fp-crumb");
  const bodyEl = box.querySelector(".bsai-fp-body");
  const infoEl = box.querySelector(".bsai-fp-info");
  const upBtn = box.querySelector(".bsai-fp-up");

  let state = { path: "", parent: null, dirs: [], json_count: 0, sep: "\\" };

  const close = () => {
    document.removeEventListener("keydown", onKey, true);
    mask.remove();
  };
  const onKey = (e) => {
    if (e.key === "Escape") {
      e.stopPropagation();
      close();
    }
  };
  document.addEventListener("keydown", onKey, true);

  mask.addEventListener("mousedown", (e) => {
    if (e.target === mask) close();
  });
  // 别让滚轮/点击穿透到画布
  mask.addEventListener("wheel", (e) => e.stopPropagation(), { passive: false });
  mask.addEventListener("pointerdown", (e) => e.stopPropagation());

  async function navigate(p) {
    bodyEl.innerHTML = '<div class="bsai-fp-err">正在读取目录…</div>';
    try {
      const url = p ? API_LIST + "?path=" + encodeURIComponent(p) : API_LIST;
      const data = await fetchJson(url);
      state = {
        path: data.path || "",
        parent: data.parent || null,
        dirs: data.dirs || [],
        json_count: data.json_count || 0,
        sep: data.sep || "\\",
      };
      pathEl.value = state.path;
      renderCrumb();
      renderRows();
      renderInfo();
      upBtn.disabled = !state.parent;
      localStorage.setItem(LAST_KEY, state.path);
    } catch (e) {
      bodyEl.innerHTML =
        '<div class="bsai-fp-err">读不到这个目录：' +
        String(e && e.message ? e.message : e).replace(/</g, "&lt;") +
        "</div>";
    }
  }

  function renderCrumb() {
    crumbEl.innerHTML = "";
    const parts = state.path.split(/[\\/]+/).filter((x) => x !== "");
    let acc = "";
    const jump = (p) => {
      if (p) navigate(p);
    };
    // 盘符或根
    if (state.sep === "\\") {
      const root = document.createElement("span");
      root.textContent = state.path.slice(0, 2) || "此电脑";
      root.onclick = () => jump(state.path.slice(0, 2));
      crumbEl.appendChild(root);
      acc = state.path.slice(0, 2);
      parts.slice(1).forEach((part) => {
        acc = acc + "\\" + part;
        const sepEl = document.createElement("span");
        sepEl.textContent = "›";
        sepEl.style.cursor = "default";
        crumbEl.appendChild(sepEl);
        const s = document.createElement("span");
        s.textContent = part;
        const target = acc;
        s.onclick = () => jump(target + "\\");
        crumbEl.appendChild(s);
      });
    } else {
      jump("/");
    }
  }

  function renderRows() {
    bodyEl.innerHTML = "";
    if (state.parent) {
      const row = document.createElement("div");
      row.className = "bsai-fp-row";
      row.innerHTML = '<span class="bsai-fp-ico">↩</span><span class="bsai-fp-name">.. 上一级</span>';
      row.onclick = () => navigate(state.parent);
      bodyEl.appendChild(row);
    }
    if (!state.dirs.length) {
      const empty = document.createElement("div");
      empty.style.cssText = "padding:14px 16px;color:#7b808b;font-size:12px;";
      empty.textContent = "这个目录下没有子文件夹（当前目录里若已有 JSON，可直接点右下角选定）";
      bodyEl.appendChild(empty);
    }
    state.dirs.forEach((d) => {
      const row = document.createElement("div");
      row.className = "bsai-fp-row";
      const badge =
        d.json_count > 0
          ? '<span class="bsai-fp-badge">' + d.json_count + " 个 JSON</span>"
          : '<span class="bsai-fp-badge zero">空</span>';
      row.innerHTML =
        '<span class="bsai-fp-ico">📁</span><span class="bsai-fp-name"></span>' + badge;
      row.querySelector(".bsai-fp-name").textContent = d.name;
      row.onclick = () => navigate(d.path);
      bodyEl.appendChild(row);
    });
    bodyEl.scrollTop = 0;
  }

  function renderInfo() {
    const n = state.json_count;
    infoEl.innerHTML = n
      ? "当前：<b>" + n + " 个分镜 JSON</b> · " + escapeHtml(state.path)
      : "当前：<b>0 个分镜 JSON</b>（这个目录里没有可跑的稿）· " + escapeHtml(state.path);
  }

  function escapeHtml(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  // 盘符
  fetchJson(API_DRIVES)
    .then((d) => {
      drivesEl.innerHTML = "";
      (d.drives || []).forEach((dr) => {
        const b = document.createElement("div");
        b.className = "bsai-fp-drive";
        b.textContent = dr;
        b.onclick = () => navigate(dr);
        drivesEl.appendChild(b);
      });
    })
    .catch(() => {});

  upBtn.onclick = () => state.parent && navigate(state.parent);
  pathEl.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.stopPropagation();
      navigate(pathEl.value.trim());
    }
  });
  box.querySelector(".bsai-fp-go").onclick = () => navigate(pathEl.value.trim());
  box.querySelector(".bsai-fp-btn.cancel").onclick = close;
  box.querySelector(".bsai-fp-btn.open").onclick = () => {
    if (!state.path) return;
    fetchJson(API_OPEN + "?path=" + encodeURIComponent(state.path)).catch((e) =>
      alert("[Magi2] 打不开：" + String(e && e.message ? e.message : e))
    );
  };
  box.querySelector(".bsai-fp-btn.ok").onclick = () => {
    if (!state.path) return;
    setFolder(node, state.path);
    localStorage.setItem(LAST_KEY, state.path);
    close();
  };

  navigate(here);
}

app.registerExtension({
  name: "BSAI.Magi2.FolderPicker",
  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== "BSAI_Magi2_BatchFolder") return;

    const origCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const out = origCreated ? origCreated.apply(this, arguments) : undefined;
      const node = this;
      if (!node.__bsaiFolderBtn) {
        node.__bsaiFolderBtn = node.addWidget(
          "button",
          "📁 选择文件夹（系统窗口）",
          null,
          () => pickNative(node, openPicker)
        );
      }
      return out;
    };
  },
  nodeCreated(node) {
    if (node.type !== "BSAI_Magi2_BatchFolder") return;
    if (!node.__bsaiFolderBtn) {
      node.__bsaiFolderBtn = node.addWidget(
        "button",
        "📁 选择文件夹（系统窗口）",
        null,
        () => pickNative(node, openPicker)
      );
      app.graph.setDirtyCanvas(true, true);
    }
  },
});
