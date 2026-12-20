import React, { useMemo, useState } from "react";
import { api } from "../api.js";
import { Card, Empty, Icon } from "../components.jsx";

export const RULE_LABEL = {
  apart: "Keep apart",
  together: "Sit together",
  warm_seat: "Warm seat",
  near_stage: "Near the mandap",
  pin: "Must sit at",
  avoid_table: "Never at",
};

// Phrasings the offline reader understands, so a first-time user can try one with a click.
const EXAMPLES = [
  "Mohan chacha aur Raju chacha ko alag rakhna",
  "Kamla dadi ko heater ke paas bithana",
  "Tanya aur Mehak ko ek table pe bithana",
];

// ---------------------------------------------------------------------------
// Family rules: plain-language instructions -> agent -> user confirms -> rules table
// The user always reviews parsed rules before they are added (never trust LLM output).
// ---------------------------------------------------------------------------
export default function RulesPage({ rules, setRules, guests, hall, guestsById, setError, plan }) {
  const [text, setText] = useState("");
  const [pending, setPending] = useState(null);
  const [busy, setBusy] = useState(false);

  // Rule status from the last solve, keyed by rule id ("Met" / "Not met").
  const reports = useMemo(
    () => (plan ? Object.fromEntries(plan.rule_reports.map((r) => [r.rule_id, r])) : {}),
    [plan],
  );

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
  const mustCount = rules.filter((r) => r.hard).length;

  return (
    <div className="stack">
      <Card title="Add rules in your own words">
        <p className="muted card-intro">
          Write one instruction per line, in English or Hinglish. We read them, show you what we
          understood, and add them only after you check them.
        </p>
        <textarea id="rule-text" rows={4} value={text} onChange={(e) => setText(e.target.value)}
                  aria-label="Family rules in your own words"
                  placeholder={"Mohan chacha aur Raju chacha ko alag rakhna\nKamla dadi ko heater ke paas bithana"} />
        <div className="row wrap between">
          <div className="examples">
            <span className="muted small">Try:</span>
            {EXAMPLES.map((ex) => (
              <button key={ex} className="example" onClick={() => setText(text ? `${text}\n${ex}` : ex)}>{ex}</button>
            ))}
          </div>
          <button className="btn primary" onClick={read} disabled={!text.trim() || busy}>
            {busy ? <><span className="spinner" />Reading…</> : "Read instructions"}
          </button>
        </div>

        {pending && (
          <div className="review">
            <div className="review-head">
              <strong>
                {pending.rules.length} rule{pending.rules.length === 1 ? "" : "s"} found
                {pending.mode === "offline" ? " by the offline reader" : " by the AI agent"}
              </strong>
              <span className="muted small">Check them before adding.</span>
            </div>
            {pending.rules.map((r) => (
              <div key={r.id} className="review-rule">
                <RuleType r={r} />
                <span>{who(r)}</span>
                <span className={`pill ${r.hard ? "pill-plum" : ""}`}>{r.hard ? "Must" : "Nice to have"}</span>
              </div>
            ))}
            {pending.clarifications.map((q, i) => <p key={i} className="question"><Icon name="info" size={16} />{q}</p>)}
            {pending.errors.filter(Boolean).map((q, i) => <p key={i} className="muted small">{q}</p>)}
            <div className="row">
              <button className="btn primary" onClick={accept} disabled={!pending.rules.length}>
                <Icon name="check" size={16} />Add these rules
              </button>
              <button className="btn ghost" onClick={() => setPending(null)}>Discard</button>
            </div>
          </div>
        )}
      </Card>

      <Card title={`Current rules (${rules.length})`}
            action={<span className="muted small">{mustCount} must, {rules.length - mustCount} nice to have</span>}>
        {!rules.length ? (
          <Empty title="No family rules yet">
            Families always sit together, and elders get the warmer tables by default.
          </Empty>
        ) : (
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>Rule</th>
                  <th>Guests</th>
                  <th>In their words</th>
                  <th>Priority</th>
                  <th>Last plan</th>
                  <th aria-label="Actions" />
                </tr>
              </thead>
              <tbody>
                {rules.map((r) => {
                  const rep = reports[r.id];
                  return (
                    <tr key={r.id}>
                      <td><RuleType r={r} /></td>
                      <td>{who(r)}</td>
                      <td className="quote">{r.source_text ? `“${r.source_text}”` : <span className="muted">—</span>}</td>
                      <td>
                        <button className={`pill toggle-pill ${r.hard ? "pill-plum" : ""}`} onClick={() => toggleHard(r.id)}
                                aria-pressed={r.hard} title="Click to switch between must and nice to have">
                          {r.hard ? "Must" : "Nice to have"}
                        </button>
                      </td>
                      <td>
                        {rep ? (
                          <span className={`pill ${rep.satisfied ? "pill-ok" : "pill-bad"}`} title={rep.detail}>
                            {rep.satisfied ? "Met" : "Not met"}
                          </span>
                        ) : <span className="muted small">Not seated yet</span>}
                      </td>
                      <td className="right">
                        <button className="icon-btn" onClick={() => remove(r.id)} aria-label={`Remove rule ${RULE_LABEL[r.type]}`}
                                title="Remove rule">
                          <Icon name="x" size={16} />
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

function RuleType({ r }) {
  return (
    <span className={`rule-type t-${r.type}`}>
      {RULE_LABEL[r.type]}{r.table ? ` ${r.table}` : ""}
    </span>
  );
}
