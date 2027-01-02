import streamlit as st
import sqlite3
import json
import os
import uuid
import secrets
import hashlib
import hmac
import base64
import urllib.request
import urllib.error
from datetime import datetime
from math import ceil, log2

# =====================================
# 기본 설정
# =====================================

st.set_page_config(
    page_title="TOURNAMENT ARENA",
    page_icon="🏆",
    layout="wide"
)

DB_PATH = os.getenv("DB_PATH", "./data/tournaments.db")
os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)

ADMIN_MASTER_PIN = os.getenv("ADMIN_MASTER_PIN", "111111")


def _get_secret(key, default=""):
    try:
        if key in st.secrets:
            return str(st.secrets[key])
    except Exception:
        pass
    return os.getenv(key, default)


GITHUB_TOKEN = _get_secret("GITHUB_TOKEN", "")
GITHUB_REPO = _get_secret("GITHUB_REPO", "z41nl/chess-comp")
GITHUB_BRANCH = _get_secret("GITHUB_BRANCH", "main")
GITHUB_DB_PATH = _get_secret("GITHUB_DB_PATH", "data/tournaments.db")


# =====================================
# GITHUB DB 동기화
# =====================================

def _github_headers():
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "tournament-arena-streamlit",
    }
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    return headers


def _github_contents_url():
    return f"https://api.github.com/repos/{GITHUB_REPO}/contents/{GITHUB_DB_PATH}"


def _github_get_file():
    url = f"{_github_contents_url()}?ref={GITHUB_BRANCH}"
    req = urllib.request.Request(url, headers=_github_headers(), method="GET")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def sync_db_from_github(force=False):
    """GitHub 저장소의 DB 파일을 로컬 DB_PATH로 복원합니다."""
    if not GITHUB_REPO:
        return False, "GITHUB_REPO 미설정"

    local_exists = os.path.exists(DB_PATH) and os.path.getsize(DB_PATH) > 0
    if local_exists and not force:
        return False, "로컬 DB 존재"

    try:
        meta = _github_get_file()
        if not meta or "content" not in meta:
            return False, "원격 DB 없음"

        raw_bytes = base64.b64decode(meta["content"])
        with open(DB_PATH, "wb") as f:
            f.write(raw_bytes)

        st.session_state["gh_db_sha"] = meta.get("sha")
        return True, "GitHub에서 DB 복원 완료"
    except Exception as e:
        return False, f"복원 실패: {e}"


def sync_db_to_github(message="chore: sync tournaments.db"):
    """로컬 SQLite DB를 GitHub 저장소에 커밋합니다."""
    if not GITHUB_TOKEN:
        return False, "GITHUB_TOKEN 미설정 (로컬 저장만 수행)"
    if not os.path.exists(DB_PATH):
        return False, "로컬 DB 파일 없음"

    try:
        with open(DB_PATH, "rb") as f:
            content_b64 = base64.b64encode(f.read()).decode("ascii")

        sha = st.session_state.get("gh_db_sha")
        if not sha:
            meta = _github_get_file()
            if meta:
                sha = meta.get("sha")

        payload = {
            "message": message,
            "content": content_b64,
            "branch": GITHUB_BRANCH,
        }
        if sha:
            payload["sha"] = sha

        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            _github_contents_url(),
            data=data,
            headers=_github_headers(),
            method="PUT",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            new_sha = (body.get("content") or {}).get("sha")
            if new_sha:
                st.session_state["gh_db_sha"] = new_sha
        return True, "GitHub 동기화 완료"
    except urllib.error.HTTPError as e:
        if e.code == 409:
            # SHA 충돌 시 최신 SHA 재조회 후 1회 재시도
            try:
                meta = _github_get_file()
                if meta and meta.get("sha"):
                    st.session_state["gh_db_sha"] = meta["sha"]
                    payload["sha"] = meta["sha"]
                    req2 = urllib.request.Request(
                        _github_contents_url(),
                        data=json.dumps(payload).encode("utf-8"),
                        headers=_github_headers(),
                        method="PUT",
                    )
                    with urllib.request.urlopen(req2, timeout=20) as resp2:
                        body2 = json.loads(resp2.read().decode("utf-8"))
                        st.session_state["gh_db_sha"] = (body2.get("content") or {}).get("sha")
                    return True, "충돌 해결 후 GitHub 동기화 완료"
            except Exception as e2:
                return False, f"재시도 실패: {e2}"
        return False, f"GitHub 업로드 오류 ({e.code})"
    except Exception as e:
        return False, f"GitHub 동기화 실패: {e}"


# =====================================
# 디자인
# =====================================

st.markdown("""
<style>
.stApp {
    background: #101522;
    color: white;
}
.block-container {
    max-width: 1440px;
    padding-top: 2rem;
}
h1, h2, h3 {
    color: #ffffff;
}
.main-title {
    font-size: 48px;
    font-weight: 900;
    text-align: center;
    color: #83adff;
    letter-spacing: 0.5px;
}
.subtitle {
    text-align: center;
    color: #aab8d0;
    font-size: 15px;
    margin-bottom: 32px;
}
.round-header {
    text-align: center;
    font-weight: 800;
    font-size: 21px;
    margin-top: 12px;
    margin-bottom: 12px;
    padding-bottom: 6px;
    border-bottom: 2px solid rgba(131, 173, 255, 0.25);
    color: #dbe8ff;
}
.winners-final-header {
    text-align: center;
    font-weight: 900;
    font-size: 25px;
    margin-top: 16px;
    margin-bottom: 14px;
    padding: 8px 12px;
    border-radius: 10px;
    background: rgba(131, 173, 255, 0.14);
    border: 1px solid rgba(131, 173, 255, 0.45);
    color: #ffffff;
}
.champion-banner {
    background: linear-gradient(135deg, rgba(255, 215, 0, 0.20), rgba(255, 159, 28, 0.14));
    border: 2px solid #ffd43b;
    border-radius: 18px;
    padding: 26px 28px;
    margin: 20px 0 24px 0;
    text-align: center;
    box-shadow: 0 10px 28px rgba(255, 212, 59, 0.16);
}
.champion-label {
    font-size: 16px;
    font-weight: 700;
    color: #ffe066;
    letter-spacing: 2px;
    text-transform: uppercase;
    margin-bottom: 6px;
}
.champion-name {
    font-size: 36px;
    font-weight: 900;
    color: #ffffff;
    line-height: 1.25;
}
.winner-badge, .winners-final-player, .player-row {
    word-break: break-word;
    overflow-wrap: anywhere;
    white-space: normal;
    line-height: 1.35;
}
.winner-badge {
    font-size: 15px;
    font-weight: 800;
    padding: 6px 10px;
    border-radius: 8px;
    background: rgba(255, 212, 59, 0.14);
    border: 1px solid rgba(255, 212, 59, 0.45);
    color: #ffe066;
    margin-bottom: 6px;
}
.winners-final-badge {
    font-size: 20px !important;
    padding: 10px 14px !important;
    margin-bottom: 10px !important;
}
.winners-final-player {
    font-size: 19px !important;
    font-weight: 700 !important;
    padding: 8px 6px !important;
}
.player-row {
    font-size: 15px;
    font-weight: 600;
    padding: 4px 2px;
}
div[data-testid="stMetric"] {
    background: #1c2940;
    padding: 18px 20px;
    border-radius: 14px;
    border: 1px solid rgba(131, 173, 255, 0.15);
}
div[data-testid="stMetric"] label {
    font-size: 15px !important;
}
div[data-testid="stMetric"] div[data-testid="stMetricValue"] {
    font-size: 28px !important;
    font-weight: 800 !important;
}
.stButton button {
    border-radius: 10px;
    min-height: 46px;
    height: auto !important;
    padding: 8px 10px !important;
    font-size: 13px !important;
    font-weight: 700 !important;
    white-space: normal !important;
    word-break: break-word !important;
    overflow-wrap: anywhere !important;
    line-height: 1.3 !important;
}
.footer {
    text-align: center;
    color: #77869e;
    font-size: 14px;
    margin-top: 56px;
}
</style>
""", unsafe_allow_html=True)

# =====================================
# DATABASE
# =====================================

def connect():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=30000")
    return con


def checkpoint_db():
    """WAL 내용을 메인 DB 파일로 플러시해 GitHub 업로드 시 누락을 방지합니다."""
    with connect() as con:
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.commit()


def init_db():
    if "db_bootstrapped" not in st.session_state:
        sync_db_from_github(force=False)
        st.session_state["db_bootstrapped"] = True

    with connect() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("""
        CREATE TABLE IF NOT EXISTS tournaments (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            participants TEXT NOT NULL,
            rounds TEXT NOT NULL,
            pin_salt TEXT NOT NULL,
            pin_hash TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """)
        con.commit()


init_db()

# =====================================
# PIN 보안
# =====================================

def hash_pin(pin, salt):
    return hashlib.pbkdf2_hmac(
        "sha256",
        pin.encode(),
        bytes.fromhex(salt),
        200000
    ).hex()


def verify_pin(pin, salt, stored_hash):
    if not pin:
        return False
    if hmac.compare_digest(pin, ADMIN_MASTER_PIN):
        return True
    return hmac.compare_digest(
        hash_pin(pin, salt),
        stored_hash
    )


def normalize_bracket(raw_bracket):
    if isinstance(raw_bracket, list):
        return {
            "format": "legacy_single_elimination",
            "winners": raw_bracket,
            "losers": [],
            "grand_final": {"a": None, "b": None, "winner": None, "loser": None},
            "reset_final": {"a": None, "b": None, "winner": None, "loser": None},
            "champion": None,
        }
    return raw_bracket


# =====================================
# 무작위 셔플 & DOUBLE ELIMINATION 대진표
# =====================================

def shuffle_players(names):
    arr = list(names)
    for i in range(len(arr) - 1, 0, -1):
        j = secrets.randbelow(i + 1)
        arr[i], arr[j] = arr[j], arr[i]
    return arr


def _set_match_winner(match, player):
    if player is None:
        match["winner"] = None
        match["loser"] = None
        return

    match["winner"] = player
    if match["a"] is not None and match["b"] is not None:
        match["loser"] = match["b"] if player == match["a"] else match["a"]
    else:
        match["loser"] = None


def _sync_match_slots(match, a, b):
    if match["a"] != a or match["b"] != b:
        match["winner"] = None
        match["loser"] = None

    match["a"] = a
    match["b"] = b

    if a is not None and b is None:
        match["winner"] = a
        match["loser"] = None
    elif b is not None and a is None:
        match["winner"] = b
        match["loser"] = None
    elif a is None and b is None:
        match["winner"] = None
        match["loser"] = None


def _spread_byes(names, size):
    slots = [None] * size
    even_indices = list(range(0, size, 2))
    odd_indices = list(range(1, size, 2))

    idx = 0
    for name in names:
        if idx < len(even_indices):
            slots[even_indices[idx]] = name
        else:
            slots[odd_indices[idx - len(even_indices)]] = name
        idx += 1
    return slots


def make_bracket(names):
    size = 2 ** ceil(log2(len(names)))
    total_rounds = int(log2(size))

    players = _spread_byes(list(names), size)

    winners = []
    first_round = []

    for i in range(0, size, 2):
        a = players[i]
        b = players[i + 1]

        winner = a if (a is not None and b is None) else (
            b if (b is not None and a is None) else None
        )

        first_round.append({
            "a": a,
            "b": b,
            "winner": winner,
            "loser": None
        })

    winners.append(first_round)

    for r in range(1, total_rounds):
        count = size // (2 ** (r + 1))
        winners.append([
            {"a": None, "b": None, "winner": None, "loser": None}
            for _ in range(count)
        ])

    losers = []
    losers_round_count = max(0, (total_rounds - 1) * 2)

    for r in range(losers_round_count):
        count = size // (2 ** ((r // 2) + 2))
        losers.append([
            {"a": None, "b": None, "winner": None, "loser": None}
            for _ in range(max(1, count))
        ])

    grand_final = {"a": None, "b": None, "winner": None, "loser": None}
    reset_final = {"a": None, "b": None, "winner": None, "loser": None}

    bracket = {
        "format": "double_elimination",
        "size": size,
        "winners": winners,
        "losers": losers,
        "grand_final": grand_final,
        "reset_final": reset_final,
        "champion": None
    }

    update_bracket(bracket)
    return bracket


def update_bracket(bracket):
    if bracket.get("format") == "legacy_single_elimination":
        return

    winners = bracket["winners"]
    losers = bracket["losers"]

    for r in range(1, len(winners)):
        previous = winners[r - 1]
        for i, match in enumerate(winners[r]):
            a = previous[i * 2]["winner"]
            b = previous[i * 2 + 1]["winner"]
            _sync_match_slots(match, a, b)

    for r, matches in enumerate(losers):
        for i, match in enumerate(matches):
            if r == 0:
                w_r0 = winners[0]
                a = w_r0[i * 2]["loser"] if i * 2 < len(w_r0) else None
                b = w_r0[i * 2 + 1]["loser"] if i * 2 + 1 < len(w_r0) else None

            elif r % 2 == 1:
                previous = losers[r - 1]
                a = previous[i]["winner"] if i < len(previous) else None

                w_round_idx = (r + 1) // 2
                if w_round_idx < len(winners):
                    w_source = winners[w_round_idx]
                    if len(w_source) == len(matches):
                        b = w_source[i]["loser"]
                    elif len(w_source) * 2 == len(matches):
                        b = w_source[i // 2]["loser"]
                    else:
                        b = w_source[i]["loser"] if i < len(w_source) else None
                else:
                    b = None

            else:
                previous = losers[r - 1]
                left_match = previous[i * 2] if i * 2 < len(previous) else None
                right_match = previous[i * 2 + 1] if i * 2 + 1 < len(previous) else None

                a = left_match["winner"] if left_match else None
                b = right_match["winner"] if right_match else None

            _sync_match_slots(match, a, b)

    winner_champion = winners[-1][0]["winner"] if winners and winners[-1] else None
    loser_champion = losers[-1][0]["winner"] if losers and losers[-1] else None

    final = bracket["grand_final"]
    _sync_match_slots(final, winner_champion, loser_champion)

    reset = bracket["reset_final"]

    if final["winner"] is not None and final["winner"] == final["a"]:
        bracket["champion"] = final["winner"]
        reset["a"] = None
        reset["b"] = None
        reset["winner"] = None
        reset["loser"] = None

    elif final["winner"] is not None and final["winner"] == final["b"]:
        _sync_match_slots(reset, final["a"], final["b"])
        bracket["champion"] = reset["winner"]

    else:
        reset["a"] = None
        reset["b"] = None
        reset["winner"] = None
        reset["loser"] = None
        bracket["champion"] = None


# =====================================
# 데이터 저장 및 백업/복원
# =====================================

def create_tournament(title, names):
    shuffled_names = shuffle_players(names)
    tournament_id = uuid.uuid4().hex[:12]
    pin = str(secrets.randbelow(90000000) + 10000000)

    salt = secrets.token_hex(16)
    pin_hash = hash_pin(pin, salt)

    now = datetime.now().isoformat()
    bracket = make_bracket(shuffled_names)

    with connect() as con:
        con.execute("""
        INSERT INTO tournaments
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            tournament_id,
            title,
            json.dumps(shuffled_names, ensure_ascii=False),
            json.dumps(bracket, ensure_ascii=False),
            salt,
            pin_hash,
            now,
            now
        ))
        con.commit()

    checkpoint_db()
    ok, msg = sync_db_to_github(f"feat: create tournament {title} ({tournament_id})")
    st.session_state["last_sync_msg"] = f"{'✅' if ok else '⚠️'} {msg}"

    return tournament_id, pin


def get_tournament(tid):
    with connect() as con:
        return con.execute(
            "SELECT * FROM tournaments WHERE id=?",
            (tid,)
        ).fetchone()


def get_all_tournaments():
    with connect() as con:
        return con.execute("""
        SELECT id, title, participants, created_at
        FROM tournaments
        ORDER BY created_at DESC
        LIMIT 100
        """).fetchall()


def export_all_tournaments_json():
    with connect() as con:
        rows = con.execute("SELECT * FROM tournaments ORDER BY created_at DESC").fetchall()
    payload = [dict(r) for r in rows]
    return json.dumps(payload, ensure_ascii=False, indent=2)


def import_tournaments_json(raw_text):
    items = json.loads(raw_text)
    if not isinstance(items, list):
        raise ValueError("JSON 최상위는 리스트여야 합니다.")

    imported = 0
    with connect() as con:
        for item in items:
            if not all(k in item for k in ("id", "title", "participants", "rounds", "pin_salt", "pin_hash")):
                continue
            now = datetime.now().isoformat()
            con.execute("""
            INSERT OR REPLACE INTO tournaments
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                str(item["id"]),
                str(item["title"]),
                item["participants"] if isinstance(item["participants"], str) else json.dumps(item["participants"], ensure_ascii=False),
                item["rounds"] if isinstance(item["rounds"], str) else json.dumps(item["rounds"], ensure_ascii=False),
                str(item["pin_salt"]),
                str(item["pin_hash"]),
                item.get("created_at") or now,
                item.get("updated_at") or now,
            ))
            imported += 1
        con.commit()

    checkpoint_db()
    ok, msg = sync_db_to_github(f"chore: import {imported} tournaments")
    st.session_state["last_sync_msg"] = f"{'✅' if ok else '⚠️'} {msg}"
    return imported


def save_bracket(tid, bracket):
    with connect() as con:
        con.execute("""
        UPDATE tournaments
        SET rounds=?, updated_at=?
        WHERE id=?
        """, (
            json.dumps(bracket, ensure_ascii=False),
            datetime.now().isoformat(),
            tid
        ))
        con.commit()

    checkpoint_db()
    ok, msg = sync_db_to_github(f"chore: update bracket {tid}")
    st.session_state["last_sync_msg"] = f"{'✅' if ok else '⚠️'} {msg}"


# =====================================
# 대진표 승자 처리
# =====================================

def select_winner(tid, bracket, section, r, i, player):
    if bracket.get("format") == "legacy_single_elimination":
        return

    if section == "grand_final":
        match = bracket["grand_final"]
    elif section == "reset_final":
        match = bracket["reset_final"]
    else:
        match = bracket[section][r][i]

    if not match["a"] or not match["b"]:
        return

    if player not in (match["a"], match["b"]):
        return

    _set_match_winner(match, player)
    update_bracket(bracket)
    save_bracket(tid, bracket)


# =====================================
# 삼각형(피라미드) UI 렌더링 헬퍼
# =====================================

def get_round_label(prefix, r, total_rounds):
    remaining = total_rounds - r
    if remaining == 1:
        return f"{prefix} 결승"
    if remaining == 2:
        return f"{prefix} 준결승"
    return f"{prefix} {r + 1}R"


def render_match_card(
    tid,
    bracket,
    section,
    r,
    i,
    match,
    can_edit,
    title_prefix="경기",
    is_winners_final=False
):
    with st.container(border=True):
        st.caption(f"**{title_prefix} {i + 1}**")

        a = match["a"]
        b = match["b"]
        winner = match["winner"]

        badge_cls = "winner-badge winners-final-badge" if is_winners_final else "winner-badge"
        player_cls = "winners-final-player" if is_winners_final else "player-row"

        if not a and not b:
            st.caption("대기 중")

        elif a and not b:
            st.markdown(f'<div class="{badge_cls}">🏆 {a}</div>', unsafe_allow_html=True)
            st.caption("부전승")

        elif b and not a:
            st.markdown(f'<div class="{badge_cls}">🏆 {b}</div>', unsafe_allow_html=True)
            st.caption("부전승")

        else:
            if can_edit:
                label_a = ("🏆 " if winner == a else "") + a
                label_b = ("🏆 " if winner == b else "") + b

                if is_winners_final:
                    label_a = f"★ {label_a}"
                    label_b = f"★ {label_b}"

                if st.button(
                    label_a,
                    key=f"{tid}_{section}_{r}_{i}_a",
                    use_container_width=True
                ):
                    select_winner(tid, bracket, section, r, i, a)
                    st.rerun()

                if st.button(
                    label_b,
                    key=f"{tid}_{section}_{r}_{i}_b",
                    use_container_width=True
                ):
                    select_winner(tid, bracket, section, r, i, b)
                    st.rerun()

            else:
                st.markdown(
                    f'<div class="{badge_cls if winner == a else player_cls}">'
                    f'{"🏆 " if winner == a else ""}{a}</div>',
                    unsafe_allow_html=True
                )
                st.markdown(
                    f'<div class="{badge_cls if winner == b else player_cls}">'
                    f'{"🏆 " if winner == b else ""}{b}</div>',
                    unsafe_allow_html=True
                )


def _auto_columns_per_row(match_count):
    if match_count <= 4:
        return match_count
    return 4


def render_triangle_rounds(tid, bracket, rounds_list, section, prefix, can_edit):
    if not rounds_list:
        return

    total_rounds = len(rounds_list)

    for r, matches in enumerate(rounds_list):
        label = get_round_label(prefix, r, total_rounds)
        is_winners_final = (section == "winners" and (total_rounds - r) == 1)

        if is_winners_final:
            st.markdown(
                f'<div class="winners-final-header">👑 {label}</div>',
                unsafe_allow_html=True
            )
        else:
            st.markdown(f'<div class="round-header">{label}</div>', unsafe_allow_html=True)

        match_count = len(matches)
        cols_per_row = _auto_columns_per_row(match_count)

        for start in range(0, match_count, cols_per_row):
            chunk = matches[start:start + cols_per_row]
            row_cols = st.columns(cols_per_row)
            for offset, match in enumerate(chunk):
                idx = start + offset
                with row_cols[offset]:
                    render_match_card(
                        tid,
                        bracket,
                        section,
                        r,
                        idx,
                        match,
                        can_edit,
                        f"{prefix} 경기",
                        is_winners_final=is_winners_final
                    )


# =====================================
# 세션 상태
# =====================================

if "edit_ids" not in st.session_state:
    st.session_state.edit_ids = set()

# =====================================
# 헤더
# =====================================

st.markdown(
    '<div class="main-title">🏆 TOURNAMENT ARENA</div>',
    unsafe_allow_html=True
)

st.markdown(
    '<div class="subtitle">DOUBLE ELIMINATION · TRIANGLE BRACKET · COMPETE · CHAMPION</div>',
    unsafe_allow_html=True
)

if st.session_state.get("last_sync_msg"):
    st.caption(f"GitHub DB 상태 ({GITHUB_REPO}): {st.session_state['last_sync_msg']}")

# =====================================
# 페이지 선택
# =====================================

params = st.query_params
tid = params.get("id")

# =====================================
# 대회 상세 페이지
# =====================================

if tid:
    row = get_tournament(tid)

    if not row:
        st.error("존재하지 않는 대회입니다.")
        if st.button("메인으로 돌아가기"):
            st.query_params.clear()
            st.rerun()
    else:
        bracket = normalize_bracket(json.loads(row["rounds"]))
        participants = json.loads(row["participants"])
        is_legacy = bracket.get("format") == "legacy_single_elimination"

        winners = bracket.get("winners", [])
        losers = bracket.get("losers", [])
        grand_final = bracket.get("grand_final", {"a": None, "b": None, "winner": None})
        reset_final = bracket.get("reset_final", {"a": None, "b": None, "winner": None})
        champion = bracket.get("champion")

        total_match_rounds = len(winners) + len(losers) + 1 + (
            1 if (reset_final.get("a") and reset_final.get("b")) else 0
        )

        st.button(
            "← 전체 대회 목록",
            on_click=lambda: st.query_params.clear()
        )

        st.title("🏆 " + row["title"])

        if champion:
            st.balloons()
            st.markdown(
                f"""
                <div class="champion-banner">
                    <div class="champion-label">👑 Tournament Champion · 1st Place</div>
                    <div class="champion-name">🏆 {champion}</div>
                </div>
                """,
                unsafe_allow_html=True
            )

        c1, c2, c3 = st.columns(3)
        c1.metric("참가자", f"{len(participants)}명")
        c2.metric("전체 라운드", f"{total_match_rounds}개")
        c3.metric("1등 우승자", f"🏆 {champion}" if champion else "진행 중")

        st.divider()

        can_edit = (tid in st.session_state.edit_ids) and not is_legacy

        if is_legacy:
            st.warning("구버전 단일 엘리미네이션 데이터라 읽기 전용으로 표시됩니다. 수정하려면 새 대회를 생성하세요.")
        elif not can_edit:
            with st.expander("🔐 대회 관리자 로그인"):
                with st.form("pin_form"):
                    pin_input = st.text_input(
                        "대회 수정 PIN (또는 마스터 PIN 111111)",
                        type="password"
                    )
                    submitted = st.form_submit_button("로그인")

                    if submitted:
                        if verify_pin(pin_input, row["pin_salt"], row["pin_hash"]):
                            st.session_state.edit_ids.add(tid)
                            st.success("관리자 인증 성공!")
                            st.rerun()
                        else:
                            st.error("PIN이 올바르지 않습니다.")
        else:
            st.success("관리자 모드 (더블 엘리미네이션)")

        st.subheader("⚔️ 승자조 (Winners Bracket)")
        render_triangle_rounds(tid, bracket, winners, "winners", "승자조", can_edit)

        st.divider()
        st.subheader("🔥 패자조 (Losers Bracket)")
        if losers:
            render_triangle_rounds(tid, bracket, losers, "losers", "패자조", can_edit)
        else:
            st.info("참가자가 2명인 경우 패자조 라운드 없이 결승으로 바로 진행됩니다.")

        st.divider()
        st.subheader("👑 그랜드 파이널 (Grand Final)")

        show_reset = bool(reset_final.get("a") and reset_final.get("b"))

        if show_reset:
            _, c_gf, c_rf, _ = st.columns([0.8, 1.2, 1.2, 0.8])
            with c_gf:
                st.markdown('<div class="round-header">그랜드 파이널</div>', unsafe_allow_html=True)
                st.caption("A: 승자조 우승자(무패) / B: 패자조 우승자(1패)")
                render_match_card(tid, bracket, "grand_final", 0, 0, grand_final, can_edit, "그랜드 파이널")
            with c_rf:
                st.markdown('<div class="round-header">브래킷 리셋 결승</div>', unsafe_allow_html=True)
                st.caption("패자조 진출자가 그랜드 파이널 승리 후 최종 결정전 진행")
                render_match_card(tid, bracket, "reset_final", 0, 0, reset_final, can_edit, "리셋 결승")
        else:
            _, c_gf, _ = st.columns([1.3, 1.4, 1.3])
            with c_gf:
                st.markdown('<div class="round-header">그랜드 파이널</div>', unsafe_allow_html=True)
                st.caption("A: 승자조 우승자(무패) / B: 패자조 우승자(1패)")
                render_match_card(tid, bracket, "grand_final", 0, 0, grand_final, can_edit, "그랜드 파이널")

        st.divider()
        st.subheader("🔗 공유")
        st.code(f"?id={tid}")
        st.caption("현재 브라우저 주소를 복사하면 다른 사람도 대진표를 볼 수 있습니다.")

# =====================================
# 메인 페이지
# =====================================

else:
    st.subheader("✨ 새로운 대회 만들기 (더블 엘리미네이션)")

    with st.form("create_form"):
        title = st.text_input("대회 이름", placeholder="예: 2026 학교 축구 대회")
        names_text = st.text_area(
            "참가자 이름",
            placeholder="김철수\n이영희\n박민수\n최지우",
            height=220
        )
        st.caption("한 줄에 한 명씩 입력해주세요. 생성 시 무작위로 섞여 배정됩니다. 최소 2명 ~ 최대 128명.")

        submitted = st.form_submit_button(
            "🏆 더블 엘리미네이션 대진표 생성하기",
            use_container_width=True
        )

        if submitted:
            names = [n.strip() for n in names_text.splitlines() if n.strip()]

            if not title.strip():
                st.error("대회 이름을 입력해주세요.")
            elif len(names) < 2:
                st.error("최소 2명의 참가자가 필요합니다.")
            elif len(names) > 128:
                st.error("참가자는 최대 128명까지 가능합니다.")
            elif len(set(names)) != len(names):
                st.error("중복된 참가자 이름이 있습니다.")
            elif any(len(n) > 50 for n in names):
                st.error("참가자 이름은 50자 이하로 입력해주세요.")
            elif len(title.strip()) > 100:
                st.error("대회 이름은 100자 이하로 입력해주세요.")
            else:
                new_id, new_pin = create_tournament(title.strip(), names)
                st.session_state.edit_ids.add(new_id)
                st.session_state.new_pin = new_pin
                st.query_params["id"] = new_id
                st.rerun()

    if "new_pin" in st.session_state:
        st.warning("⚠️ 이 PIN은 대회 수정 권한을 위한 번호입니다. 안전한 곳에 따로 보관하세요.")
        st.code(st.session_state.new_pin)
        st.caption("PIN을 잊으면 기존 대회를 수정할 수 없습니다.")
        if st.button("PIN 확인 완료"):
            del st.session_state.new_pin
            st.rerun()

    st.divider()
    st.subheader("💾 GitHub DB 동기화 & JSON 백업")
    st.caption(f"저장소: `{GITHUB_REPO}` (`{GITHUB_DB_PATH}` @ `{GITHUB_BRANCH}`)")

    col_sync1, col_sync2, col_dl, col_ul = st.columns(4)
    with col_sync1:
        if st.button("🔄 GitHub에서 불러오기", use_container_width=True):
            ok, msg = sync_db_from_github(force=True)
            st.session_state["last_sync_msg"] = f"{'✅' if ok else '⚠️'} {msg}"
            st.rerun()
    with col_sync2:
        if st.button("☁️ GitHub에 지금 저장", use_container_width=True):
            checkpoint_db()
            ok, msg = sync_db_to_github("chore: manual db sync")
            st.session_state["last_sync_msg"] = f"{'✅' if ok else '⚠️'} {msg}"
            st.rerun()
    with col_dl:
        st.download_button(
            "⬇️ JSON 백업",
            data=export_all_tournaments_json(),
            file_name="tournaments_backup.json",
            mime="application/json",
            use_container_width=True
        )
    with col_ul:
        uploaded = st.file_uploader("⬆️ JSON 복원", type=["json"], label_visibility="collapsed")
        if uploaded is not None:
            try:
                count = import_tournaments_json(uploaded.getvalue().decode("utf-8"))
                st.success(f"{count}개 대회를 복원했습니다.")
                st.rerun()
            except Exception as e:
                st.error(f"복원 실패: {e}")

    st.divider()
    st.subheader("🌍 공개된 대회 목록")

    tournaments = get_all_tournaments()
    if not tournaments:
        st.info("아직 만들어진 대회가 없습니다.")

    for item in tournaments:
        names = json.loads(item["participants"])
        with st.container(border=True):
            c1, c2, c3 = st.columns([3, 1, 1])
            c1.markdown(f"### 🏆 {item['title']}")
            c1.caption(item["created_at"][:10])
            c2.metric("참가자", f"{len(names)}명")
            if c3.button("대회 보기", key=f"open_{item['id']}"):
                st.query_params["id"] = item["id"]
                st.rerun()

st.markdown(
    '<div class="footer">TOURNAMENT ARENA · 2027</div>',
    unsafe_allow_html=True
)
