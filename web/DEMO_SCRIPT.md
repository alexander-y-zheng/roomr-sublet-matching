# Roomr demo script

One page for the drivers: the React version of `demo/RUNBOOK.md`. Every user, listing and payment
in Roomr is synthetic; the Around Boston tab shows real room facts from public posts, unverified.
The clicks below are the ones the checklist test makes (`web/client/e2e/checklist.spec.ts`, every
line twice in a row through four windows).

## Install once (needs the network)

```
cd demo
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt -r ..\web\api\requirements.txt
cd ..\web\client
npm ci
```

Also put the frozen snapshot in `demo\data_frozen\` (root `CLAUDE.md` section 6.1). Nothing after
this needs the network.

## Before you start (10 minutes ahead)

From the repo root (`roomr-sublet-matching`), in Windows PowerShell:

```
powershell -ExecutionPolicy Bypass -File web\scripts\start-demo.ps1
```

It builds the client if it changed, resets the database to `LIVE` and starts the server on port
8000 (Ctrl+C stops it). The models load once when the server starts (a few seconds), so every
window opens quickly. `-Scenario LIVE_BACKUP` starts from the backup instead; `-Check` only tests
that the server starts and stops again, on a temporary database (the demo's is not touched).

Open four browser windows:

| Window | URL | Where |
|---|---|---|
| Sublessor | http://localhost:8000/?role=sublessor | left third |
| Subletter | http://localhost:8000/?role=subletter | middle third |
| Landlord | http://localhost:8000/?role=landlord | right third |
| Admin | http://localhost:8000/?role=admin | its own tab, for the driver |

- **Check the top bar** in each window: Scenario LIVE, the clock at Tue, Dec 8, 9:00 AM, and
  "Ranked by: hybrid model".
- **Presenter zoom** (top bar) makes a window's text 25% bigger for the back row. It stays on
  through reloads.
- **Load presets only from the admin window:** Demo Control → Scenario → **Load scenario** →
  **Yes, erase and load**. The other windows follow within about a second, each on its first tab
  with the preset's person.
- **Acting as** (top bar) picks who a window is. Leave it alone: after a load or a contrast pick
  each window switches to the right person by itself.
- **The bell** (top bar) keeps the latest notifications; toasts show for 5 seconds.

## The live run (preset `LIVE`)

| Line | Window | Clicks | Say |
|---|---|---|---|
| L1 | Landlord (Northline) | **Approve** Ava (Allston), Ben (Jamaica Plain) and Carmen (Somerville). For Dev (South End), pick "Lease doesn't allow subletting", then **Reject**. | "The landlord approves every listing before it goes live, and that approval also confirms the sublessor is the current tenant. Dev's lease doesn't allow it, so it never reaches a deck." |
| L1b | Landlord | Open **How this account was verified**. | "The landlord itself is verified: deed on file, matched to city property records. A property manager shows a management agreement signed by the owner. Simulated here, offline." |
| L2 | Subletter | **Use a non-school email (shows the failed check)** → **Create profile** ("2 tries left") → **Check my school email** | "Only students get in. The check is simulated." |
| L3 | Subletter | Take the audience's answers: name, period, budget, work area, the six habits. **Create profile**. | "Every answer comes from a fixed list, so nothing personal or protected is asked." |
| L4 | Subletter | Point at the match %, the green reasons, the amber watch-outs, the chain of trust and "Ranked by: hybrid model". | "Every reason is a fact from the data, never invented. The chain shows who checked what: owner, tenant, student." |
| L5 | Subletter | The audience calls **♥ Like** or **✕ Pass** (or drag the card, or ← / →), about 8 times. If the top card has no "Because you liked the room in …" yet, keep swiping: it shows on a card the swipe history pushes up. | "The counter and the blue bar grow. Watch Up next: the order changes after every swipe. Now the deck uses your swipes: 'Because you liked the room in …'." |
| L5b | Subletter | The **Around Boston** tab. Point at the source badges, "Unverified · not on Roomr", the price check. **Ask them to join Roomr** on one. | "Most sublets today are scattered over Craigslist, six university portals, Facebook, Instagram and Reddit. We pull them into one place, merge duplicates and run the same scam check, but they're unverified, so you can't match with them. We invite them in." |
| L6 | Admin | **Show ranking before/after swipes** | "The same rooms, ranked at 0 swipes and now. The arrows are what the swipes changed." |
| L7 | Admin | **Pick contrast pair** | "A fits the audience well, B fits badly. The other windows switch to A's people." |
| L8 | Sublessor (A) | Point at the pinned **Audience profile** card: a high %, a top rank, the reasons. | |
| L9 | Sublessor | Top bar **View as weak match (B)** | "A low % and a low rank. B's own deck shows people who fit B better." |
| L10 | Sublessor | **View as strong match (A)** → **Swipe on this profile** → **♥ Like**. If there's no match yet: Subletter → **Likes you** → **Review** → **♥ Like**. Then chat both ways (**Open chat**, type, **Send**). | "A match needs both sides. Chat opens only then." |
| L11 | Sublessor | **Matches** → **Propose sublet** → **Approve** for each roommate (a pool room may have only one) | "The roommates who stay approve the subletter." |
| L12 | Landlord (A's) | **Approve** the subletter for the unit. Then Sublessor **Sign**, Subletter **Sign**, then **Pay first month + deposit (simulated)**. | "The room goes on hold. The money is held by the platform until move-in." |
| L13 | Admin | The **Model card** tab, then the **Dashboard** tab (Market coverage at the bottom) | "The hybrid ranks within noise of the content model. Swipes add reasons and re-order the deck. The dashboard counted this run, and the market card shows what we pulled in and the scams the price check caught." |

L14: if the live part runs late or fails, load **`LIVE_BACKUP`**. It starts right after L7, with
Quinn, 8 swipes and the pair already picked. Continue from L8.

## Rehearsal and failure presets (load each from the admin window)

| Preset | Clicks | Say |
|---|---|---|
| `MAIN` (M1) | Sublessor: **Fill demo values** → **Sign up** (Maya), **Fill demo values** → **Submit listing**. Landlord: **Approve**. Subletter: **Fill demo values** → **Sign up** (Leo); **♥ Like** his top pick. Sublessor: **Likes you** → **Review** (Leo) → **♥ Like** → **Open chat**. Then chat, **Propose sublet**, **Approve** Priya and Sam, landlord **Approve**, both **Sign**, Leo **Pay first month + deposit (simulated)**. Admin **Jump to move-in** → Leo **Confirm move-in**. Admin **Jump to move-out** → Maya **Room checked**. Both answer **Yes**. | |
| `F1_STUDENT_FAIL` | Alex: **Fill demo values** → **Sign up** ("2 tries left") → **Check my school email** twice (the box keeps his example.com address) → locked | "Three tries, then the account locks." |
| `F2_LANDLORD_REJECTS_LISTING` | Landlord: pick a reason → **Reject**. Maya sees the reason. | |
| `F3_LANDLORD_TIMEOUT` | Admin **+72 hours**: a reminder at 48 h, then expiry. Maya is told; Leo sees "This room is available again" under **Matches**. | |
| `F4_SCAM_LISTING` | Admin → **Staff review**: two reasons on Riley's studio → **Confirm fraud** | "Priced far below the area and asking for Zelle: it never reached a deck." |
| `F5_SCAM_MESSAGE` | Riley: **Matches** → **Fill demo values** → **Send**. Leo sees the warning banner; a staff item opens. | "Only deposits paid here are protected." |
| `F6_UNVERIFIED_LANDLORD` | Chris sees "Can't go live: landlord account not verified". Landlord (Quick Keys) shows why: its deed names another owner than the city record. | "No verified owner, no live listing." |
| `F7_ROOMMATE_REJECTS` | Maya: **Matches** → **Reject** for Priya. Leo is back in his deck. | |
| `F8_DOUBLE_BOOKING` | Maya: **Jordan · Mission Hill** → **Propose sublet** → "This room is on hold". Landlord: **Approve** Leo for Noor's room → "already has an active sublet". | |
| `F9_ONE_SIDED` | Maya: **Likes you** → **Review** (Jordan) → **✕ Pass** (twice: the reason is optional). Jordan's window shows nothing. | "A one-sided like never shows a rejection." |
| `F10_NO_MATCHES` | Taylor: "No rooms match yet" → **Join waitlist**. Admin **Add listing** → Taylor gets the alert. | |
| `F11_MODEL_OFF` | Admin → Switches → **rules (model unavailable)**. Leo's deck re-ranks under that label. | "That's the fallback: hybrid, then content, then rules." |
| `F12_LANDLORD_OWNERSHIP` | Landlord (Beacon Row): **Fill demo values** → **Submit for verification** (the old deed fails: the city record lists another owner). **Fill demo values** again → **Submit for verification** (the owner's management agreement passes; the badge turns green and Hana's listing moves to the queue). **Approve**: it's live, in Leo's deck. | "How do we know the landlord owns the apartment? A deed or the owner's management agreement, matched to city property records. A mismatch says exactly why." |

## Questions you may get

| Question | Answer |
|---|---|
| How do you know the landlord owns the place, and the sublessor lives there? | "Two checks. The landlord uploads a deed, or a management agreement signed by the owner, and we match the owner name and parcel to city property records. Then the landlord approves each listing, which confirms the sublessor is the current tenant, and the sublet can't run past their lease. In the demo the records are a fictional table and nothing goes online." |
| The market is crowded. Why would anyone list here? | "Supply is scattered over Craigslist, university portals, Facebook, Instagram, Reddit and small student sites. We pull it into one search (983 posts from Craigslist, six portals and the Internet Archive in our snapshot), merge cross-posts and run the scam check. Those posts stay unverified and can't match; we invite the posters to join. Verified two-sided matching is the product; aggregation solves the cold start." |
| Do you scrape Facebook and Instagram? | "No. Meta platforms don't allow scraping, so Facebook and Instagram would come from partnerships and from users pasting a link to their own post; Reddit through its official API. They show as Planned." |
| Are the photos the real rooms? | "No, and every photo says so: 'Illustrative photo · not this room'. They are openly licensed, credited on the Photo credits page, and never show people." |

## If something goes wrong

| What you see | Do this | Say |
|---|---|---|
| A window doesn't update | Reload it (F5). It comes back in the same state: everything lives in the database or the address bar. | "Each window gets every change pushed within a second." |
| "No scenario is loaded yet" for more than 5 seconds | Admin: load the preset again. | |
| The live profile has no good contrast pair (a warning under the pair) | Use it anyway; the warning gives the gap. Or load `LIVE_BACKUP`. | "A few answer sets have no 30-point gap; the picker says so." |
| The top bar says "rules (model unavailable)" | Carry on. Ranking falls back to rules and says so on every deck. | "That's the fallback: hybrid, then content, then rules." |
| A red box | Read it out: every refusal says what happened and what to do next. | |
| start-demo says "Roomr is already running" | Use the windows that are open, or stop the old server first (Ctrl+C in its shell, or `Stop-Process -Id <id>`: the script prints the id). Never start a second one: both would share `demo\demo.db`. The script refuses for the same reason while the Streamlit backup runs. | |
| start-demo says the port is in use by another program | Stop that program, or add `-Port 8001` and use that port in the window URLs. | |
| The server or browser crashed | Restart with `-Scenario LIVE_BACKUP` (or `-NoReset` to keep where you were) and reopen the windows. | |

## If React fails: the Streamlit backup

The Streamlit app runs the same checklist on the same Python core (no F12 upload, no Around
Boston tab, no photos). Stop the React server first if it is running (both use `demo\demo.db`).

```
cd demo
.venv\Scripts\python -m seed.reset --scenario LIVE
.venv\Scripts\python -m streamlit run app.py
```

Open the admin window first and wait until it has drawn (about 20 seconds: it loads the models),
then the windows at http://localhost:8501/?role=sublessor, `?role=subletter`, `?role=landlord` and
`?role=admin`. Follow `demo\RUNBOOK.md` from there (its labels differ slightly: the A/B buttons are
in the sidebar).
