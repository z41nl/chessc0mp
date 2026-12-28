import streamlit as st
import sqlite3
import json
import os
import uuid
import secrets
import hashlib
import hmac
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
    max-width: 1400px;
    padding-top: 2rem;
}
h1, h2, h3 {
    color: #ffffff;
}
.main-title {
    font-size: 42px;
    font-weight: 900;
    text-align: center;
    color: #83adff;
}
.subtitle {
    text-align: center;
    color: #aab8d0;
    margin-bottom: 30px;
}
div[data-testid="stMetric"] {
    background: #1c2940;
    padding: 15px;
    border-radius: 12px;
}
.stButton button {
    border-radius: 10px;
    min-height: 40px;
}
.match-card {
    background: #1c2940;
    border: 1px solid #394966;
    border-radius: 12px;
    padding: 12px;
    margin-bottom: 12px;
}
.footer {
    text-align: center;
    color: #77869e;
    margin-top: 50px;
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


def init_db():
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
    return hmac.compare_digest(
        hash_pin(pin, salt),
        stored_hash
    )


# =====================================
# 대진표 생성
# =====================================

def make_bracket(names):
    size = 2 ** ceil(log2(len(names)))
    total_rounds = int(log2(size))

    rounds = []

    first_round = []

    for i in range(0, size, 2):
        a = names[i] if i < len(names) else None
        b = names[i+1] if i+1 < len(names) else None

        winner = a if a and not b else (
            b if b and not a else None
        )

        first_round.append({
            "a": a,
            "b": b,
            "winner": winner
        })

    rounds.append(first_round)

    for r in range(1, total_rounds):
        count = size // (2 ** (r+1))

        rounds.append([
            {"a": None, "b": None, "winner": None}
            for _ in range(count)
        ])

    update_bracket(rounds)

    return rounds


def update_bracket(rounds):
    for r in range(1, len(rounds)):
        previous = rounds[r-1]

        for i, match in enumerate(rounds[r]):
            a = previous[i*2]["winner"]
            b = previous[i*2+1]["winner"]

            match["a"] = a
            match["b"] = b

            if a and not b:
                match["winner"] = a
            elif b and not a:
                match["winner"] = b
            elif not a and not b:
                match["winner"] = None
            elif match["winner"] not in (a, b):
                match["winner"] = None


# =====================================
# 데이터 저장
# =====================================

def create_tournament(title, names):
    tournament_id = uuid.uuid4().hex[:12]
    pin = str(secrets.randbelow(90000000) + 10000000)

    salt = secrets.token_hex(16)
    pin_hash = hash_pin(pin, salt)

    now = datetime.now().isoformat()

    rounds = make_bracket(names)

    with connect() as con:
        con.execute("""
        INSERT INTO tournaments
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            tournament_id,
            title,
            json.dumps(names, ensure_ascii=False),
            json.dumps(rounds, ensure_ascii=False),
            salt,
            pin_hash,
            now,
            now
        ))
        con.commit()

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


def save_rounds(tid, rounds):
    with connect() as con:
        con.execute("""
        UPDATE tournaments
        SET rounds=?, updated_at=?
        WHERE id=?
        """, (
            json.dumps(rounds, ensure_ascii=False),
            datetime.now().isoformat(),
            tid
        ))
        con.commit()


# =====================================
# 대진표 승자 처리
# =====================================

def select_winner(tid, rounds, r, i, player):
    match = rounds[r][i]

    if not match["a"] or not match["b"]:
        return

    match["winner"] = player

    update_bracket(rounds)
    save_rounds(tid, rounds)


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
    '<div class="subtitle">CREATE · COMPETE · CHAMPION</div>',
    unsafe_allow_html=True
)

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

        rounds = json.loads(row["rounds"])
        participants = json.loads(row["participants"])

        st.button(
            "← 전체 대회 목록",
            on_click=lambda: st.query_params.clear()
        )

        st.title("🏆 " + row["title"])

        c1, c2, c3 = st.columns(3)

        c1.metric("참가자", f"{len(participants)}명")
        c2.metric("라운드", f"{len(rounds)}개")

        champion = rounds[-1][0]["winner"]
        c3.metric("우승자", champion or "진행 중")

        st.divider()

        # 수정 권한 확인
        can_edit = tid in st.session_state.edit_ids

        if not can_edit:
            with st.expander("🔐 대회 관리자 로그인"):
                with st.form("pin_form"):
                    pin_input = st.text_input(
                        "대회 수정 PIN",
                        type="password"
                    )
                    submitted = st.form_submit_button("로그인")

                    if submitted:
                        if verify_pin(
                            pin_input,
                            row["pin_salt"],
                            row["pin_hash"]
                        ):
                            st.session_state.edit_ids.add(tid)
                            st.success("관리자 인증 성공!")
                            st.rerun()
                        else:
                            st.error("PIN이 올바르지 않습니다.")

        else:
            st.success("관리자 모드")

        # 대진표 표시
        st.subheader("⚔️ 경기 대진표")

        labels = {
            1: "결승",
            2: "준결승",
            3: "8강",
            4: "16강",
            5: "32강",
            6: "64강",
            7: "128강"
        }

        columns = st.columns(len(rounds))

        for r, col in enumerate(columns):

            round_num = len(rounds) - r
            label = labels.get(round_num, f"{r+1}라운드")

            with col:

                st.markdown(f"### {label}")

                for i, match in enumerate(rounds[r]):

                    with st.container(border=True):

                        st.caption(f"경기 {i+1}")

                        a = match["a"]
                        b = match["b"]
                        winner = match["winner"]

                        if not a and not b:
                            st.caption("대기 중")

                        elif a and not b:
                            st.success(f"🏆 {a}")
                            st.caption("부전승")

                        elif b and not a:
                            st.success(f"🏆 {b}")
                            st.caption("부전승")

                        else:
                            if can_edit:

                                if st.button(
                                    ("🏆 " if winner == a else "") + a,
                                    key=f"{tid}_{r}_{i}_a",
                                    use_container_width=True
                                ):
                                    select_winner(
                                        tid, rounds, r, i, a
                                    )
                                    st.rerun()

                                if st.button(
                                    ("🏆 " if winner == b else "") + b,
                                    key=f"{tid}_{r}_{i}_b",
                                    use_container_width=True
                                ):
                                    select_winner(
                                        tid, rounds, r, i, b
                                    )
                                    st.rerun()

                            else:
                                st.markdown(
                                    f"**{'🏆 ' if winner == a else ''}{a}**"
                                )
                                st.markdown(
                                    f"**{'🏆 ' if winner == b else ''}{b}**"
                                )

        if champion:
            st.balloons()
            st.success(f"🎉 최종 우승자: {champion}")

        st.divider()
        st.subheader("🔗 공유")

        st.code(f"?id={tid}")

        st.caption(
            "현재 브라우저 주소를 복사하면 다른 사람도 대진표를 볼 수 있습니다."
        )

# =====================================
# 메인 페이지
# =====================================

else:

    st.subheader("✨ 새로운 대회 만들기")

    with st.form("create_form"):

        title = st.text_input(
            "대회 이름",
            placeholder="예: 2026 학교 축구 대회"
        )

        names_text = st.text_area(
            "참가자 이름",
            placeholder="김철수\n이영희\n박민수\n최지우",
            height=220
        )

        st.caption("한 줄에 한 명씩 입력해주세요. 최대 128명.")

        submitted = st.form_submit_button(
            "🏆 대진표 생성하기",
            use_container_width=True
        )

        if submitted:

            names = [
                n.strip()
                for n in names_text.splitlines()
                if n.strip()
            ]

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
                new_id, new_pin = create_tournament(
                    title.strip(),
                    names
                )

                st.session_state.edit_ids.add(new_id)
                st.session_state.new_pin = new_pin

                st.query_params["id"] = new_id
                st.rerun()

    if "new_pin" in st.session_state:
        st.warning(
            "⚠️ 이 PIN은 대회 수정 권한을 위한 번호입니다. "
            "안전한 곳에 따로 보관하세요."
        )
        st.code(st.session_state.new_pin)
        st.caption("PIN을 잊으면 기존 대회를 수정할 수 없습니다.")

        if st.button("PIN 확인 완료"):
            del st.session_state.new_pin
            st.rerun()

    # 전체 대회 목록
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

            if c3.button(
                "대회 보기",
                key=f"open_{item['id']}"
            ):
                st.query_params["id"] = item["id"]
                st.rerun()

st.markdown(
    '<div class="footer">TOURNAMENT ARENA · 2026</div>',
    unsafe_allow_html=True
)
