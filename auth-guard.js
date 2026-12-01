/**
 * auth-guard.js v9 — display:none 차단 + UID 에러텍스트 직접 삽입
 * (110) 로그인 풀림 기록: /sf-authlog.js — 콘솔에서 sfAuthLog()
 * (148) 관리자 목록(common.js SF_ADMIN_UIDS)을 못 읽은 탭은 signOut하지 않는다 — signOut은 같은 브라우저의 모든 탭을
 *       같이 로그아웃시킨다. 148: 금호석유 노트를 연 탭 하나가 목록 없이 떠 있으면서 로그인할 때마다 30~60초 안에
 *       「관리자 아님」으로 signOut → 내장 브라우저가 계속 풀림(108~147 「로그인이 1분 안팎에 풀림」의 원인).
 *       목록은 최대 10초 기다리고, 끝내 없으면 이 탭만 잠그고 「새로고침」 안내(기록 no-list).
 */
import { initializeApp, getApps } from "https://www.gstatic.com/firebasejs/12.14.0/firebase-app.js";
import { getAuth, GoogleAuthProvider, signInWithPopup, signOut, onAuthStateChanged } from "https://www.gstatic.com/firebasejs/12.14.0/firebase-auth.js";
import { authLog, setState, onAuthChange } from "/sf-authlog.js?v=1";

/* 관리자 UID는 common.js 의 window.SF_ADMIN_UIDS 한 곳에서 관리.
   이 파일은 module이라 일반 script인 common.js가 실행된 뒤에 돈다. 없으면 아무도 통과 못 함(잠금 쪽으로 실패). */
function isAdmin(uid){ return (window.SF_ADMIN_UIDS || []).includes(uid); }
function listReady(){ const l = window.SF_ADMIN_UIDS; return Array.isArray(l) && l.length > 0; }
async function waitList(){
  for (let i = 0; i < 50 && !listReady(); i++) await new Promise(r => setTimeout(r, 200));
  return listReady();
}
const firebaseConfig = {
  apiKey: "AIzaSyB-Ynu-KdYL4sqPers2XnPt5dEEsKsXvMY",
  authDomain: "swingfarmer-board01.firebaseapp.com",
  projectId: "swingfarmer-board01",
  storageBucket: "swingfarmer-board01.firebasestorage.app",
  messagingSenderId: "312575044644",
  appId: "1:312575044644:web:81d754eb1d90f25454fcb1"
};

const app = getApps().length ? getApps()[0] : initializeApp(firebaseConfig);
const auth = getAuth(app);
const provider = new GoogleAuthProvider();
provider.setCustomParameters({ prompt: "select_account" });

let _rejected = null;

/* ── DOM 커버 ── */
function ensureCover() {
  if (document.getElementById("sf-auth-cover")) return;
  const cover = document.createElement("div");
  cover.id = "sf-auth-cover";
  document.body.prepend(cover);
}
function removeCover() {
  const c = document.getElementById("sf-auth-cover");
  if (c) c.remove();
}

/* ── 로그인 월 UI ── */
function createWall(rejectedEmail, rejectedUid) {
  let wall = document.getElementById("sf-auth-wall");
  if (!wall) {
    wall = document.createElement("div");
    wall.id = "sf-auth-wall";
    document.body.prepend(wall);
  }

  /* UID를 에러 텍스트 안에 직접 넣음 — 별도 div 아님 */
  let errMsg = '';
  if (rejectedEmail) {
    errMsg = `관리자 계정이 아닙니다. (${rejectedEmail})<br><br>`
           + `<span style="background:#f1f5f9;padding:6px 10px;border-radius:6px;`
           + `font-size:13px;color:#333;display:inline-block;user-select:all;`
           + `word-break:break-all;font-family:monospace">`
           + `UID: ${rejectedUid}</span>`;
  }

  wall.innerHTML = `
    <div class="sf-aw-box">
      <div class="sf-aw-icon">🔒</div>
      <div class="sf-aw-title">스윙파머 금융도구</div>
      <div class="sf-aw-desc">개인 전용 공간입니다.<br>관리자 로그인이 필요합니다.</div>
      <button class="sf-aw-btn" id="sfAwBtn">
        <img src="https://www.gstatic.com/firebasejs/ui/2.0.0/images/auth/google.svg" alt="">
        Google 로그인
      </button>
      <div class="sf-aw-err" id="sfAwErr">${errMsg}</div>
    </div>`;
  if (rejectedEmail) document.getElementById("sfAwErr").style.display = "block";
  document.getElementById("sfAwBtn").addEventListener("click", async () => {
    const errEl = document.getElementById("sfAwErr");
    if (errEl) { errEl.style.display = "none"; errEl.innerHTML = ""; }
    _rejected = null;
    try {
      await signInWithPopup(auth, provider);
    } catch (e) {
      if (errEl) {
        errEl.textContent = "로그인 실패: " + e.message;
        errEl.style.display = "block";
      }
    }
  });
  ensureCover();
}

/* ── 로그아웃 버튼 ── */
function createLogoutBtn(user) {
  if (document.getElementById("sf-logout-btn")) return;
  const btn = document.createElement("button");
  btn.id = "sf-logout-btn";
  btn.title = user.email || "로그아웃";
  btn.textContent = "🔓";
  btn.addEventListener("click", () => { _rejected = null; authLog("out-btn"); setState("out"); signOut(auth); });
  document.body.appendChild(btn);
}

function removeLogoutBtn() {
  const btn = document.getElementById("sf-logout-btn");
  if (btn) btn.remove();
}

/* ── Auth 상태 감시 ── */
let _seq = 0;
onAuthStateChanged(auth, async (user) => {
  const my = ++_seq;
  if (user && !listReady()) {
    const ok = await waitList();
    if (my !== _seq) return;                       // 기다리는 사이 상태가 또 바뀜 → 새 호출이 처리
    if (!ok) {                                     // 목록 없음 = 판단 불가 → 이 탭만 잠금, 로그아웃 안 함
      document.body.classList.remove("sf-authed");
      removeLogoutBtn();
      authLog("no-list");
      createWall();
      const w = document.querySelector("#sf-auth-wall .sf-aw-err");
      if (w) w.innerHTML = '관리자 목록(common.js)을 못 읽었습니다 — 새로고침(F5)해 주세요.';
      return;
    }
  }
  if (user && isAdmin(user.uid)) {
    _rejected = null;
    const wall = document.getElementById("sf-auth-wall");
    if (wall) wall.remove();
    removeCover();
    document.body.classList.add("sf-authed");
    createLogoutBtn(user);
    onAuthChange("admin");
  } else {
    document.body.classList.remove("sf-authed");
    removeLogoutBtn();
    if (user && !isAdmin(user.uid)) {
      _rejected = { email: user.email, uid: user.uid };
      authLog("out-nonadmin"); setState("out");
      signOut(auth);
      return;
    }
    onAuthChange("none");
    if (_rejected) {
      createWall(_rejected.email, _rejected.uid);
    } else {
      createWall();
    }
  }
});
