# Demo runbook

One page for the drivers. Every user, listing and payment in the app is synthetic.

## Before you start (10 minutes ahead)

```
cd demo
.venv\Scripts\activate
python -m seed.reset --scenario LIVE
streamlit run app.py
```

**Open the admin window first and wait until it has drawn** (about 20 seconds the first time after
`streamlit run`: it loads the models once for the whole server). The other windows then open in a
second or two. Do this before the audience arrives; every restart of `streamlit run` pays it again.

Open four browser windows:

| Window | URL | Where |
|---|---|---|
| Sublessor | http://localhost:8501/?role=sublessor | left third |
| Subletter | http://localhost:8501/?role=subletter | middle third |
| Landlord | http://localhost:8501/?role=landlord | right third |
| Admin | http://localhost:8501/?role=admin | its own tab, for the driver |

- **Keep the three role windows visible.** A browser slows down background tabs, which stops the 2-second check for changes.
- **A window shows a blank page?** Press F5. It comes back in the same state, because everything lives in the database.
- **Check the top bar** in each window: it should say Scenario LIVE, the clock at Tue Dec 08, 2026 09:00, and "Ranked by: hybrid model".
- **Load presets only from the admin window:** Demo Control → Preset → **Load scenario** → **Yes, erase and load**. The other windows follow within about 2 seconds.
- **Fill demo values, then wait a second** before **Sign up** or **Submit**: the values land on the next redraw.

## The live run (preset `LIVE`)

| Line | Window | Clicks | Say |
|---|---|---|---|
| L1 | Landlord (Northline) | **Approve** Ava, Ben and Carmen. For Dev, pick "Lease doesn't allow subletting", then **Reject**. | "The landlord approves every listing before it goes live. Dev's lease doesn't allow it, so it never reaches a deck." |
| L2 | Subletter | **Use a non-school email (shows the failed check)** → **Create profile** ("2 tries left") → **Check my school email** | "Only students get in. The check is simulated." |
| L3 | Subletter | Take the audience's answers: name, period, budget, work area, the six habits. **Create profile**. | "Every answer comes from a fixed list, so nothing personal or protected is asked." |
| L4 | Subletter | Point at the match %, the green reasons, the amber watch-outs and "Ranked by: hybrid model". | "Every reason is a fact from the data, never invented." |
| L5 | Subletter | The audience calls **♥ Like** or **✕ Pass**, about 8 times. If the top card has no "Because you liked the room in …" yet, keep swiping: it shows on a card the swipe history pushes up (in our rehearsal, the third card after 8 swipes). | "The counter and the blue bar grow. Now the deck uses your swipes: 'Because you liked the room in …'." |
| L6 | Admin | **Show ranking before/after swipes** | "The same rooms, ranked at 0 swipes and now. The arrows are what the swipes changed." |
| L7 | Admin | **Pick contrast pair** | "A fits the audience well, B fits badly. The other windows switch to A's people." |
| L8 | Sublessor (A) | Point at the pinned **Audience profile** card: a high %, a top rank, the reasons. | |
| L9 | Sublessor | Sidebar **View as weak match (B)** | "A low % and a low rank. B's own deck shows people who fit B better." |
| L10 | Sublessor | **View as strong match (A)** → **Swipe on this profile** → **♥ Like**. If there's no match yet: Subletter → Likes you → **Review** → **♥ Like**. Then chat both ways. | "A match needs both sides. Chat opens only then." |
| L11 | Sublessor | Matches → **Propose sublet** → **Approve** for each roommate (a pool room may have only one) | "The roommates who stay approve the subletter." |
| L12 | Landlord (A's) | **Approve** the subletter for the unit. Then Sublessor **Sign**, Subletter **Sign**, then **Pay first month + deposit (simulated)**. | "The room goes on hold. The money is held by the platform until move-in." |
| L13 | Admin | The **Model card** tab, then the **Dashboard** tab | "The hybrid ranks within noise of the content model. Swipes add reasons and re-order the deck. The dashboard counted this run." |

L14: if the live part runs late or fails, load **`LIVE_BACKUP`**. It starts right after L7, with Quinn, 8 swipes and the pair already picked. Continue from L8.

## Rehearsal and failure presets (load each from the admin window)

| Preset | Clicks |
|---|---|
| `MAIN` (M1) | **Fill demo values** then **Sign up** (Maya, then Leo). Maya: **Fill demo values** → **Submit listing**. Northline: **Approve**. Leo: **♥ Like** his top pick. Maya: Likes you → **Review** → **♥ Like**. Then chat, propose, roommates, landlord, sign, pay. Admin **Jump to move-in** → Leo **Confirm move-in**. Admin **Jump to move-out** → Maya **Room checked**. Both answer **Yes**. |
| `F1_STUDENT_FAIL` | Alex: **Fill demo values** → **Sign up** ("2 tries left") → **Check my school email** twice (the box keeps his example.com address) → locked |
| `F2_LANDLORD_REJECTS_LISTING` | Northline: pick a reason → **Reject**. Maya sees the reason. |
| `F3_LANDLORD_TIMEOUT` | Admin **+72 hours**: a reminder at 48 h, then expiry. Maya is told; Leo sees "This room is available again". |
| `F4_SCAM_LISTING` | Admin → Staff review: two reasons on Riley's studio → **Confirm fraud** |
| `F5_SCAM_MESSAGE` | Riley: Matches → **Fill demo values** → **Send**. Leo sees the warning banner; a staff item opens. |
| `F6_UNVERIFIED_LANDLORD` | Chris sees "Can't go live: landlord account not verified". |
| `F7_ROOMMATE_REJECTS` | Maya: **Reject** for a roommate. Leo is back in his deck. |
| `F8_DOUBLE_BOOKING` | Maya: **Propose sublet** for Jordan → "This room is on hold". Northline: **Approve** Leo for Noor's room → "already has an active sublet". |
| `F9_ONE_SIDED` | Maya: Likes you → **Review** Jordan → **✕ Pass**. Jordan's window shows nothing. |
| `F10_NO_MATCHES` | Taylor: "No rooms match yet" → **Join waitlist**. Admin **Add listing** → Taylor gets the alert. |
| `F11_MODEL_OFF` | Admin → Switches → **rules**. Leo's deck re-ranks under "rules (model unavailable)". |

## If something goes wrong

| What you see | Do this | Say |
|---|---|---|
| A window doesn't update | Click anywhere in it, or reload the page (the shared state is in the database; only that window's form drafts are lost). | "Each window checks for changes every 2 seconds." |
| "No scenario is loaded yet" for more than 5 seconds | Admin: load the preset again. | |
| The live profile has no good contrast pair (a warning under the pair) | Use it anyway; the warning gives the gap. Or load `LIVE_BACKUP`. | "A few answer sets have no 30-point gap; the picker says so." |
| The models fail to load ("Models unavailable") | Carry on. Ranking falls back to rules and says so on every deck. | "That's the fallback: hybrid, then content, then rules." |
| An error box in red | Read it out: every refusal says what happened and what to do next. | |
| The app or browser crashed | `python -m seed.reset --scenario LIVE_BACKUP`, restart `streamlit run app.py`, reopen the windows. | |
