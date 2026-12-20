import React, { useMemo, useState } from "react";
import { Card, Empty, Icon } from "../components.jsx";

// ---------------------------------------------------------------------------
// Late changes: add a family or remove a guest, then re-seat with minimal change.
// The previous plan is sent as an anchor, so only guests who must move are moved.
// ---------------------------------------------------------------------------
export default function ChangesPage({ guests, onReseat, hasPlan, busy, history, onSeat }) {
  const [form, setForm] = useState({ surname: "Sharma", side: "groom", adults: 3, elders: 1, kids: 1, wheelchair: false });
  const [removeQuery, setRemoveQuery] = useState("");
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const n = (v) => Math.max(0, parseInt(v || 0, 10) || 0);
  const total = n(form.adults) + n(form.elders) + n(form.kids);

  const addFamily = () => {
    const fam = `RSVP-${Date.now().toString(36)}`;
    const people = [];
    for (let i = 0; i < n(form.elders); i++)
      people.push({ name: `${i % 2 ? "Dada" : "Dadi"} ${form.surname}`, age_group: "elder", relation: i % 2 ? "dada" : "dadi", wheelchair: form.wheelchair && i === 0 });
    for (let i = 0; i < n(form.adults); i++) people.push({ name: `Guest ${i + 1} ${form.surname}`, age_group: "adult" });
    for (let i = 0; i < n(form.kids); i++) people.push({ name: `Kid ${i + 1} ${form.surname}`, age_group: "child", relation: "kid" });
    const added = people.map((p, i) => ({ id: `${fam}-${i}`, family_id: fam, side: form.side, tags: ["late-rsvp"], relation: "", wheelchair: false, ...p }));
    onReseat([...guests, ...added], `${form.surname} family (+${added.length}) RSVP'd late`);
  };

  const matches = useMemo(() => {
    const q = removeQuery.trim().toLowerCase();
    return q.length < 2 ? [] : guests.filter((g) => g.name.toLowerCase().includes(q)).slice(0, 6);
  }, [removeQuery, guests]);

  return (
    <div className="stack">
      {!hasPlan && (
        <div className="callout">
          <Icon name="info" />
          <span>Seat everyone first. After that, late changes re-seat only the people who have to move.</span>
          <button className="btn primary sm" onClick={onSeat} disabled={busy}>Seat everyone</button>
        </div>
      )}

      <div className="grid-2">
        <Card title="A family RSVP'd late">
          <fieldset disabled={!hasPlan || busy}>
            <div className="form-grid">
              <label>Surname<input value={form.surname} onChange={set("surname")} /></label>
              <label>Side
                <select value={form.side} onChange={set("side")}>
                  <option value="bride">Bride's side</option>
                  <option value="groom">Groom's side</option>
                </select>
              </label>
              <label>Adults<input type="number" min="0" max="20" value={form.adults} onChange={set("adults")} /></label>
              <label>Elders<input type="number" min="0" max="4" value={form.elders} onChange={set("elders")} /></label>
              <label>Kids<input type="number" min="0" max="10" value={form.kids} onChange={set("kids")} /></label>
              <label className="check"><input type="checkbox" checked={form.wheelchair} onChange={set("wheelchair")} />An elder uses a wheelchair</label>
            </div>
            <div className="row between">
              <span className="muted small">{total} guest{total === 1 ? "" : "s"} will be added</span>
              <button className="btn primary" onClick={addFamily} disabled={!total || !form.surname.trim()}>
                {busy ? <><span className="spinner" />Re-seating…</> : "Add family and re-seat"}
              </button>
            </div>
          </fieldset>
        </Card>

        <Card title="Someone can't come">
          <fieldset disabled={!hasPlan || busy}>
            <div className="search">
              <Icon name="search" size={16} />
              <input placeholder="Search a guest by name" value={removeQuery} onChange={(e) => setRemoveQuery(e.target.value)}
                     aria-label="Search guest to remove" />
            </div>
            {removeQuery.trim().length >= 2 && !matches.length && <p className="muted small">No guest matches “{removeQuery}”.</p>}
            <ul className="list">
              {matches.map((g) => (
                <li key={g.id}>
                  <span>{g.name} <span className="muted small">{g.relation}</span></span>
                  <button className="btn ghost sm" onClick={() => { setRemoveQuery(""); onReseat(guests.filter((x) => x.id !== g.id), `${g.name} can't come`); }}>
                    Remove and re-seat
                  </button>
                </li>
              ))}
            </ul>
          </fieldset>
        </Card>
      </div>

      <Card title="Change history">
        {!history.length ? (
          <Empty icon="changes" title="No changes yet">Each time the plan is seated or changed, it shows up here.</Empty>
        ) : (
          <ol className="timeline">
            {[...history].reverse().map((h, i) => (
              <li key={i}>
                <span className={`tl-dot ${h.moved === 0 ? "ok" : ""}`} />
                <div>
                  <div className="tl-title">{h.message}</div>
                  <div className="muted small">
                    {h.at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                    {h.version ? ` · saved as v${h.version}` : ""}
                    {h.moved != null && ` · ${h.moved === 0 ? "nobody else moved" : `${h.moved} guest${h.moved === 1 ? "" : "s"} moved`}`}
                  </div>
                </div>
              </li>
            ))}
          </ol>
        )}
      </Card>
    </div>
  );
}
