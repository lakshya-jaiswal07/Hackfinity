// Demo mode: a menu to play scripted scenarios and an overlay that narrates each
// step (pushed by the server as `demo.step` events), so an online audience can
// follow a message hop by hop.

import { demoAction, fetchDemoState } from "./api.js";
import { ICON, esc } from "./format.js";

const $ = (sel) => document.querySelector(sel);
let hideTimer = null;

let enabled = false;
let role = "viewer";

export async function initDemo({ toast, role: myRole }) {
  role = myRole;
  let st;
  try { st = await fetchDemoState(); } catch { return; }
  if (!st.enabled) return;
  enabled = true;
  applyDemoRole(role);
  const btn = $("#demo-btn"), menu = $("#demo-menu");
  btn.addEventListener("click", (e) => { e.stopPropagation(); menu.hidden = !menu.hidden; });
  document.addEventListener("click", () => { menu.hidden = true; });
  menu.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-demo]");
    if (!b) return;
    if (b.dataset.demo === "reset" && !confirm("Delete ALL SOS, ACKs and incidents?")) return;
    menu.hidden = true;
    try {
      await demoAction(b.dataset.demo);
      if (b.dataset.demo === "stop") hideOverlay();
    } catch (err) {
      toast("Demo action failed", err.message, "error");
    }
  });
  $("#demo-close").addEventListener("click", hideOverlay);
}

/** Viewers can't run scenarios; only admins see "Reset" (it deletes every report). */
export function applyDemoRole(next) {
  role = next;
  $("#demo-btn").hidden = !enabled || role === "viewer";
  const reset = $('#demo-menu [data-demo="reset"]');
  if (reset) reset.hidden = role !== "admin";
}

function hideOverlay() { $("#demo-overlay").hidden = true; }

/** Handle demo.step / demo.done events. */
export function onDemoEvent(ev) {
  const box = $("#demo-overlay");
  clearTimeout(hideTimer);
  if (ev.type === "demo.done") {
    if (ev.scenario === "flood") $("#demo-title").textContent = "Flood scenario finished";
    if (ev.stopped) hideOverlay();
    else hideTimer = setTimeout(hideOverlay, 30_000);
    return;
  }
  box.hidden = false;
  box.dataset.scenario = ev.scenario;
  $("#demo-progress").textContent = `${ev.scenario === "story" ? "Relay story" : "Flood"} · ${ev.step} of ${ev.total}`;
  $("#demo-bar").style.width = `${Math.round((ev.step / ev.total) * 100)}%`;
  $("#demo-title").textContent = ev.title;
  $("#demo-text").textContent = ev.text;
  $("#demo-chain").innerHTML = ev.chain ? chainHtml(ev.chain, ev.at, ev.direction) : "";
  const phone = $("#demo-phone");
  if (ev.phone) {
    phone.hidden = false;
    phone.innerHTML = `
      <div class="handset-label">On Asha's phone</div>
      <div class="handset-screen">
        <div class="handset-title">${esc(ev.phone.title)}</div>
        <div class="handset-msg">${esc(ev.phone.message)}</div>
        <div class="handset-from">${esc(ev.phone.from)}</div>
        <div class="handset-verified ${ev.phone.verified ? "sig-ok" : "sig-bad"}">${ev.phone.verified
          ? `${ICON.check}Signed by the control room` : `${ICON.warn}Could not verify the sender`}</div>
      </div>`;
  } else {
    phone.hidden = true;
  }
}

/** Asha → Ravi → Meera → Control room, showing where the message is right now. */
function chainHtml(chain, at, direction) {
  const up = direction !== "down";
  return chain.map((name, i) => {
    const done = up ? i < at : i > at;
    const cls = i === at ? "active" : done ? "done" : "";
    const edgeDone = up ? i < at : i >= at;
    const edge = i < chain.length - 1
      ? `<span class="chain-edge ${edgeDone ? "done" : ""}">${up ? ICON.arrow : ICON.back}</span>` : "";
    return `<span class="chain-node ${cls} ${up ? "up" : "down"}">${esc(name)}</span>${edge}`;
  }).join("");
}
