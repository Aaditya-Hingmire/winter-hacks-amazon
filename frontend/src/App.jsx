import React, { useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api.js";
import { Icon } from "./components.jsx";
import OverviewPage from "./pages/OverviewPage.jsx";
import PlanPage from "./pages/PlanPage.jsx";
import RulesPage from "./pages/RulesPage.jsx";
import GuestsPage from "./pages/GuestsPage.jsx";
import ChangesPage from "./pages/ChangesPage.jsx";
import ControlRoomPage from "./pages/ControlRoomPage.jsx";

// One entry per page in the sidebar. The page id is also the URL hash (#/plan),
// so the browser's back button and bookmarks work without a router library.
const PAGES = [
  { id: "overview", label: "Overview", icon: "overview", blurb: "Where the seating plan stands, and what to do next." },
  { id: "plan", label: "Floor plan", icon: "plan", blurb: "Click a table to see who sits there and how warm it is." },
  { id: "rules", label: "Family rules", icon: "rules", blurb: "Write the family's wishes in your own words. Hinglish works." },
  { id: "guests", label: "Guests", icon: "guests", blurb: "Search the guest list and see why each guest sits where they do." },
  { id: "changes", label: "Late changes", icon: "changes", blurb: "Add a late RSVP or remove a guest. Only the people who must move are moved." },
  { id: "control", label: "Control room", icon: "flame", blurb: "On the day: say what changed. You get back who has to move." },
];

const pageFromHash = () => {
  const id = window.location.hash.replace(/^#\/?/, "");
  return PAGES.some((p) => p.id === id) ? id : "overview";
};

export default function App() {
  const [hall, setHall] = useState(null);
  const [guests, setGuests] = useState([]);
  const [rules, setRules] = useState([]);
  const [plan, setPlan] = useState(null);           // last good plan; never a failed one
  const [conflicts, setConflicts] = useState(null);  // why the last solve failed, if it did
  const [eventId, setEventId] = useState(null);
  const [warmthGrid, setWarmthGrid] = useState(null);
  const [useWarmth, setUseWarmth] = useState(true);
  const [heaterProof, setHeaterProof] = useState(true);   // N-1: elders stay warm even if a heater fails
  const [page, setPage] = useState(pageFromHash);
  const [selectedTable, setSelectedTable] = useState(null);
  const [focusGuest, setFocusGuest] = useState(null);
  const [explain, setExplain] = useState(null);
  const [change, setChange] = useState(null);       // {message, moved}: the banner after a late change
  const [history, setHistory] = useState([]);       // every seating and change, for the history card
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const contentRef = useRef(null);

  const guestsById = useMemo(() => Object.fromEntries(guests.map((g) => [g.id, g])), [guests]);
  const moved = useMemo(() => new Set(change?.moved || []), [change]);

  useEffect(() => {
    const onHash = () => setPage(pageFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  // Braces matter: scrollTo() returns a Promise in new browsers, and an effect must not return one.
  useEffect(() => { contentRef.current?.scrollTo(0, 0); }, [page]);

  const go = (id) => { window.location.hash = `/${id}`; };

  const loadSample = async () => {
    setError(null);
    try {
      // Fetch everything first and only then show the app (setHall renders it).
      // Otherwise "Seat everyone" can be clicked before the event id arrives, and
      // that plan is never saved, so the control room has nothing to update.
      const [s, ev] = await Promise.all([api.sample(), api.eventId()]);
      const grid = await api.warmth(s.hall);
      setEventId(ev.event_id);
      setWarmthGrid(grid);
      setHall(s.hall);
      setGuests(s.guests);
      setRules(s.rules);
      setPlan(null);
      setConflicts(null);
      setChange(null);
      setExplain(null);
      setFocusGuest(null);
      setSelectedTable(null);
      setHistory([]);
    } catch (e) {
      setError(`Could not reach the solver API. Is it running? (${e.message})`);
    }
  };

  useEffect(() => {
    loadSample();
  }, []);

  const runSolve = async (guestList, previousPlan, message, ruleList = rules) => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.solve({
        hall, guests: guestList, rules: ruleList, use_warmth_model: useWarmth, event_id: eventId,
        previous_plan: previousPlan || null, robust: heaterProof,
      });
      if (res.status === "OPTIMAL" || res.status === "FEASIBLE") {
        setGuests(guestList);
        setPlan(res);
        setConflicts(null);
        setExplain(null);
        setChange(previousPlan ? { message, moved: res.moved_guests } : null);
        setHistory((h) => [...h, {
          message: message || (h.length ? "Re-seated everyone from scratch" : "Seated everyone"),
          moved: previousPlan ? res.moved_guests.length : null, version: res.version, at: new Date(),
        }]);
      } else {
        // Keep the last good plan on screen and explain which rules clash.
        setConflicts(res.conflicts?.length ? res.conflicts : [`No plan found (${res.status}).`]);
      }
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const seatEveryone = () => {
    if (page !== "plan" && page !== "overview") go("plan");
    runSolve(guests, null);
  };

  const reseat = (guestList, message) => {
    // Keep rules valid if a guest was removed.
    const ids = new Set(guestList.map((g) => g.id));
    const kept = rules.map((r) => ({ ...r, guests: r.guests.filter((g) => ids.has(g)) }))
      .filter((r) => r.guests.length >= (["apart", "together"].includes(r.type) ? 2 : 1));
    setRules(kept);
    runSolve(guestList, plan.assignment, message, kept);
  };

  // Control room: send what happened; the backend applies it to the latest saved
  // version, re-seats with minimal change and returns the new hall, guests and plan.
  const liveEvent = async (payload) => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.liveEvent({ event_id: eventId, ...payload });
      if (res.status === "OPTIMAL" || res.status === "FEASIBLE") {
        setHall(res.request.hall);
        setGuests(res.request.guests);
        setRules(res.request.rules);
        setPlan({ ...res.plan, version: res.version });
        setConflicts(null);
        setExplain(null);
        setChange({ message: res.summary, moved: res.plan.moved_guests });
        setHistory((h) => [...h, { message: res.summary, moved: res.moved_count, version: res.version, at: new Date() }]);
        setWarmthGrid(await api.warmth(res.request.hall));   // a failed heater shows as a colder map
      }
      return res;
    } catch (e) {
      setError(e.message);
      return null;
    } finally {
      setBusy(false);
    }
  };

  // Select a guest: highlight their table and ask the backend why they sit there.
  const selectGuest = async (gid) => {
    setFocusGuest(gid);
    if (!plan) return;
    setSelectedTable(plan.assignment[gid]);
    try {
      setExplain(await api.explain({
        request: { hall, guests, rules, robust: heaterProof }, assignment: plan.assignment, guest_id: gid,
        table_warmth: plan.table_warmth,
      }));
    } catch (e) {
      setError(e.message);
    }
  };

  if (!hall) {
    return (
      <main className="boot">
        <div className="boot-card">
          <div className="brand dark"><span className="brand-mark">S</span><span className="brand-name">Shaadi Seating Solver</span></div>
          {error ? (
            <>
              <p className="error">{error}</p>
              <p className="muted small">Start the backend with <code>python -m uvicorn api.local_server:app --port 8000</code> in the backend folder, then try again.</p>
              <button className="btn primary" onClick={loadSample}>Try again</button>
            </>
          ) : <p className="muted"><span className="spinner" />Loading the shamiana…</p>}
        </div>
      </main>
    );
  }

  const current = PAGES.find((p) => p.id === page);
  const badges = { rules: rules.length, guests: guests.length };
  const status = busy ? { cls: "busy", text: "Seating guests…" }
    : conflicts ? { cls: "bad", text: "Rules clash" }
    : plan ? { cls: "ok", text: `Seated${plan.version ? ` · v${plan.version}` : ""}` }
    : { cls: "", text: "Not seated yet" };

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark">S</span>
          <div>
            <div className="brand-name">Shaadi Seating</div>
            <div className="brand-sub">Wedding seating planner</div>
          </div>
        </div>
        <nav className="nav" aria-label="Main">
          {PAGES.map((p) => (
            <a key={p.id} href={`#/${p.id}`} className={page === p.id ? "on" : ""} aria-current={page === p.id ? "page" : undefined}>
              <Icon name={p.icon} />
              <span>{p.label}</span>
              {badges[p.id] != null && <span className="badge">{badges[p.id]}</span>}
            </a>
          ))}
        </nav>
        <div className="sidebar-foot">
          <div className="eyebrow">Event</div>
          <div className="event-name">{hall.name}</div>
          <div className="event-meta">{guests.length} guests · {hall.tables.length} tables</div>
          <button className="btn side-btn" onClick={loadSample} disabled={busy}>
            <Icon name="reset" size={16} />Reset sample data
          </button>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <div className="page-title">
            <h1>{current.label}</h1>
            <p>{current.blurb}</p>
          </div>
          <div className="topbar-actions">
            <span className={`status ${status.cls}`}><i />{status.text}</span>
            <label className="switch" title="Give warmer tables to elders and kids, and show the heat map">
              <input type="checkbox" role="switch" checked={useWarmth} onChange={(e) => setUseWarmth(e.target.checked)} />
              <span className="track" />
              Warmth map
            </label>
            <label className="switch" title="Seat elders only at tables that stay warm even if any one heater fails, or the night gets colder">
              <input type="checkbox" role="switch" checked={heaterProof} onChange={(e) => setHeaterProof(e.target.checked)} />
              <span className="track" />
              Heater-proof
            </label>
            <button className="btn primary" onClick={seatEveryone} disabled={busy}>
              {busy ? <><span className="spinner" />Seating…</> : <><Icon name="play" size={15} />{plan ? "Re-seat from scratch" : "Seat everyone"}</>}
            </button>
          </div>
        </header>

        <div className="content" ref={contentRef}>
          {error && (
            <div className="notice error" role="alert">
              <Icon name="alert" />
              <div className="grow">{error}</div>
              <button className="icon-btn" onClick={() => setError(null)} aria-label="Dismiss"><Icon name="x" size={16} /></button>
            </div>
          )}
          {conflicts && (
            <div className="notice error" role="alert">
              <Icon name="alert" />
              <div className="grow">
                {conflicts.map((c, i) => <p key={i} className={i === 0 ? "strong" : ""}>{c}</p>)}
              </div>
              {page !== "rules" && <button className="btn ghost sm" onClick={() => go("rules")}>Review rules</button>}
              <button className="icon-btn" onClick={() => setConflicts(null)} aria-label="Dismiss"><Icon name="x" size={16} /></button>
            </div>
          )}
          {change && !conflicts && (
            <div className="notice change" role="status">
              <Icon name="check" />
              <div className="grow">
                <strong>{change.message}.</strong>{" "}
                {change.moved.length === 0 ? "Nobody else had to move." :
                  `Only ${change.moved.length} guest${change.moved.length === 1 ? "" : "s"} moved. Gold rings mark them on the floor plan.`}
              </div>
              {page !== "plan" && <button className="btn ghost sm" onClick={() => go("plan")}>View floor plan</button>}
              <button className="icon-btn" onClick={() => setChange(null)} aria-label="Dismiss"><Icon name="x" size={16} /></button>
            </div>
          )}

          {page === "overview" && (
            <OverviewPage hall={hall} guests={guests} rules={rules} plan={plan} busy={busy}
                          onSeat={seatEveryone} go={go} guestsById={guestsById} />
          )}
          {page === "plan" && (
            <PlanPage hall={hall} plan={plan} guests={guests} guestsById={guestsById} warmthGrid={warmthGrid}
                      useWarmth={useWarmth} moved={moved} selectedTable={selectedTable}
                      setSelectedTable={setSelectedTable} focusGuest={focusGuest} onSeat={seatEveryone} busy={busy}
                      onPickGuest={(gid) => { selectGuest(gid); go("guests"); }} />
          )}
          {page === "rules" && (
            <RulesPage rules={rules} setRules={setRules} guests={guests} hall={hall} guestsById={guestsById}
                       setError={setError} plan={plan} />
          )}
          {page === "guests" && (
            <GuestsPage guests={guests} plan={plan} focusGuest={focusGuest} explain={explain}
                        onSelect={selectGuest} onShowOnPlan={() => go("plan")} />
          )}
          {page === "control" && (
            <ControlRoomPage hall={hall} plan={plan} guestsById={guestsById} warmthGrid={warmthGrid}
                             useWarmth={useWarmth} moved={moved} eventId={eventId} busy={busy}
                             onLiveEvent={liveEvent} loadHistory={api.history} onSeat={seatEveryone} />
          )}
          {page === "changes" && (
            <ChangesPage guests={guests} onReseat={reseat} hasPlan={!!plan} busy={busy} history={history}
                         onSeat={seatEveryone} />
          )}
        </div>
      </div>
    </div>
  );
}
