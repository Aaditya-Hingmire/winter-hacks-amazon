import React, { useEffect, useMemo, useState } from "react";
import { AGE_LABEL, Card, Empty, Icon, SIDE_LABEL } from "../components.jsx";

const PAGE_SIZE = 25;

// ---------------------------------------------------------------------------
// Guests: the whole guest list as a searchable table, plus "why this seat?"
// for the selected guest.
// ---------------------------------------------------------------------------
export default function GuestsPage({ guests, plan, focusGuest, explain, onSelect, onShowOnPlan }) {
  const [q, setQ] = useState("");
  const [side, setSide] = useState("all");
  const [age, setAge] = useState("all");
  const [wheelchairOnly, setWheelchairOnly] = useState(false);
  const [pageNo, setPageNo] = useState(0);

  const rows = useMemo(() => {
    const s = q.trim().toLowerCase();
    return guests.filter((g) =>
      (!s || `${g.name} ${g.relation} ${g.id}`.toLowerCase().includes(s)) &&
      (side === "all" || g.side === side) &&
      (age === "all" || g.age_group === age) &&
      (!wheelchairOnly || g.wheelchair));
  }, [guests, q, side, age, wheelchairOnly]);

  // Go back to the first page whenever the filters change.
  useEffect(() => { setPageNo(0); }, [q, side, age, wheelchairOnly]);

  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const shown = rows.slice(pageNo * PAGE_SIZE, (pageNo + 1) * PAGE_SIZE);
  const selected = guests.find((g) => g.id === focusGuest);
  const family = selected ? guests.filter((g) => g.family_id === selected.family_id) : [];

  const downloadCsv = () => {
    const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const lines = [["Guest", "Relation", "Side", "Age group", "Wheelchair", "Table"].map(esc).join(",")];
    for (const g of rows)
      lines.push([g.name, g.relation, SIDE_LABEL[g.side], AGE_LABEL[g.age_group], g.wheelchair ? "Yes" : "No",
                  plan?.assignment[g.id] || ""].map(esc).join(","));
    const url = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: "seating-plan.csv" });
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="split">
      <Card title="Guest list" className="grow"
            action={<button className="btn ghost sm" onClick={downloadCsv}><Icon name="download" size={16} />Download CSV</button>}>
        <div className="toolbar">
          <div className="search grow">
            <Icon name="search" size={16} />
            <input placeholder="Search by name or relation, like “Kamla” or “dadi”" value={q}
                   onChange={(e) => setQ(e.target.value)} aria-label="Search guests" />
          </div>
          <select value={side} onChange={(e) => setSide(e.target.value)} aria-label="Filter by side">
            <option value="all">Both sides</option>
            <option value="bride">Bride's side</option>
            <option value="groom">Groom's side</option>
          </select>
          <select value={age} onChange={(e) => setAge(e.target.value)} aria-label="Filter by age group">
            <option value="all">All ages</option>
            {Object.entries(AGE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <label className="check-inline">
            <input type="checkbox" checked={wheelchairOnly} onChange={(e) => setWheelchairOnly(e.target.checked)} />
            Wheelchair users
          </label>
        </div>

        <div className="table-wrap">
          <table className="data hover">
            <thead>
              <tr><th>Guest</th><th>Relation</th><th>Side</th><th>Age group</th><th>Table</th></tr>
            </thead>
            <tbody>
              {shown.map((g) => (
                <tr key={g.id} className={focusGuest === g.id ? "selected" : ""} onClick={() => onSelect(g.id)}
                    tabIndex={0} onKeyDown={(e) => e.key === "Enter" && onSelect(g.id)}>
                  <td>
                    <span className={`age-dot seat-${g.age_group}`} />
                    <strong className="name">{g.name}</strong>
                    {g.wheelchair && <span className="tag">Wheelchair</span>}
                    {g.tags?.includes("late-rsvp") && <span className="tag tag-gold">Late RSVP</span>}
                  </td>
                  <td className="muted">{g.relation || "—"}</td>
                  <td><span className={`side side-${g.side}`}>{SIDE_LABEL[g.side]}</span></td>
                  <td>{AGE_LABEL[g.age_group]}</td>
                  <td>{plan?.assignment[g.id] ? <strong>{plan.assignment[g.id]}</strong> : <span className="muted">Not seated</span>}</td>
                </tr>
              ))}
              {!shown.length && (
                <tr><td colSpan={5} className="muted center">No guests match these filters.</td></tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="pager">
          <span className="muted small">
            Showing {rows.length ? pageNo * PAGE_SIZE + 1 : 0}–{Math.min(rows.length, (pageNo + 1) * PAGE_SIZE)} of {rows.length}
            {rows.length !== guests.length ? ` (filtered from ${guests.length})` : ""}
          </span>
          <div className="row">
            <button className="btn ghost sm" onClick={() => setPageNo(pageNo - 1)} disabled={pageNo === 0}>Previous</button>
            <span className="small">Page {pageNo + 1} of {pages}</span>
            <button className="btn ghost sm" onClick={() => setPageNo(pageNo + 1)} disabled={pageNo >= pages - 1}>Next</button>
          </div>
        </div>
      </Card>

      <aside className="side-col">
        <Card title="Guest details">
          {!selected ? (
            <Empty icon="guests" title="Select a guest">Click a row to see where they sit and why.</Empty>
          ) : (
            <div className="guest-detail">
              <div className="guest-name">{selected.name}</div>
              <div className="muted small">
                {[selected.relation, SIDE_LABEL[selected.side], AGE_LABEL[selected.age_group]].filter(Boolean).join(" · ")}
                {selected.wheelchair ? " · uses a wheelchair" : ""}
              </div>
              <dl className="kv">
                <div><dt>Table</dt><dd>{plan?.assignment[selected.id] || "Not seated"}</dd></div>
                <div><dt>Family size</dt><dd>{family.length}</dd></div>
              </dl>
              {plan ? (
                explain?.guest_id === selected.id ? (
                  <div className="why">
                    <div className="why-head">Why this seat?</div>
                    <ul>{explain.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
                  </div>
                ) : <p className="muted small"><span className="spinner" />Working out why…</p>
              ) : <p className="muted small">Seat everyone first to see where this guest sits.</p>}
              {plan?.assignment[selected.id] && (
                <button className="btn primary full" onClick={() => onShowOnPlan(selected.id)}>
                  Show on floor plan<Icon name="arrow" size={16} />
                </button>
              )}
            </div>
          )}
        </Card>
      </aside>
    </div>
  );
}
