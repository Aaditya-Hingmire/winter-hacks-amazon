import React, { useEffect, useMemo, useState } from "react";
import { api } from "./api.js";
import FloorPlan, { warmthColour } from "./FloorPlan.jsx";
import { FindPanel, RsvpPanel, RulesPanel } from "./Panels.jsx";

const TABS = [
  { id: "rules", label: "Family rules" },
  { id: "rsvp", label: "Late changes" },
  { id: "find", label: "Find a guest" },
];

export default function App() {
  const [hall, setHall] = useState(null);
  const [guests, setGuests] = useState([]);
  const [rules, setRules] = useState([]);
  const [plan, setPlan] = useState(null);
  const [eventId, setEventId] = useState(null);
  const [warmthGrid, setWarmthGrid] = useState(null);
  const [useWarmth, setUseWarmth] = useState(true);
  const [tab, setTab] = useState("rules");
  const [selectedTable, setSelectedTable] = useState(null);
  const [focusGuest, setFocusGuest] = useState(null);
  const [explain, setExplain] = useState(null);
  const [change, setChange] = useState(null); // {message, moved}
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const guestsById = useMemo(() => Object.fromEntries(guests.map((g) => [g.id, g])), [guests]);
  const moved = useMemo(() => new Set(change?.moved || []), [change]);

  const loadSample = async () => {
    setError(null);
    try {
      const s = await api.sample();
      setHall(s.hall);
      setGuests(s.guests);
      setRules(s.rules);
      setPlan(null);
      setChange(null);
      setExplain(null);
      setWarmthGrid(await api.warmth(s.hall));
      setEventId((await api.eventId()).event_id);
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
        previous_plan: previousPlan || null,
      });
      if (res.status === "OPTIMAL" || res.status === "FEASIBLE") {
        setGuests(guestList);
        setPlan(res);
        setChange(previousPlan ? { message, moved: res.moved_guests } : null);
      } else {
        setPlan((p) => (p ? { ...p, conflicts: res.conflicts, failed: res.status } : { ...res, failed: res.status }));
      }
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const seatEveryone = () => runSolve(guests, null);
  const reseat = (guestList, message) => {
    // Keep rules valid if a guest was removed.
    const ids = new Set(guestList.map((g) => g.id));
    const kept = rules.map((r) => ({ ...r, guests: r.guests.filter((g) => ids.has(g)) }))
      .filter((r) => r.guests.length >= (["apart", "together"].includes(r.type) ? 2 : 1));
    setRules(kept);
    runSolve(guestList, plan.assignment, message, kept);
  };

  const focus = async (gid) => {
    setFocusGuest(gid);
    setSelectedTable(plan.assignment[gid]);
    try {
      setExplain(await api.explain({
        request: { hall, guests, rules }, assignment: plan.assignment, guest_id: gid,
        table_warmth: plan.table_warmth,
      }));
    } catch (e) {
      setError(e.message);
    }
  };

  if (!hall) {
    return (
      <main className="boot">
        <h1 className="title">Shaadi Seating Solver</h1>
        {error ? <p className="error">{error}</p> : <p className="muted">Loading the shamiana…</p>}
        {error && <button className="btn" onClick={loadSample}>Try again</button>}
      </main>
    );
  }

  const conflicts = plan?.failed ? plan.conflicts : null;
  const tableGuests = selectedTable && plan ? plan.tables[selectedTable] || [] : [];
  const selTable = hall.tables.find((t) => t.id === selectedTable);

  return (
    <div className="app">
      <header className="top">
        <div>
          <h1 className="title">Shaadi Seating Solver</h1>
          <p className="subtitle">{hall.name}. {guests.length} guests, {hall.tables.length} tables.</p>
        </div>
        <div className="actions">
          <label className="toggle">
            <input type="checkbox" checked={useWarmth} onChange={(e) => setUseWarmth(e.target.checked)} />
            Warmth map
          </label>
          <button className="btn ghost" onClick={loadSample} disabled={busy}>Reset sample</button>
          <button className="btn primary" onClick={seatEveryone} disabled={busy}>
            {busy ? "Seating…" : plan ? "Re-seat from scratch" : "Seat everyone"}
          </button>
        </div>
      </header>

      {error && <p className="banner error" role="alert">{error}</p>}
      {conflicts && (
        <div className="banner error" role="alert">
          {conflicts.map((c, i) => <p key={i} className={i === 0 ? "strong" : ""}>{c}</p>)}
        </div>
      )}
      {change && !conflicts && (
        <p className="banner change" role="status">
          {change.message}. {change.moved.length === 0 ? "Nobody else had to move." :
            `Only ${change.moved.length} guest${change.moved.length === 1 ? "" : "s"} moved. Gold rings mark them on the plan.`}
        </p>
      )}

      <div className="body">
        <section className="plan-area" aria-label="Floor plan">
          <FloorPlan hall={hall} plan={plan} guestsById={guestsById} warmthGrid={warmthGrid}
                     showWarmth={useWarmth} moved={moved} selectedTable={selectedTable}
                     onSelectTable={setSelectedTable} focusGuest={focusGuest} />
          <Legend showWarmth={useWarmth} />
          {plan && !plan.failed && <Stats plan={plan} />}
          {selTable && plan && (
            <aside className="table-card" aria-label={`Guests at ${selTable.id}`}>
              <div className="row between">
                <h3>{selTable.id}</h3>
                <button className="link" onClick={() => setSelectedTable(null)}>Close</button>
              </div>
              <p className="muted small">
                {selTable.zone === "neutral" ? "Shared area" : `${selTable.zone === "bride" ? "Bride" : "Groom"}'s side`}
                {selTable.accessible ? ", wheelchair accessible" : ""}, warmth{" "}
                <span className="swatch" style={{ background: warmthColour(plan.table_warmth[selTable.id] ?? 0.5) }} />
                {(plan.table_warmth[selTable.id] ?? 0).toFixed(2)}
              </p>
              <ul>
                {tableGuests.map((gid) => {
                  const g = guestsById[gid];
                  return (
                    <li key={gid} className={moved.has(gid) ? "was-moved" : ""}>
                      <button className="link" onClick={() => { setTab("find"); focus(gid); }}>{g?.name}</button>
                      <span className="muted small"> {g?.relation}{g?.wheelchair ? ", wheelchair" : ""}</span>
                    </li>
                  );
                })}
              </ul>
            </aside>
          )}
        </section>

        <aside className="side">
          <nav className="tabs" role="tablist">
            {TABS.map((t) => (
              <button key={t.id} role="tab" aria-selected={tab === t.id} className={tab === t.id ? "on" : ""}
                      onClick={() => setTab(t.id)}>{t.label}</button>
            ))}
          </nav>
          {tab === "rules" && <RulesPanel rules={rules} setRules={setRules} guests={guests} hall={hall}
                                          guestsById={guestsById} setError={setError} />}
          {tab === "rsvp" && <RsvpPanel guests={guests} onReseat={reseat} hasPlan={!!plan && !plan.failed} busy={busy} />}
          {tab === "find" && <FindPanel guests={guests} plan={plan && !plan.failed ? plan : null} onFocus={focus} explain={explain} />}
        </aside>
      </div>
    </div>
  );
}

function Legend({ showWarmth }) {
  return (
    <div className="legend">
      <span><i className="dot seat-elder" />Elder</span>
      <span><i className="dot seat-senior" />Senior</span>
      <span><i className="dot seat-adult" />Adult</span>
      <span><i className="dot seat-child" />Child</span>
      <span><i className="sq" />Wheelchair user</span>
      <span><i className="acc" />Accessible table</span>
      <span><i className="dot ring" />Moved in last change</span>
      {showWarmth && <span className="ramp"><i />Cold to warm</span>}
    </div>
  );
}

function Stats({ plan }) {
  const s = plan.stats;
  const rulesMet = plan.rule_reports.filter((r) => r.satisfied).length;
  return (
    <dl className="stats">
      <div><dt>Rules met</dt><dd>{rulesMet}/{plan.rule_reports.length}</dd></div>
      <div><dt>Elders on cold tables</dt><dd>{s.elders_on_cold_tables}</dd></div>
      <div><dt>Tables used</dt><dd>{s.tables_used}</dd></div>
      <div><dt>Solved in</dt><dd>{plan.solve_time_s}s</dd></div>
      {plan.version && <div><dt>Saved version</dt><dd>v{plan.version}</dd></div>}
    </dl>
  );
}
