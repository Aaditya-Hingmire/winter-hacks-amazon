import React, { useMemo, useState } from "react";
import { api } from "./api.js";

export const RULE_LABEL = {
  apart: "Keep apart",
  together: "Sit together",
  warm_seat: "Warm seat",
  near_stage: "Near the mandap",
  pin: "Must sit at",
  avoid_table: "Never at",
};

// ---------------------------------------------------------------------------
// Rules: plain-language instructions -> agent -> confirm -> rules list
// ---------------------------------------------------------------------------
export function RulesPanel({ rules, setRules, guests, hall, guestsById, setError }) {
  const [text, setText] = useState("");
  const [pending, setPending] = useState(null);
  const [busy, setBusy] = useState(false);

  const read = async () => {
    setBusy(true);
    setError(null);
    try {
      const out = await api.parseRules(text, guests, hall);
      // Renumber so new ids never clash with existing rules.
      const start = rules.length;
      out.rules = out.rules.map((r, i) => ({ ...r, id: `R${start + i + 1}` }));
      setPending(out);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const accept = () => {
    setRules([...rules, ...pending.rules]);
    setPending(null);
    setText("");
  };

  const toggleHard = (id) => setRules(rules.map((r) => (r.id === id ? { ...r, hard: !r.hard } : r)));
  const remove = (id) => setRules(rules.filter((r) => r.id !== id));
  const who = (r) => r.guests.map((g) => guestsById[g]?.name || g).join(", ");

  return (
    <div className="panel">
      <label htmlFor="rule-text" className="field-label">Tell us in your own words</label>
      <textarea id="rule-text" rows={4} value={text} onChange={(e) => setText(e.target.value)}
                placeholder={"Mohan chacha aur Raju chacha ko alag rakhna\nKamla dadi ko heater ke paas bithana"} />
      <button className="btn" onClick={read} disabled={!text.trim() || busy}>
        {busy ? "Reading…" : "Read instructions"}
      </button>

      {pending && (
        <div className="pending">
          <p className="muted">
            {pending.rules.length} rule{pending.rules.length === 1 ? "" : "s"} found
            {pending.mode === "offline" ? " with the offline reader" : " by the AI agent"}. Check them before adding.
          </p>
          {pending.rules.map((r) => (
            <RuleRow key={r.id} r={r} who={who(r)} />
          ))}
          {pending.clarifications.map((q, i) => <p key={i} className="question">{q}</p>)}
          {pending.errors.filter(Boolean).map((q, i) => <p key={i} className="muted small">{q}</p>)}
          <div className="row">
            <button className="btn" onClick={accept} disabled={!pending.rules.length}>Add these rules</button>
            <button className="btn ghost" onClick={() => setPending(null)}>Discard</button>
          </div>
        </div>
      )}

      <h3>Current rules</h3>
      {!rules.length && <p className="muted">No family rules yet. Families always sit together, and elders get the warmer tables by default.</p>}
      <ul className="rules">
        {rules.map((r) => (
          <li key={r.id}>
            <RuleRow r={r} who={who(r)} />
            <div className="row">
              <button className="chip" onClick={() => toggleHard(r.id)} aria-pressed={r.hard}>
                {r.hard ? "Must" : "Nice to have"}
              </button>
              <button className="link" onClick={() => remove(r.id)}>Remove</button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

function RuleRow({ r, who }) {
  return (
    <div className="rule">
      <span className={`rule-type t-${r.type}`}>{RULE_LABEL[r.type]}{r.table ? ` ${r.table}` : ""}</span>
      <span className="rule-who">{who}</span>
      {r.source_text && <span className="rule-src">“{r.source_text}”</span>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Late RSVP: add a family or remove a guest, then re-seat with minimal change
// ---------------------------------------------------------------------------
export function RsvpPanel({ guests, onReseat, hasPlan, busy }) {
  const [form, setForm] = useState({ surname: "Sharma", side: "groom", adults: 3, elders: 1, kids: 1, wheelchair: false });
  const [removeQuery, setRemoveQuery] = useState("");
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  const addFamily = () => {
    const fam = `RSVP-${Date.now().toString(36)}`;
    const people = [];
    const n = (v) => Math.max(0, parseInt(v || 0, 10));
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
    <div className="panel">
      {!hasPlan && <p className="muted">Seat everyone first. Then late changes re-seat only the people who have to move.</p>}
      <fieldset disabled={!hasPlan || busy}>
        <legend>A family RSVP'd late</legend>
        <div className="grid2">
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
        <button className="btn" onClick={addFamily}>Add family and re-seat</button>
      </fieldset>

      <fieldset disabled={!hasPlan || busy}>
        <legend>Someone can't come</legend>
        <input placeholder="Search a guest by name" value={removeQuery} onChange={(e) => setRemoveQuery(e.target.value)} aria-label="Search guest to remove" />
        <ul className="matches">
          {matches.map((g) => (
            <li key={g.id}>
              <span>{g.name} <span className="muted small">{g.relation}</span></span>
              <button className="link" onClick={() => { setRemoveQuery(""); onReseat(guests.filter((x) => x.id !== g.id), `${g.name} can't come`); }}>
                Remove and re-seat
              </button>
            </li>
          ))}
        </ul>
      </fieldset>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Find a guest: where are they sitting, and why
// ---------------------------------------------------------------------------
export function FindPanel({ guests, plan, onFocus, explain }) {
  const [q, setQ] = useState("");
  const list = useMemo(() => {
    const s = q.trim().toLowerCase();
    return s.length < 2 ? [] : guests.filter((g) => `${g.name} ${g.relation}`.toLowerCase().includes(s)).slice(0, 8);
  }, [q, guests]);

  return (
    <div className="panel">
      <input placeholder="Try “Kamla” or “dadi”" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Find a guest" />
      {!plan && <p className="muted">Seat everyone first to see where each guest sits.</p>}
      <ul className="matches">
        {list.map((g) => (
          <li key={g.id}>
            <span>{g.name} <span className="muted small">{g.relation}</span></span>
            <button className="link" disabled={!plan} onClick={() => onFocus(g.id)}>
              {plan ? `Why ${plan.assignment[g.id]}?` : "Not seated"}
            </button>
          </li>
        ))}
      </ul>
      {explain && (
        <div className="why">
          {explain.reasons.map((r, i) => <p key={i} className={i === 0 ? "why-head" : ""}>{r}</p>)}
        </div>
      )}
    </div>
  );
}
