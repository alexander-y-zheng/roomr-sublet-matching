"""The acceptance checklist (CLAUDE.md section 16), one AppTest test per item, run as a pass over
all of them, twice (step 9 checkpoint: "the whole checklist passes twice in a row").

Every item runs through the windows (tests/windows.py: the app at ?role=..., under the write
guard), loading its own preset first. Both rounds share one database file, so round 2 runs on
the state round 1 left behind, with a scenario reload before each item: a reload that missed
something would show up there. Services are called directly only to set up what an earlier
checklist line already covers through the windows (said where it happens).

    pytest tests/test_checklist.py -v     # the two passes, item by item
"""

import re

import pytest
from sqlmodel import select

from core import config, events, matching, queries, services
from core import db as db_module
from core.events import EventKind
from core.models import Match, Role, SettingKey, Swipe, User
from seed import cast, scenarios
from windows import (
    PCT,
    Window,
    _button,
    _deck_ids,
    _fresh_profile,
    _messages,
    _persona,
    _setting,
    _spotlight,
    _spotlight_chips,
    _status,
    _successes,
)

ROUNDS = (1, 2)


@pytest.fixture(scope="module")
def checklist_db(tmp_path_factory):
    return tmp_path_factory.mktemp("checklist") / "demo_checklist.db"


@pytest.fixture(autouse=True)
def _isolated_db_path(checklist_db, monkeypatch):
    """Overrides conftest's per-test file: both rounds use one database, reloaded by each item."""
    monkeypatch.setenv(config.DB_PATH_ENV, str(checklist_db))
    db_module.dispose_engine()
    yield
    db_module.dispose_engine()


def _swipes_of(user_id: int) -> list[Swipe]:
    with db_module.session_scope() as s:
        return list(s.exec(select(Swipe).where(Swipe.from_user_id == user_id).order_by(Swipe.id)))


def _audience_window(guard, *, bad_email_first: bool = False) -> tuple[Window, int]:
    """The subletter window's New audience profile form (LIVE), filled with the demo values and
    submitted; with `bad_email_first`, a non-school email first and then the school one (L2)."""
    w = Window("subletter", guard)
    if bad_email_first:
        w.click(key="aud_bad_email").click("Create profile")
        w.click("Check my school email")
    else:
        w.click(key="aud_fill").click("Create profile")
    return w, int(_setting(SettingKey.AUDIENCE_USER_ID))


def _funnel_row(w: Window, label: str) -> tuple[int, int, int]:
    """(preset setup, this run, total) of one dashboard row."""
    table = next(m for m in w.markdown("| Counts | Preset setup | This run | Total |") if f"| {label} |" in m)
    m = re.search(rf"\| {re.escape(label)} \| \w+ \| (\d+) \| (\d+) \| \*\*(\d+)\*\* \|", table)
    assert m, table
    return tuple(int(x) for x in m.groups())


# --- 16.1 Live run (LIVE) ---------------------------------------------------------------------


def item_L1(guard) -> None:
    """Landlord: four pending listings; approve three, reject the fourth with "Lease doesn't allow
    subletting"; the approved go live, the rejected one is in no deck."""
    b = scenarios.load_scenario("LIVE").build
    northline = b.users["northline"]
    w = Window("landlord", guard)
    assert _persona(w, "landlord") == queries.user_option(northline)
    queue = {i.listing.id: i.approval_id for i in queries.landlord_queue(northline)}
    assert set(queue) == {b.listings[o.key] for o in cast.OPENERS}
    assert len(w.markdown("**Listing**")) == len(cast.OPENERS)
    assert any("Lease requires owner consent" in x.value for x in w.at.warning)  # the opener's note shows
    *approved, rejected = cast.OPENERS
    for opener in approved:
        w.click(key=f"ll_ok_{queue[b.listings[opener.key]]}_{northline}")
        assert "Approved: the listing is live." in _successes(w)
    k = f"{queue[b.listings[rejected.key]]}_{northline}"
    w.at.selectbox(key=f"ll_reason_{k}").set_value(cast.OPENER_REJECT_REASON)
    w.click(key=f"ll_no_{k}")
    assert f"Rejected: {cast.OPENER_REJECT_REASON}." in _successes(w)
    assert "No requests waiting" in w.text()
    assert [_status(b.listings[o.key]) for o in approved] == ["live"] * len(approved)
    assert _status(b.listings[rejected.key]) == "rejected"
    deck = _deck_ids(_fresh_profile())  # a profile that fits the rejected room's dates and price
    assert b.listings[approved[0].key] in deck
    assert b.listings[rejected.key] not in deck


def item_L2(guard) -> None:
    """Subletter: New audience profile. A non-school email fails with "2 tries left"; the school
    email passes."""
    scenarios.load_scenario("LIVE")
    w = Window("subletter", guard)
    w.click(key="aud_bad_email").click("Create profile")
    assert any("2 tries left" in t for t in w.texts())
    assert any("not a school email" in e.value for e in w.at.error)
    w.click("Check my school email")
    assert "School email confirmed." in _successes(w)
    with db_module.session_scope() as s:
        user = s.get(User, int(_setting(SettingKey.AUDIENCE_USER_ID)))
        assert user.verification_status == "verified" and user.verify_tries == 1


def item_L3(guard) -> None:
    """Subletter: the form offers only allowed values; submitting creates the profile with
    is_audience=True."""
    scenarios.load_scenario("LIVE")
    w = Window("subletter", guard)
    at = w.at
    assert "New audience profile" in [h.value for h in at.header]
    assert at.selectbox(key="aud_name").options == list(config.AUDIENCE_NAMES)
    assert at.selectbox(key="aud_period").options == [p.label for p in config.CO_OP_PERIODS]
    budget = at.slider(key="aud_budget")
    assert (budget.min, budget.max, budget.step) == (config.BUDGET_MIN, config.BUDGET_MAX, config.BUDGET_STEP)
    assert at.selectbox(key="aud_work_area").options == list(queries.work_area_names().values())
    for q, choices in config.SUBLETTER_QUESTIONS.items():
        assert len(at.radio(key=f"aud_{q}").options) == len(choices)
    assert not any("step-free" in c.label.lower() for c in at.checkbox)  # decision B
    assert "aud_name" not in [x.key for x in at.text_input]  # the name is picked, never typed
    w.click(key="aud_fill").click("Create profile")
    with db_module.session_scope() as s:
        user = s.get(User, int(_setting(SettingKey.AUDIENCE_USER_ID)))
        assert user.is_audience and user.synthetic and user.display_name in config.AUDIENCE_NAMES


def item_L4(guard) -> None:
    """Subletter: cards with match %, 2-3 true reasons, 1-2 watch-outs, "Ranked by: hybrid model"."""
    scenarios.load_scenario("LIVE")
    w, _ = _audience_window(guard)
    assert "Ranked by: hybrid model" in [c.value for c in w.at.caption]
    assert PCT.search("".join(w.markdown('class="match-pct"')))
    chips = w.markdown('class="chip reason"')[0]
    assert 2 <= chips.count('class="chip reason"') <= 3
    assert 1 <= chips.count('class="chip watch"') <= 2


def item_L5(guard) -> None:
    """Subletter: after each swipe the counter increases, the CF weight bar grows and the remaining
    cards re-order. By swipe 8 a card shows "Because you liked the room in ..."."""
    scenarios.load_scenario("LIVE")
    w, uid = _audience_window(guard)
    seen, reordered = [], 0
    for move in cast.LIVE_BACKUP_SWIPES:
        before = [c.listing_id for c in matching.subletter_deck(uid).cards]
        w.click("♥ Like" if move == "L" else "✕ Pass")
        text = next(p.proto.text for p in w.at.get("progress"))
        seen.append((int(re.search(r"Learning from your swipes: (\d+)", text).group(1)),
                     int(re.search(r"history (\d+)%", text).group(1))))
        swiped = {s.listing_id for s in _swipes_of(uid)}
        after = [c.listing_id for c in matching.subletter_deck(uid).cards]
        reordered += [i for i in before if i not in swiped] != after
    assert [n for n, _ in seen] == list(range(1, len(cast.LIVE_BACKUP_SWIPES) + 1))
    assert all(b[1] > a[1] for a, b in zip(seen, seen[1:]))
    assert reordered >= 1
    assert any(r.feature == "cf" and r.text.startswith("Because you liked the room in")
               for c in matching.subletter_deck(uid).cards for r in c.reasons)


def item_L6(guard) -> None:
    """Admin: Show ranking before/after swipes: the top 5 at 0 swipes next to the top 5 now (the
    same rooms, with each room's move)."""
    from views import admin as admin_view
    from views import components

    scenarios.load_scenario("LIVE_BACKUP")
    audience = int(_setting(SettingKey.AUDIENCE_USER_ID))
    w = Window("admin", guard).click(key="adm_ranking")
    tables = w.markdown("| # | Room | Match |")
    assert len(tables) == 2
    assert tables[0].startswith("**At 0 swipes**")
    assert tables[1].startswith(f"**Now, after {len(cast.LIVE_BACKUP_SWIPES)} swipes**")
    ranking = matching.ranking_before_after(audience)
    for table, rows in zip(tables, (ranking.before, ranking.now)):
        assert [r.rank for r in rows] == [1, 2, 3, 4, 5]
        for r in rows:
            assert re.search(rf"\| {r.rank} \| {re.escape(components.md(r.neighborhood))}( \([AB]\))? \| "
                             rf"{r.match_pct}% \|", table), table
    for r in ranking.now:
        assert admin_view.move_text(r) in tables[1]
    deck = [c.listing_id for c in matching.subletter_deck(audience).cards]
    assert [r.listing_id for r in ranking.now] == deck[:5]
    assert {r.listing_id for r in ranking.before} <= set(deck)  # the same rooms in both columns
    swiped = {s.listing_id for s in _swipes_of(audience)}
    assert not swiped & {r.listing_id for r in ranking.before + ranking.now}
    assert ranking.left_out == len(cast.LIVE_BACKUP_SWIPES)
    assert f"{ranking.left_out} rooms already swiped are left out." in " ".join(c.value for c in w.at.caption)


def item_L7(guard) -> None:
    """Admin: Pick contrast pair returns A and B with a gap of at least 30 points and switches
    the sublessor and landlord windows to A's people."""
    scenarios.load_scenario("LIVE")
    _audience_window(guard)
    sublessor, landlord = Window("sublessor", guard), Window("landlord", guard)
    admin = Window("admin", guard).click(key="adm_pick")
    assert any(s.startswith("Contrast pair picked") for s in _successes(admin))
    summary = admin.markdown("gap ")[0]
    m = re.search(r"A: (\S+), (\d+)% · B: (\S+), (\d+)%\*\* · gap (\d+) points", summary)
    assert m, summary
    assert int(m.group(5)) >= round(100 * config.CONTRAST_MIN_GAP)
    assert not any("The gap is only" in x.value for x in admin.at.warning)
    people = queries.contrast_people()
    a_landlord = int(_setting(f"suggested_persona_{Role.LANDLORD.value}"))
    assert _persona(sublessor.run(), "sublessor") == queries.user_option(people.a_sublessor_id)
    assert _persona(landlord.run(), "landlord") == queries.user_option(a_landlord)


def item_L8(guard) -> None:
    """Sublessor as A: the audience spotlight shows a high match % and a top rank, with reasons."""
    scenarios.load_scenario("LIVE_BACKUP")
    people = queries.contrast_people()
    w = Window("sublessor", guard)
    assert _persona(w, "sublessor") == queries.user_option(people.a_sublessor_id)
    rank, of, _ = _spotlight(w)
    assert not matching.in_bottom_half(rank, of)
    assert 'class="chip reason"' in _spotlight_chips(w)


def item_L9(guard) -> None:
    """Sublessor as B: the spotlight shows a low match % and a low rank, with watch-outs; B's own
    deck top shows other subletters who fit B better."""
    scenarios.load_scenario("LIVE_BACKUP")
    people = queries.contrast_people()
    w = Window("sublessor", guard)
    _, _, a_pct = _spotlight(w)
    w.click("View as weak match (B)")
    assert _persona(w, "sublessor") == queries.user_option(people.b_sublessor_id)
    rank, of, b_pct = _spotlight(w)
    assert matching.in_bottom_half(rank, of)
    assert a_pct - b_pct >= round(100 * config.CONTRAST_MIN_GAP) - 1
    assert 'class="chip watch"' in _spotlight_chips(w)
    assert int(PCT.search(w.markdown('class="match-pct"')[1]).group(1)) > b_pct


def item_L10(guard) -> None:
    """Back as A: A likes the audience profile. A match if the audience had liked A's room,
    otherwise A shows in the subletter's Likes you and a like there makes it. Chat works both ways."""
    scenarios.load_scenario("LIVE_BACKUP")
    a_id = int(_setting(SettingKey.CONTRAST_A_LISTING))
    audience = int(_setting(SettingKey.AUDIENCE_USER_ID))
    banner = "It's a match! Chat is open in Matches."
    w, sub = Window("sublessor", guard), Window("subletter", guard)  # both open before the like, as on stage
    assert _persona(sub, "subletter") == queries.user_option(audience)
    audience_liked = any(s.listing_id == a_id and s.liked for s in _swipes_of(audience))
    w.click("View as strong match (A)")
    w.click("Swipe on this profile").click("♥ Like")
    maker, other = (w, sub) if audience_liked else (sub, w)
    if not audience_liked:
        assert "It's a match!" not in _successes(w)
        sub.run().click(key=f"likes_review_{audience}_{a_id}").click("♥ Like")
    assert "It's a match!" in _successes(maker)
    assert banner in _successes(other.run())
    w.run()
    w.at.text_input(key=next(t.key for t in w.at.text_input if t.key.startswith("chat_text_"))).set_value("Hi from A")
    w.click("Send")
    assert sub.run().markdown("Hi from A")
    sub.at.text_input(key=next(t.key for t in sub.at.text_input if t.key.startswith("chat_text_"))).set_value("Hi back")
    sub.click("Send")
    assert w.run().markdown("Hi back")


def _live_backup_match() -> tuple[queries.ContrastPeople, int, int]:
    """LIVE_BACKUP with the audience and A matched (L10 covers this through the windows)."""
    scenarios.load_scenario("LIVE_BACKUP")
    people = queries.contrast_people()
    audience = int(_setting(SettingKey.AUDIENCE_USER_ID))
    services.swipe_listing(audience, people.a_listing_id, liked=True)  # refused if already liked: fine
    made = services.swipe_subletter(people.a_sublessor_id, people.a_listing_id, audience, liked=True)
    assert made.data.get("matched"), made.message
    return people, audience, made.data["match_id"]


def item_L11(guard) -> None:
    """Sublessor A: Propose sublet; both roommates approve."""
    people, _, match_id = _live_backup_match()
    lessor = Window("sublessor", guard)
    lessor.click("Propose sublet")
    deal = next(m for m in queries.matches_for(people.a_sublessor_id) if m.id == match_id)
    assert len(deal.roommates) >= 1
    for roommate in deal.roommates:
        lessor.click(f"Approve ({roommate.name})")
    with db_module.session_scope() as s:
        assert s.get(Match, match_id).status == "landlord_pending"


def item_L12(guard) -> None:
    """Landlord (A's): approves the audience profile for the unit; the room goes on hold; agreement
    created; both sign; payment shows "Held"."""
    people, _, match_id = _live_backup_match()
    sublessor = people.a_sublessor_id
    services.propose_sublet(match_id, sublessor)  # L11 runs this through the window
    for roommate in next(m for m in queries.matches_for(sublessor) if m.id == match_id).roommates:
        services.roommate_decide(roommate.id, approve=True)
    lessor, sub, land = Window("sublessor", guard), Window("subletter", guard), Window("landlord", guard)
    land_id = int(_persona(land, "landlord").removeprefix(queries.USER_PREFIX))
    item = next(i for i in queries.landlord_queue(land_id) if i.match_id == match_id)
    assert land.markdown("**Subletter for unit**") and "@" not in land.text()  # R-PRIV-01: no email
    assert f"{item.covered_pct}% of their dates" in land.text()
    land.click(key=f"ll_ok_{item.approval_id}_{land_id}")
    assert "Approved. The room is on hold and the agreement is ready to sign." in _successes(land)
    assert _status(people.a_listing_id) == "on_hold"
    assert land.markdown("On hold for an approved subletter")
    lessor.run().click("Sign")
    sub.run().click("Sign")
    sub.click("Pay first month + deposit (simulated)")
    held = sub.markdown("**Held**")
    assert len(held) == 1 and held[0].count("**Held**") == 2  # first month and deposit
    assert lessor.run().markdown("**Held**")


def item_L13(guard) -> None:
    """Admin: the model card shows the comparison table and the learning curve; the dashboard
    counts the run."""
    scenarios.load_scenario("LIVE")
    admin = Window("admin", guard)
    assert admin.markdown("| Method | ROC AUC | Precision@5 |")
    assert len(admin.at.get("vega_lite_chart")) == 3  # the learning curve and the two top-factor charts
    assert any(x.value.startswith("At 10 swipes the hybrid is within noise") for x in admin.at.info)
    signed_up, swiped = _funnel_row(admin, "Signed up"), _funnel_row(admin, "Swiped")
    w, _ = _audience_window(guard)
    w.click("♥ Like")
    admin.run()
    assert _funnel_row(admin, "Signed up")[1:] == (signed_up[1] + 1, signed_up[2] + 1)
    assert _funnel_row(admin, "Swiped")[1:] == (swiped[1] + 1, swiped[2] + 1)


def item_L14(guard) -> None:
    """LIVE_BACKUP loads straight into the state after L7."""
    scenarios.load_scenario("LIVE")
    windows = {role: Window(role, guard) for role in ("sublessor", "subletter", "landlord")}
    admin = Window("admin", guard)
    admin.at.selectbox(key="adm_scenario").set_value("LIVE_BACKUP")
    admin.click(key="adm_load").click(key="adm_load_yes")
    assert any(s.startswith("Loaded LIVE_BACKUP in") for s in _successes(admin))
    audience = int(_setting(SettingKey.AUDIENCE_USER_ID))
    assert len(_swipes_of(audience)) == len(cast.LIVE_BACKUP_SWIPES)
    pair = queries.contrast_summary()
    assert pair is not None and pair.gap_points >= round(100 * config.CONTRAST_MIN_GAP)
    people = queries.contrast_people()
    expected = {"sublessor": queries.user_option(people.a_sublessor_id), "subletter": queries.user_option(audience),
                "landlord": queries.user_option(int(_setting(f"suggested_persona_{Role.LANDLORD.value}")))}
    for role, w in windows.items():
        assert _persona(w.run(), role) == expected[role], role


# --- 16.2 Scripted rehearsal (MAIN) and failure presets ---------------------------------------


def item_M1(guard) -> None:
    """MAIN end to end through the four windows: listing -> landlord approval -> Leo's deck with
    Maya's room as top pick -> mutual like -> chat -> roommates -> landlord approves Leo -> sign ->
    pay -> move-in -> move-out -> outcome; the dashboard updates."""
    scenarios.load_scenario("MAIN")
    maya_w, leo_w, land, admin = (Window(r, guard) for r in ("sublessor", "subletter", "landlord", "admin"))
    northline = queries.user_by_persona("northline")

    maya_w.click(key="sls_maya_fill").click("Sign up")
    maya = queries.user_by_persona("maya")
    maya_w.run().click(key=f"ls_{maya}_fill").click("Submit listing")
    listing = queries.listings_of(maya)[0].id
    item = next(i for i in queries.landlord_queue(northline) if i.kind == "listing")
    land.run().click(key=f"ll_ok_{item.approval_id}_{northline}")
    assert _status(listing) == "live"

    leo_w.click(key="su_leo_fill").click("Sign up")
    leo = queries.user_by_persona("leo")
    leo_w.run()
    assert matching.subletter_deck(leo).top_pick_id == listing
    assert leo_w.markdown("Top pick today") and leo_w.markdown(cast.listing("maya_room").neighborhood)
    leo_w.click("♥ Like")
    maya_w.run().click(key=f"likes_review_{listing}_{leo}").click("♥ Like")
    assert "It's a match!" in _successes(maya_w)
    match_id = next(m.id for m in queries.matches_for(maya))

    maya_w.run()
    maya_w.at.text_input(key=f"chat_text_{maya}_{match_id}").set_value("Hi Leo")
    maya_w.click("Send")
    leo_w.run()
    assert leo_w.markdown("Hi Leo")

    maya_w.click("Propose sublet")
    for roommate in cast.listing("maya_room").roommates:
        maya_w.click(f"Approve ({roommate})")
    item = next(i for i in queries.landlord_queue(northline) if i.match_id == match_id)
    land.run().click(key=f"ll_ok_{item.approval_id}_{northline}")
    maya_w.run().click("Sign")
    leo_w.run().click("Sign")
    leo_w.click("Pay first month + deposit (simulated)")

    admin.run().click(key="adm_move_in")
    leo_w.run().click("Confirm move-in")
    admin.run().click(key="adm_move_out")
    assert any(s.startswith("Jumped to move-out.") for s in _successes(admin))
    maya_w.run().click("Room checked")
    maya_w.click("Yes")
    leo_w.run().click("Yes")
    with db_module.session_scope() as s:
        assert s.get(Match, match_id).status == "completed"
        kinds = {e.kind for e in events.list_events(s)}
    assert {EventKind.AGREEMENT_SIGNED, EventKind.PAYMENT_HELD, EventKind.MOVED_IN, EventKind.MATCH_COMPLETED,
            EventKind.OUTCOME_RECORDED} <= kinds

    admin.run()
    assert _funnel_row(admin, "Signed")[1] == 1
    filled = next(m for m in admin.at.metric if m.label == "Listings filled before move-out")
    assert filled.value.startswith("1 of ")


def item_F1(guard) -> None:
    """Alex's email fails with "2 tries left"; locked on the third failure."""
    scenarios.load_scenario("F1_STUDENT_FAIL")
    w = Window("subletter", guard).click(key="su_alex_fill").click("Sign up")
    assert any("not a school email" in e.value for e in w.at.error)
    assert any("2 tries left" in t for t in w.texts())
    for _ in range(2):  # the driver only clicks: the retry box keeps Alex's own address
        retry = next(t for t in w.at.text_input if t.key.startswith("retry_email_"))
        assert retry.value == cast.ALEX.email
        w.click("Check my school email")
    assert any("locked" in e.value for e in w.at.error)


def item_F2(guard) -> None:
    """The landlord rejects with a reason; Maya sees it; the room is in no deck."""
    b = scenarios.load_scenario("F2_LANDLORD_REJECTS_LISTING").build
    maya, land = Window("sublessor", guard), Window("landlord", guard)
    northline = b.users["northline"]
    k = f"{queries.landlord_queue(northline)[0].approval_id}_{northline}"
    reason = config.LANDLORD_REJECT_REASONS[0]
    land.at.selectbox(key=f"ll_reason_{k}").set_value(reason)
    land.click(key=f"ll_no_{k}")
    maya.run()
    assert any(f"rejected your listing: {reason}" in e.value for e in maya.at.error)
    assert b.listings["maya_room"] not in _deck_ids(_fresh_profile())


def item_F3(guard) -> None:
    """+72 h: reminder event at 48 h, cancelled at 72 h; Maya is notified; Leo sees "This room is
    available again"."""
    from datetime import timedelta

    scenarios.load_scenario("F3_LANDLORD_TIMEOUT")
    maya, leo, land = Window("sublessor", guard), Window("subletter", guard), Window("landlord", guard)
    assert land.markdown("**Subletter for unit**")
    admin = Window("admin", guard).click(key="adm_72h")
    assert any("Fell due: 1 reminder sent, 1 request expired." in s for s in _successes(admin))
    with db_module.session_scope() as s:
        reminders = events.list_events(s, kind=EventKind.LANDLORD_REMINDER_SENT)
        cancelled = events.list_events(s, kind=EventKind.MATCH_CANCELLED)
    assert [e.at for e in reminders] == [config.DEMO_START + timedelta(hours=config.LANDLORD_REMINDER_HOURS)]
    assert [e.at for e in cancelled] == [config.DEMO_START + timedelta(hours=config.LANDLORD_TIMEOUT_HOURS)]
    assert "didn't answer within" in maya.run().text()
    assert "This room is available again" in leo.run().text()
    assert "No requests waiting" in land.run().text()


def item_F4(guard) -> None:
    """Riley's listing shows both flag reasons in the staff queue and is in no deck; Confirm fraud
    removes it."""
    b = scenarios.load_scenario("F4_SCAM_LISTING").build
    admin = Window("admin", guard)
    item = queries.staff_queue()[0]
    assert item.kind == "listing_flag" and len(item.reasons) == 2
    card = admin.markdown("**Listing** · item")[0]
    assert "below the median" in card and "Zelle" in card
    assert b.listings["riley_studio"] not in _deck_ids(b.users["leo"])
    admin.click(key=f"staff_fraud_{item.id}")
    assert "Fraud confirmed." in _successes(admin)
    assert _status(b.listings["riley_studio"]) == "removed"
    assert "Nothing to review" in admin.text()


def item_F5(guard) -> None:
    """Riley sends "Zelle me the deposit to hold it": Leo's window shows the warning banner; a
    staff item opens."""
    b = scenarios.load_scenario("F5_SCAM_MESSAGE").build
    riley, leo = Window("sublessor", guard), Window("subletter", guard)
    riley.click(key=f"chat_fill_{b.users['riley']}_{b.matches['leo:riley_room']}").click("Send")
    assert config.OFF_PLATFORM_WARNING in [x.value for x in leo.run().at.warning]
    assert cast.F5_SCAM_MESSAGE in Window("admin", guard).markdown("**Chat message** · item")[0]


def item_F6(guard) -> None:
    """Chris's listing shows "Can't go live: landlord account not verified"."""
    b = scenarios.load_scenario("F6_UNVERIFIED_LANDLORD").build
    chris = Window("sublessor", guard)
    assert "Can't go live: landlord account not verified." in [e.value for e in chris.at.error]
    land = Window("landlord", guard)
    assert _persona(land, "landlord") == queries.user_option(b.users["quick_keys"])
    assert land.markdown("Account not verified · Simulated check")
    assert land.markdown("Blocked: account not verified")


def item_F7(guard) -> None:
    """A roommate rejects: match cancelled; Leo is back in his deck; Maya's room is live for others."""
    b = scenarios.load_scenario("F7_ROOMMATE_REJECTS").build
    maya, leo = Window("sublessor", guard), Window("subletter", guard)
    roommate = cast.listing("maya_room").roommates[0]
    maya.click(f"Reject ({roommate})")
    assert f"{roommate} declined. The match is cancelled." in _successes(maya)
    assert _status(b.listings["maya_room"]) == "live"
    leo.run()
    assert "The household declined this sublet" in leo.text()
    assert leo.markdown('class="match-pct"')  # Leo is back in his deck


def item_F8(guard) -> None:
    """Jordan's proposal is refused ("This room is on hold"); Northline's approval of Leo for his
    second room is refused ("This subletter already has an active sublet")."""
    b = scenarios.load_scenario("F8_DOUBLE_BOOKING").build
    maya, northline = b.users["maya"], b.users["northline"]
    w = Window("sublessor", guard)
    w.click(key=f"propose_{b.matches['jordan:maya_room']}_{maya}")
    assert services.ON_HOLD[0] in [e.value for e in w.at.error]
    with db_module.session_scope() as s:
        assert s.get(Match, b.matches["jordan:maya_room"]).status == "matched"
    land = Window("landlord", guard)
    item = next(i for i in queries.landlord_queue(northline) if i.match_id == b.matches["leo:noor_room"])
    land.click(key=f"ll_ok_{item.approval_id}_{northline}")
    assert services.SUBLETTER_BUSY[0] in [e.value for e in land.at.error]
    with db_module.session_scope() as s:
        assert s.get(Match, b.matches["leo:noor_room"]).status == "landlord_pending"


def item_F9(guard) -> None:
    """Maya passes on Jordan: no match, no chat, Jordan sees nothing."""
    b = scenarios.load_scenario("F9_ONE_SIDED").build
    jordan, listing = b.users["jordan"], b.listings["maya_room"]
    jordan_w = Window("subletter", guard)
    w = Window("sublessor", guard).click(key=f"likes_review_{listing}_{jordan}").click("✕ Pass")
    assert not any("It's a match" in s for s in _successes(w))
    with db_module.session_scope() as s:
        assert not s.exec(select(Match)).all()
        assert not events.list_events(s, kind=EventKind.MATCH_CREATED)
    jordan_w.run()
    page = jordan_w.text()
    assert "It's a match" not in page and "No matches yet" in page
    assert "No one has liked your profile yet" in page
    assert queries.notifications(jordan) == []
    assert not [t for t in jordan_w.at.text_input if t.key.startswith("chat_text_")]


def item_F10(guard) -> None:
    """Taylor sees "No rooms match yet" with options; Join waitlist; admin Add listing -> Taylor
    gets an alert."""
    b = scenarios.load_scenario("F10_NO_MATCHES").build
    taylor = b.users["taylor"]
    w = Window("subletter", guard)
    assert "No rooms match yet." in [x.value for x in w.at.warning]
    assert w.markdown("You can: " + " · ".join(matching.NO_MATCH_STEPS))
    assert _button(w, f"waitlist_{taylor}") is not None
    w.click(key=f"waitlist_{taylor}")
    assert "You're on the waitlist." in _successes(w)
    admin = Window("admin", guard).click(key="adm_add_listing")
    assert any(s.startswith("Added Elena's West Medford room") and "Alerted 1 waitlisted subletter" in s
               for s in _successes(admin))
    assert _button(admin.run(), "adm_add_listing").proto.disabled
    w.run()
    assert any("West Medford" in t.value for t in w.at.toast) or "West Medford" in w.text()
    assert any("West Medford" in n.text for n in queries.notifications(taylor))
    assert w.run().markdown('class="match-pct"')  # the room is in Taylor's deck now


def item_F11(guard) -> None:
    """Ranking mode switched to rules: the deck re-ranks with the "rules (model unavailable)" label
    and still works."""
    scenarios.load_scenario("F11_MODEL_OFF")
    leo = Window("subletter", guard)
    assert "Ranked by: hybrid model" in [c.value for c in leo.at.caption]
    admin = Window("admin", guard)
    admin.at.radio(key="adm_mode").set_value("rules")
    admin.run()
    assert "Ranked by: rules (model unavailable)" in _successes(admin)
    leo.run()
    assert "Ranked by: rules (model unavailable)" in [c.value for c in leo.at.caption]
    assert leo.markdown('class="match-pct"')
    leo.click("♥ Like")  # still works
    assert _messages(leo)


ITEMS = {name.removeprefix("item_"): fn for name, fn in list(globals().items()) if name.startswith("item_")}
CASES = [(r, item) for r in ROUNDS for item in ITEMS]  # round 1 over every item, then round 2


def test_checklist_has_every_item():
    expected = [f"L{i}" for i in range(1, 15)] + ["M1"] + [f"F{i}" for i in range(1, 12)]
    assert list(ITEMS) == expected


@pytest.mark.parametrize(("round_", "item"), CASES, ids=[f"round{r}-{i}" for r, i in CASES])
def test_checklist(seeded, guard, round_, item):
    ITEMS[item](guard)
