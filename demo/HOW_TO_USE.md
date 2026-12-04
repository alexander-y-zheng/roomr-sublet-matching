# How to use the demo

A step-by-step guide for teammates who haven't run the app yet. It covers one-time setup, a
tour of the four windows, a full practice run, and what to do when something goes wrong.

On stage, use the one-page [RUNBOOK.md](RUNBOOK.md): it has the exact clicks and the lines to say.

---

## What this is

A working prototype of the sublet platform, run locally on one laptop. Everything you click
really happens: matches, approvals, holds, payments and notifications are saved and show up in the
other windows. A trained model ranks the decks. But the people, the checks and the money are
simulated:

| Real | Simulated |
|---|---|
| Room facts from 200 real Boston listings (no addresses, links or post text) | Every person: students, roommates and landlords are generated |
| The matching model, trained and evaluated (see the Model card tab) | School-email check: any address ending in `.edu` passes |
| The full flow: like → match → chat → roommates → landlord → sign → pay → move-in → move-out | Landlord account check (a switch per landlord) |
| Fraud rules: low-price and off-platform-payment flags, the staff review | Payments: database records, no money moves |
| Every action is logged; the dashboard counts from that log | Notifications: shown in the app, no email or SMS |

There's no login. Each window picks its role from the web address and a person from a dropdown.

---

## 1. One-time setup (about 15 minutes)

You need Windows, Python 3.11 or newer (3.13 is what we use), and the repo cloned.

1. **Get the listings snapshot from the data teammate.** It is not in git, because the repo is
   public and the file holds scraped data. Put it here:

   ```
   demo\data_frozen\listings_2026-12-01.csv
   ```

   Check it's the right file. The hash must match the one in `demo\data_frozen\FROZEN.md`:

   ```
   certutil -hashfile demo\data_frozen\listings_2026-12-01.csv SHA256
   ```

2. **Install** (from the repo folder, in a terminal):

   ```
   cd demo
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```

3. **Generate the synthetic training data.** It isn't in git either, but the trained models
   are. The generator uses a fixed seed, so you get the same data the models were trained on.

   ```
   python -m ml.generate_training_data
   ```

4. **Check everything works:**

   ```
   pytest -q
   ```

   Expect about 590 passed and 3 xfailed. The xfails are 3 known answer sets with a weaker
   contrast pair, and they're accepted.

---

## 2. Start the app (every time)

```
cd demo
.venv\Scripts\activate
python -m seed.reset --scenario LIVE
streamlit run app.py
```

Leave that terminal open. Then open **four separate browser windows**, not tabs: a browser stops
refreshing tabs it isn't showing.

| Window | Address | Who you are |
|---|---|---|
| Sublessor | http://localhost:8501/?role=sublessor | the Northeastern student leaving for co-op, and their roommates |
| Subletter | http://localhost:8501/?role=subletter | the student looking for a room |
| Landlord | http://localhost:8501/?role=landlord | the property manager |
| Admin | http://localhost:8501/?role=admin | us: Demo Control, staff review, dashboard, model card |

Open the **Admin window first** and wait until it has drawn: the first window after
`streamlit run` takes about 20 seconds, because it loads the models for the whole server. The
others then open in a second or two. Put the first three side by side and keep Admin in its own
window. Do all this before the audience arrives.

A window shows a blank page? Press F5. It comes back in the same state, because everything lives
in the database.

In each window, check the **top bar**: it should say **Scenario: LIVE**, **Demo clock: Tue Dec
08, 2026 09:00** and **Ranked by: hybrid model**.

To stop the app, press `Ctrl+C` in the terminal.

---

## 3. A tour of the four windows

Every window has an **Acting as** dropdown in the left sidebar (click `»` if it's hidden). It
picks which person you are in that role. After a scenario loads, each window switches to the
right person on its own within about 2 seconds.

### Subletter window
- **New audience profile**: the form the audience fills in on stage. Every field is a fixed
  choice (name list, co-op period, budget slider, work area, six habit questions, furnished /
  private bath).
- **Swipe**: one big card at a time. It shows the match %, green **reasons**, amber
  **watch-outs**, and the commute estimate. Use **♥ Like** or **✕ Pass**. You can like a single
  detail chip or add a note, and give a pass reason or skip it.
  - The counter "Learning from your swipes: n" and the bar show how much the deck now relies on
    your swipe history.
  - After about 8 swipes, cards start saying "Because you liked the room in …".
- **Likes you**: sublessors who liked this profile.
- **Matches**: chat, the deal's status timeline, **Sign**, **Pay first month + deposit
  (simulated)**, **Confirm move-in**.
- **My request**: dates, budget, work area, needs.

### Sublessor window
- **Swipe subletters**: the same card style, ranking subletters for this room. In the live
  demo, a pinned **Audience profile** card at the top shows how well the audience fits this
  room, and its rank.
- Sidebar buttons **View as strong match (A)** / **View as weak match (B)** switch between the
  two rooms the admin picked.
- **Likes you** → **Review** a subletter. **Matches** → chat, **Propose sublet**, an
  **Approve**/**Reject** button per roommate, **Sign**, and **Room checked** at move-out.
- **My listing**: the listing's status (pending, live, blocked, rejected…), or the form to
  create one.

### Landlord window
- An account badge (verified or not).
- **Approval queue**: new **listings** and **subletters for a unit**. **Approve**, or pick a
  reason and **Reject**.
- **Your units**: each unit and its current deal.

### Admin window
- **Demo Control**:
  - **Scenario**: pick a preset → **Load scenario** → **Yes, erase and load**. This wipes
    the demo database.
  - **Live controls**: **Pick contrast pair** and **Show ranking before/after swipes**.
  - **Demo clock**: **+1 day**, **+72 hours**, **Jump to move-in**, **Jump to move-out**.
  - **Switches**: ranking mode (hybrid / content / rules), and force the student check to fail.
  - **Add listing**: the F10 helper.
- **Staff review**: flagged listings, chat messages and notes → **Clear** or **Confirm fraud**.
- **Dashboard**: the funnel and drop-off reasons, counted only from the event log.
- **Model card**: training data, the comparison table, the learning curve, top factors.

---

## 4. Practice run: the live demo, step by step

Load **LIVE** first (it is already loaded if you just ran the reset command).

**Part 1: the landlord opens the market**
1. **Landlord** window (Northline Properties): four listings are waiting.
2. Click **Approve** on Ava, Ben and Carmen.
3. On Dev's listing (it notes "Lease requires owner consent"), pick **Lease doesn't allow
   subletting** and click **Reject**. That room never appears in any deck.

**Part 2: the audience becomes a subletter**

4. **Subletter** window, New audience profile: fill in the form. For practice, click **Fill
   demo values**. On stage, enter the audience's answers instead.
5. Click **Use a non-school email (shows the failed check)**, then **Create profile**. You'll
   see the failed check and "2 tries left".
6. Click **Check my school email**: it passes and the deck appears.

**Part 3: swiping and learning**

7. Point at the top card: the match %, the reasons, the watch-outs, "Ranked by: hybrid model".
8. Swipe about 8 times (the audience calls Like or Pass). Watch the counter and the bar grow.
   - If the top card doesn't say "Because you liked the room in …" yet, keep going or look one
     or two cards down.
9. **Admin** → **Show ranking before/after swipes**. The same rooms are ranked at 0 swipes and
   now, and the arrows show what the swipes changed.

**Part 4: a strong fit and a weak fit**

10. **Admin** → **Pick contrast pair**. You'll see "A: {name}, x% · B: {name}, y%". The
    sublessor and landlord windows switch to room A's people within about 2 seconds.
11. **Sublessor** window: the pinned Audience profile card shows a high % and a top rank.
12. Sidebar → **View as weak match (B)**: a low % and a low rank, with watch-outs. B's own deck
    shows other subletters who fit B better.

**Part 5: the deal**

13. Sidebar → **View as strong match (A)** → **Swipe on this profile** → **♥ Like**.
    - If the audience had liked A's room: "It's a match!" in both windows.
    - If not: **Subletter** → **Likes you** → **Review** → **♥ Like**.
14. Send a chat message from each side.
15. **Sublessor** → **Matches** → **Propose sublet**, then **Approve** for each roommate.
16. **Landlord** window: the audience profile appears as a "Subletter for unit". Click
    **Approve**. The room goes on hold.
17. **Sign** in the sublessor window, **Sign** in the subletter window, then **Pay first month +
    deposit (simulated)**. The payment shows **Held**.

**Part 6: the proof**

18. **Admin** → **Model card** tab, then **Dashboard** tab: the dashboard counted this run.

**Backup:** if anything goes wrong before step 10, load **LIVE_BACKUP** from the admin window.
It starts right after step 10, with the profile "Quinn", 8 swipes made and the pair already
picked. Continue from step 11.

**To finish a deal** (not part of the live demo, but good practice):
1. **Admin** → **Jump to move-in**.
2. **Subletter** → **Confirm move-in**.
3. **Admin** → **Jump to move-out**.
4. **Sublessor** → **Room checked**.
5. Both answer the "Did it work out?" question.

---

## 5. Practice the failure scenarios

Load each one from **Admin** → Scenario. Each preset sets up the windows for you. The exact
clicks are in [RUNBOOK.md](RUNBOOK.md).

| Preset | What it shows |
|---|---|
| `MAIN` | The scripted happy path with the named cast (Maya and Leo), sign-up to move-out |
| `AFTER_MATCH` | Maya and Leo already matched, to jump ahead |
| `F1_STUDENT_FAIL` | A non-school email fails; the third failure locks the account |
| `F2_LANDLORD_REJECTS_LISTING` | The landlord rejects a listing with a reason |
| `F3_LANDLORD_TIMEOUT` | The landlord never answers: +72 hours → reminder at 48 h, deal cancelled at 72 h |
| `F4_SCAM_LISTING` | A $650 Back Bay studio asking for Zelle: flagged, hidden, fraud confirmed by staff |
| `F5_SCAM_MESSAGE` | A scam chat message: the subletter sees a warning banner |
| `F6_UNVERIFIED_LANDLORD` | A listing under an unverified landlord can't go live |
| `F7_ROOMMATE_REJECTS` | A roommate says no: the match is cancelled and the room goes live again |
| `F8_DOUBLE_BOOKING` | A room on hold can't be proposed to someone else; a subletter can't hold two rooms |
| `F9_ONE_SIDED` | A pass after a one-sided like: no match, and the liker never sees a rejection |
| `F10_NO_MATCHES` | A $700 budget finds nothing → Join waitlist → Admin **Add listing** → an alert |
| `F11_MODEL_OFF` | Switch ranking to rules: the deck still works, labeled "rules (model unavailable)" |

---

## 6. Tips and troubleshooting

- **Wait a second after Fill demo values** before you click the next button: the values land on
  the next redraw.
- **Load presets only from the Admin window.** The other windows follow on their own.
- **A window doesn't update:** click inside it or reload the page. Everything shared is in the
  database; a reload only loses half-filled forms in that window.
- **A red or amber message:** read it out. Every refusal says what happened and what to do next.
- **A warning under the contrast pair:** a few answer sets have no 30-point gap. Use the pair
  anyway, or load `LIVE_BACKUP`.
- **The app crashed:** in the terminal, `Ctrl+C`, then
  `python -m seed.reset --scenario LIVE_BACKUP` and `streamlit run app.py`, and reopen the windows.
- **Don't edit code while the app runs.** It can crash the page; restart the app if you did.

**Answers to likely questions:**
- *Does the model get better as you swipe?* The deck re-orders and gives "Because you
  liked…" reasons. On our synthetic data, ranking quality after 10 swipes was within noise of
  the model without swipe history, and the model card says so. Don't claim it improves.
- *Are these real people?* No. Every person is generated and labeled "Synthetic". Rooms
  built from real listings are labeled "Synthetic · real room facts".
- *Why some synthetic rooms?* 20 were added to fill gaps in the real listings (cheap fall rooms
  were scarce), so every possible answer on the form still has rooms to show.
