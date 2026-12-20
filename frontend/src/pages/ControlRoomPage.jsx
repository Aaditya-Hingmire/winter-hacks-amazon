import React, { useEffect, useState } from "react";
import FloorPlan from "../FloorPlan.jsx";
import { Card, Empty, Icon, Legend } from "../components.jsx";

// ---------------------------------------------------------------------------
// Control room: for the coordinator on the wedding day.
// Type what happened in Hinglish ("heater 2 band ho gaya"), or use a quick action.
// The backend turns it into a typed event, re-seats with the fewest moves, and
// returns a move list the venue staff can follow (and paste into WhatsApp).
// ---------------------------------------------------------------------------
const EXAMPLES = [
  "heater 2 band ho gaya",
  "Mohan chacha ke saath 3 bachche aur aaye",
  "Pinky bua nahi aayegi",
  "heater 2 chalu ho gaya",
];

export default function ControlRoomPage({
  hall, plan, guestsById, warmthGrid, useWarmth, moved, eventId, busy, onLiveEvent, loadHistory, onSeat,
}) {
  const [text, setText] = useState("");
  const [result, setResult] = useState(null);
  const [heater, setHeater] = useState(hall.heaters[0]?.id || "");
  const [timeline, setTimeline] = useState([]);
  const [copied, setCopied] = useState(false);
  const [selectedTable, setSelectedTable] = useState(null);

  const refreshTimeline = (id = eventId) =>
    id && loadHistory(id).then((h) => setTimeline(h.versions || [])).catch(() => {});
  useEffect(() => { refreshTimeline(); }, [eventId, plan?.version]);

  const send = async (payload) => {
    setCopied(false);
    const res = await onLiveEvent(payload);
    if (res) {
      setResult(res);
      if (payload.text && res.status !== "NEEDS_CLARIFICATION") setText("");
    }
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(result.whatsapp);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  const selected = hall.heaters.find((h) => h.id === heater);
  const ok = result && (result.status === "OPTIMAL" || result.status === "FEASIBLE");

  if (!plan) {
    return (
      <div className="callout">
        <Icon name="info" />
        <span>Seat everyone first. On the day, tell the control room what changed and it re-seats only the people who have to move.</span>
        <button className="btn primary sm" onClick={onSeat} disabled={busy}>Seat everyone</button>
      </div>
    );
  }

  return (
    <div className="split">
      <div className="stack">
        <Card title="What just happened?">
          <label className="sr-only" htmlFor="live-text">What happened</label>
          <textarea id="live-text" rows={2} value={text} disabled={busy}
                    placeholder="Kya hua? e.g. heater 2 band ho gaya"
                    onChange={(e) => setText(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && text.trim()) { e.preventDefault(); send({ text }); } }} />
          <div className="row between">
            <div className="chips">
              {EXAMPLES.map((ex) => (
                <button key={ex} className="tag chip-btn" onClick={() => setText(ex)} disabled={busy}>{ex}</button>
              ))}
            </div>
            <button className="btn primary" onClick={() => send({ text })} disabled={busy || !text.trim()}>
              {busy ? <><span className="spinner" />Re-seating…</> : "Update the plan"}
            </button>
          </div>
          <div className="quick-actions">
            <span className="muted small">Quick action:</span>
            <select value={heater} onChange={(e) => setHeater(e.target.value)} disabled={busy} aria-label="Heater">
              {hall.heaters.map((h) => (
                <option key={h.id} value={h.id}>Heater {h.id}{h.working === false ? " (off)" : ""}</option>
              ))}
            </select>
            {selected?.working === false ? (
              <button className="btn ghost sm" disabled={busy}
                      onClick={() => send({ events: [{ type: "heater_restored", heater_id: heater }] })}>
                Working again
              </button>
            ) : (
              <button className="btn ghost sm" disabled={busy || !selected}
                      onClick={() => send({ events: [{ type: "heater_failure", heater_id: heater }] })}>
                Mark as failed
              </button>
            )}
          </div>
        </Card>

        {result && <ResultCard result={result} ok={ok} copied={copied} onCopy={copy} />}

        <Card title="Hall right now" action={<span className="muted small">Gold rings: moved in the last update</span>}>
          <div className="plan-canvas">
            <FloorPlan hall={hall} plan={plan} guestsById={guestsById} warmthGrid={warmthGrid}
                       showWarmth={useWarmth} moved={moved} selectedTable={selectedTable}
                       onSelectTable={setSelectedTable} focusGuest={null} />
          </div>
          <Legend showWarmth={useWarmth} />
        </Card>
      </div>

      <aside className="side-col">
        <Card title="Now">
          <dl className="kv">
            <div><dt>Elders on cold tables</dt><dd>{plan.stats.elders_on_cold_tables}</dd></div>
            <div><dt>Heaters working</dt><dd>{hall.heaters.filter((h) => h.working !== false).length}/{hall.heaters.length}</dd></div>
            <div><dt>Guests</dt><dd>{Object.keys(plan.assignment).length}</dd></div>
            <div><dt>Plan version</dt><dd>{plan.version ? `v${plan.version}` : "–"}</dd></div>
          </dl>
        </Card>
        <Card title="Timeline">
          {!timeline.length ? (
            <Empty icon="changes" title="Nothing yet">Every update is saved as a new plan version.</Empty>
          ) : (
            <ol className="timeline">
              {timeline.map((v) => (
                <li key={v.version}>
                  <span className={`tl-dot ${v.moved === 0 ? "ok" : ""}`} />
                  <div>
                    <div className="tl-title">{v.label}</div>
                    <div className="muted small">
                      v{v.version}
                      {v.saved_at ? ` · ${new Date(v.saved_at * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : ""}
                      {v.version > 1 && ` · ${v.moved === 0 ? "nobody moved" : `${v.moved} moved`}`}
                    </div>
                  </div>
                </li>
              ))}
            </ol>
          )}
        </Card>
      </aside>
    </div>
  );
}

function ResultCard({ result, ok, copied, onCopy }) {
  if (result.status === "NEEDS_CLARIFICATION") {
    return (
      <Card title="I need to check something">
        <ul className="list">{result.clarifications.map((q, i) => <li key={i}>{q}</li>)}</ul>
      </Card>
    );
  }
  if (!ok) {
    return (
      <div className="notice error" role="alert">
        <Icon name="alert" />
        <div className="grow">
          <p className="strong">{result.summary}: the plan cannot adapt without breaking a rule. The old plan stays.</p>
          {(result.conflicts || []).map((c, i) => <p key={i}>{c}</p>)}
        </div>
      </div>
    );
  }
  const nobody = result.moved_count === 0;
  return (
    <Card title={result.summary}
          action={<button className="btn ghost sm" onClick={onCopy}>
            <Icon name={copied ? "check" : "download"} size={15} />{copied ? "Copied" : "Copy for WhatsApp"}
          </button>}>
      <div className={`move-banner ${nobody ? "ok" : ""}`}>
        <Icon name={nobody ? "check" : "arrow"} />
        <strong>{nobody ? "No one needs to move." :
          `${result.moved_count} guest${result.moved_count === 1 ? "" : "s"} need to move.`}</strong>
        <span className="muted small">
          Elders on cold tables: {result.plan.stats.elders_on_cold_tables} · re-seated in {result.plan.solve_time_s}s
          {result.mode === "llm" ? " · understood by the AI agent" : ""}
        </span>
      </div>
      {!!result.moves.length && (
        <ol className="moves">
          {result.moves.map((m, i) => (
            <li key={i}>
              <span className="move-family">{m.family} ({m.count})</span>
              <span className="move-route">{m.from} <Icon name="arrow" size={14} /> {m.to}</span>
            </li>
          ))}
        </ol>
      )}
      {!!result.new_seats.length && (
        <ul className="list">
          {result.new_seats.map((s, i) => <li key={i}>Seat {s.family} ({s.count}) at <strong>{s.to}</strong></li>)}
        </ul>
      )}
      {!!result.clarifications?.length && (
        <p className="muted small">Also: {result.clarifications.join(" ")}</p>
      )}
    </Card>
  );
}
