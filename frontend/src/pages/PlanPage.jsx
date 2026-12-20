import React from "react";
import FloorPlan, { warmthColour } from "../FloorPlan.jsx";
import { AGE_LABEL, Card, Empty, Icon, Legend, SIDE_LABEL } from "../components.jsx";

// ---------------------------------------------------------------------------
// Floor plan: the hall on the left, details of the selected table on the right.
// ---------------------------------------------------------------------------
export default function PlanPage({
  hall, plan, guests, guestsById, warmthGrid, useWarmth, moved, selectedTable, setSelectedTable,
  focusGuest, onSeat, busy, onPickGuest,
}) {
  const ok = !!plan;
  const selTable = hall.tables.find((t) => t.id === selectedTable);

  return (
    <div className="split">
      <Card className="grow plan-card"
            title={hall.name}
            action={<span className="muted small">Mandap at the top, main gate at the bottom</span>}>
        {!ok && !busy && (
          <div className="callout">
            <Icon name="info" />
            <span>Nobody is seated yet. The plan below shows the empty hall and its warm and cold spots.</span>
            <button className="btn primary sm" onClick={onSeat}>Seat everyone</button>
          </div>
        )}
        <div className="plan-canvas">
          <FloorPlan hall={hall} plan={ok ? plan : null} guestsById={guestsById} warmthGrid={warmthGrid}
                     showWarmth={useWarmth} moved={moved} selectedTable={selectedTable}
                     onSelectTable={setSelectedTable} focusGuest={focusGuest} />
          {busy && (
            <div className="plan-overlay" role="status">
              <span className="spinner lg" />
              <strong>Seating {guests.length} guests…</strong>
              <span className="muted small">This takes about 8 seconds.</span>
            </div>
          )}
        </div>
        <Legend showWarmth={useWarmth} />
      </Card>

      <aside className="side-col">
        <Card title={selTable ? `Table ${selTable.id}` : "Table details"}
              action={selTable && <button className="icon-btn" onClick={() => setSelectedTable(null)} aria-label="Close table details"><Icon name="x" size={16} /></button>}>
          {!selTable ? (
            <Empty icon="plan" title="Select a table">Click any table on the plan to see who sits there.</Empty>
          ) : (
            <TableDetails table={selTable} plan={ok ? plan : null} guestsById={guestsById} moved={moved} onPickGuest={onPickGuest} />
          )}
        </Card>
        {ok && <PlanSummary plan={plan} />}
        {ok && !!plan.robustness?.length && <RobustnessCard plan={plan} />}
      </aside>
    </div>
  );
}

function TableDetails({ table, plan, guestsById, moved, onPickGuest }) {
  const ids = plan?.tables[table.id] || [];
  const warmth = plan?.table_warmth[table.id];
  const fill = Math.round((100 * ids.length) / table.capacity);
  return (
    <div className="table-details">
      <div className="chips">
        <span className={`side side-${table.zone}`}>{SIDE_LABEL[table.zone]}</span>
        {table.accessible && <span className="tag">Wheelchair accessible</span>}
        {warmth != null && (
          <span className="tag">
            <span className="swatch" style={{ background: warmthColour(warmth) }} />
            Warmth {warmth.toFixed(2)}
          </span>
        )}
      </div>
      <div className="meter-row">
        <span className="small">{ids.length} of {table.capacity} seats filled</span>
        <div className="meter"><i style={{ width: `${fill}%` }} /></div>
      </div>
      {!plan ? (
        <p className="muted small">Seat everyone to see who sits here.</p>
      ) : !ids.length ? (
        <p className="muted small">Nobody sits at this table.</p>
      ) : (
        <ul className="list guests-at">
          {ids.map((gid) => {
            const g = guestsById[gid];
            return (
              <li key={gid} className={moved.has(gid) ? "was-moved" : ""}>
                <button className="guest-link" onClick={() => onPickGuest(gid)} title="See why this guest sits here">
                  <span className={`age-dot seat-${g?.age_group}`} />
                  <span className="name">{g?.name}</span>
                </button>
                <span className="muted small">
                  {[g?.relation, AGE_LABEL[g?.age_group]].filter(Boolean).join(", ")}{g?.wheelchair ? ", wheelchair" : ""}
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

// How the plan holds up if things go wrong: one row per scenario (each heater
// failing, a colder late night). Computed by the backend without the solver model.
function RobustnessCard({ plan }) {
  const proof = plan.stats.robust;
  const worst = Math.max(...plan.robustness.map((r) => r.elders_cold));
  return (
    <Card title="If something goes wrong"
          action={<span className={`tag ${proof ? "tag-ok" : "tag-gold"}`}>{proof ? "Heater-proof" : "Normal plan"}</span>}>
      <p className="muted small">Elders and seniors on a cold table in each case:</p>
      <ul className="list scenario-list">
        {plan.robustness.map((r) => (
          <li key={r.scenario}>
            <span>{r.label}</span>
            <strong className={r.elders_cold ? "bad-num" : "ok-num"}>{r.elders_cold}</strong>
          </li>
        ))}
      </ul>
      {!proof && worst > 0 && (
        <p className="muted small">Turn on <strong>Heater-proof</strong> and re-seat to keep every elder warm in all of these.</p>
      )}
    </Card>
  );
}

function PlanSummary({ plan }) {
  const s = plan.stats;
  const met = plan.rule_reports.filter((r) => r.satisfied).length;
  return (
    <Card title="Plan summary">
      <dl className="kv">
        <div><dt>Rules met</dt><dd>{met}/{plan.rule_reports.length}</dd></div>
        <div><dt>Elders on cold tables</dt><dd>{s.elders_on_cold_tables}</dd></div>
        <div><dt>Tables used</dt><dd>{s.tables_used}</dd></div>
        <div><dt>Seats filled</dt><dd>{s.seats_filled_pct}%</dd></div>
        <div><dt>Solved in</dt><dd>{plan.solve_time_s}s</dd></div>
        {plan.version && <div><dt>Saved version</dt><dd>v{plan.version}</dd></div>}
      </dl>
    </Card>
  );
}
