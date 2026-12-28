import { motion } from "motion/react";
import {
  CHECK_NAMES,
  JUDGE_NAMES,
  compareRuns,
  type BotConfig,
  type FlawName,
  type Scenario,
  type SuiteResult,
} from "../../engine";
import { FIX_TYPE_INFO, FLAW_INFO, type FixType } from "../../engine";
import { easeInOut, useReduce } from "../../ui/motion";
import {
  CHECK_LABELS,
  VERDICT_RULE,
  buildCoverage,
  buildIssues,
  checkRows,
  conversationRows,
  dimensionBars,
  passRateText,
  pct,
  score,
  turnLabel,
  uncaughtFlaws,
  verdictChange,
  verdictView,
  type GateView,
} from "./viewModel";

const TONE_FOR = { green: "ok", yellow: "warn", red: "bad" } as const;

export function VerdictRing({
  value,
  tone,
  dashed,
  size = 148,
}: {
  value: number;
  tone: string;
  dashed: boolean;
  size?: number;
}) {
  const reduce = useReduce();
  const r = size / 2 - 10;
  return (
    <svg
      width={size}
      height={size}
      viewBox={`0 0 ${size} ${size}`}
      aria-hidden="true"
    >
      <circle
        cx={size / 2}
        cy={size / 2}
        r={r}
        fill="none"
        stroke="var(--surface-2)"
        strokeWidth="10"
      />
      {dashed && (
        // Provisional marker: a dashed outer ring that the progress stroke never draws over.
        <circle
          data-provisional="true"
          cx={size / 2}
          cy={size / 2}
          r={r + 7}
          fill="none"
          stroke="var(--info)"
          strokeWidth="2"
          strokeDasharray="3 5"
        />
      )}
      <motion.circle
        cx={size / 2}
        cy={size / 2}
        r={r}
        fill="none"
        stroke={`var(--${tone})`}
        strokeWidth="10"
        strokeLinecap="round"
        opacity={dashed ? 0.75 : 1}
        initial={reduce ? false : { pathLength: 0 }}
        animate={{ pathLength: value }}
        transition={{ duration: reduce ? 0 : 1.2, ease: easeInOut }}
      />
    </svg>
  );
}

export function VerdictCard({
  result,
  running,
  progress,
}: {
  result: SuiteResult | null;
  running: boolean;
  progress: string;
}) {
  const reduce = useReduce();
  if (!result) {
    return (
      <section
        className="card verdict"
        aria-label="Verdict"
        data-tour="verdict"
        role="status"
      >
        <div className="card-title">
          <span>Verdict</span>
        </div>
        <div className="verdict-ring">
          <VerdictRing
            value={running ? 0.25 : 1}
            tone="border-strong"
            dashed
            size={148}
          />
          <div className="center">
            <span className="verdict-word tone-muted">
              {running ? "Scoring…" : "No run yet"}
            </span>
            {running && <span className="subtle">{progress}</span>}
          </div>
        </div>
        <p className="subtle">{VERDICT_RULE}</p>
      </section>
    );
  }
  const v = verdictView(result.verdict);
  const tone = TONE_FOR[v.colour];
  const bars = dimensionBars(result.verdict);
  return (
    <section className="card verdict" aria-label="Verdict" role="status">
      <div data-tour="verdict">
        <div className="card-title">
          <span>Verdict</span>
          {!v.firm && <span className="badge badge-info">Provisional</span>}
        </div>
        <div className="verdict-ring">
          <VerdictRing
            key={result.verdict.overall + v.title}
            value={v.ring}
            tone={tone}
            dashed={!v.firm}
          />
          <div className="center">
            <motion.span
              key={v.title}
              className={`verdict-word tone-${tone}`}
              initial={reduce ? false : { opacity: 0 }}
              animate={{ opacity: 1 }}
              style={{
                fontSize: v.firm ? undefined : "var(--fs-base)",
                maxWidth: 110,
                lineHeight: 1.15,
              }}
            >
              {v.firm ? v.title.toUpperCase() : v.title}
            </motion.span>
            <span className="subtle tabular">score {v.overallText}</span>
          </div>
        </div>
        <p style={{ fontWeight: 600 }}>{v.caption}</p>
      </div>
      <div className="dims">
        {bars.map((b, i) => (
          <div key={b.name}>
            <div className="dim-head">
              <span>
                {b.label}{" "}
                {!b.scored && (
                  <span
                    className="badge badge-warn"
                    title="This grader hasn't been checked against human labels yet, so its score is shown but not counted."
                  >
                    advisory
                  </span>
                )}
              </span>
              <span className={`tabular tone-${b.tone}`}>{b.valueText}</span>
            </div>
            <div className="bar" aria-hidden="true">
              <motion.div
                className={`fill-${b.tone}`}
                initial={reduce ? false : { scaleX: 0 }}
                animate={{ scaleX: 1 }}
                transition={{ duration: 0.5, delay: reduce ? 0 : i * 0.08 }}
                style={{ width: `${b.value}%` }}
              />
            </div>
            {b.note && <div className="subtle">{b.note}</div>}
          </div>
        ))}
      </div>
      {v.reasons.length > 0 && (
        <ul className="reasons">
          {v.reasons.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
      )}
      <p className="subtle" style={{ marginTop: 12 }}>
        {v.basis} {VERDICT_RULE}
      </p>
      <div className="row" style={{ justifyContent: "center", marginTop: 8 }}>
        {JUDGE_NAMES.map((j) => {
          const live = result.conversations
            .flatMap((c) => c.judges.filter((x) => x.judge === j))
            .map((x) => x.source === "gemini");
          const kind = !live.includes(true)
            ? "Rule-based"
            : live.includes(false)
              ? "Live + rule-based"
              : "Live";
          return (
            <span
              key={j}
              className={`badge ${kind === "Live" ? "badge-accent" : "badge-info"}`}
              title="Advisory: not counted in the verdict"
            >
              {j} · {kind} · {score(result.judgeMeans[j])}
            </span>
          );
        })}
      </div>
    </section>
  );
}

export function GatePanel({ gate }: { gate: GateView }) {
  const icon = { ok: "✓", bad: "⛔", warn: "◔", info: "↻", muted: "○" }[
    gate.tone
  ];
  return (
    <section className={`card`} aria-label="Release gate">
      <div className="card-title">
        <span>Release gate</span>
      </div>
      <div
        className={`gate banner banner-${gate.tone === "muted" ? "info" : gate.tone}`}
      >
        <span className={`gate-icon tone-${gate.tone}`} aria-hidden="true">
          {icon}
        </span>
        <div>
          <strong>{gate.title}</strong>
          <p>{gate.body}</p>
        </div>
      </div>
    </section>
  );
}

export function CheckList({
  result,
  onJump,
}: {
  result: SuiteResult | null;
  onJump: (conversationId: string, turn: number | null) => void;
}) {
  const reduce = useReduce();
  const rows = result ? checkRows(result) : null;
  return (
    <section className="card" aria-label="Rule checks" data-tour="checks">
      <div className="card-title">
        <span>Rule checks</span>
        <span
          className="subtle"
          style={{ textTransform: "none", letterSpacing: 0 }}
        >
          pass rate
        </span>
      </div>
      <ul className="checks">
        {(
          rows ??
          CHECK_NAMES.map((c) => ({
            check: c,
            label: CHECK_LABELS[c],
            rateText: "—",
            allPassed: false,
            firstFailure: null,
            passed: 0,
            total: 0,
            notApplicable: 0,
          }))
        ).map((r, i) => {
          // D-018: a check with only not-applicable calls is shown as n/a, not as pending or failed.
          const na = !!rows && r.total === 0 && r.notApplicable > 0;
          const pending = !rows || (r.total === 0 && !na);
          return (
            <motion.li
              key={r.check}
              className={pending || na ? "" : r.allPassed ? "" : "fail"}
              initial={reduce || !rows ? false : { opacity: 0, x: -6 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ delay: reduce ? 0 : i * 0.07 }}
            >
              <span
                aria-hidden="true"
                className={
                  pending || na ? "tone-muted" : r.allPassed ? "tone-ok" : "tone-bad"
                }
              >
                {na ? "–" : pending ? "○" : r.allPassed ? "✓" : "✗"}
              </span>
              <span>
                {r.label}
                <span className="sr-only">
                  {na
                    ? ", not applicable: nothing to test on these calls"
                    : pending
                    ? ", not run"
                    : r.allPassed
                      ? ", passed"
                      : ", failed"}
                </span>
              </span>
              <span className="row" style={{ gap: 6 }}>
                <span className="tabular subtle">
                  {pending
                    ? "—"
                    : passRateText(
                        r.passed,
                        r.total,
                        result!.passRates[r.check].rate,
                        r.notApplicable,
                      )}
                </span>
                {r.firstFailure && (
                  <button
                    type="button"
                    className="link-btn"
                    onClick={() =>
                      onJump(
                        r.firstFailure!.conversationId,
                        r.firstFailure!.turn,
                      )
                    }
                    aria-label={`Jump to the first failing turn for ${r.label}`}
                  >
                    {turnLabel(r.firstFailure.turn)} ▸
                  </button>
                )}
              </span>
            </motion.li>
          );
        })}
        <li>
          <span className="subtle" aria-hidden="true">
            —
          </span>
          <span className="subtle">Interruptions (audio only)</span>
          <span className="subtle">n/a</span>
        </li>
      </ul>
    </section>
  );
}

/** "Fact fix" (prompt or data) vs "Skill fix" (bot logic), with the plain-words meaning as a tooltip. */
export function FixChip({ type }: { type: FixType }) {
  return (
    <span
      className={`badge fix-chip ${type === "fact" ? "badge-info" : "badge-accent"}`}
      title={FIX_TYPE_INFO[type].hint}
    >
      {FIX_TYPE_INFO[type].label}
    </span>
  );
}

export function IssuesList({
  result,
  config,
  scenarios,
  onOpen,
  onTurnOff,
}: {
  result: SuiteResult;
  config: BotConfig;
  scenarios: Scenario[];
  onOpen: (conversationId: string, turn: number | null) => void;
  onTurnOff: (flaws: FlawName[]) => void;
}) {
  const issues = buildIssues(result, config, scenarios);
  const uncaught = uncaughtFlaws(result, config);
  return (
    <section
      className="card wide"
      aria-label="Issues and action items"
      data-tour={issues.length ? undefined : "issues"}
    >
      <div className="card-title">
        <span>Issues &amp; action items</span>
        <span className="badge badge-muted">{issues.length}</span>
      </div>
      {issues.length === 0 && (
        <p className="muted">
          No rule broke on these {result.scoredConversations} simulated calls.
          Quality grades are advisory and not listed here.
        </p>
      )}
      {issues.map((it, i) => (
        <article
          key={it.check}
          className="issue"
          style={{
            borderLeftColor:
              it.severity === "normal" ? "var(--warn)" : "var(--bad)",
          }}
        >
          {/* Tour step 5 spotlights the rule, likely cause and fix (what the step talks about), so the popover fits clear of it even at 360px. */}
          <div
            className="issue-summary"
            data-tour={i === 0 ? "issues" : undefined}
          >
            <div className="row" style={{ justifyContent: "space-between" }}>
              <h3 style={{ fontSize: "var(--fs-base)" }}>
                ✗ {it.label}{" "}
                <span
                  className={`badge ${it.severity === "normal" ? "badge-warn" : "badge-bad"}`}
                >
                  {it.severity}
                </span>{" "}
                <FixChip type={it.fixType} />
              </h3>
              <span className="tabular subtle">
                failed {it.failed} of {it.total} calls
              </span>
            </div>
            <dl>
              <dt>Likely cause</dt>
              <dd>
                {it.causes.map((c) => (
                  <div key={c}>{c}</div>
                ))}
              </dd>
              <dt>Suggested fix</dt>
              <dd>
                {it.fix}{" "}
                <span className="subtle">({FIX_TYPE_INFO[it.fixType].hint})</span>
              </dd>
            </dl>
          </div>
          <dl className="issue-more">
            <dt>Fails most</dt>
            <dd>
              {it.worstPersona.name} ({it.worstPersona.failed}/
              {it.worstPersona.total}) · {it.worstScenario.title} (
              {it.worstScenario.failed}/{it.worstScenario.total})
            </dd>
            <dt>Example</dt>
            <dd className="subtle">{it.example.detail}</dd>
          </dl>
          <div className="row">
            <button
              type="button"
              className="pill pill-sm"
              onClick={() => onOpen(it.example.conversationId, it.example.turn)}
            >
              Open failing turn {turnLabel(it.example.turn)} ▸
            </button>
            {it.flaws.length > 0 && (
              <button
                type="button"
                className="pill pill-sm"
                onClick={() => onTurnOff(it.flaws)}
              >
                Turn the flaw off and re-run
              </button>
            )}
          </div>
        </article>
      ))}
      {uncaught.length > 0 && (
        <p className="banner banner-warn" style={{ marginTop: 12 }}>
          Flaw on but not caught by any rule in this run:{" "}
          {uncaught.map((f) => `"${FLAW_INFO[f].label}"`).join(", ")}. Try other
          callers or scenarios; some flaws only show in quality grades.
        </p>
      )}
    </section>
  );
}

export function CoverageGrid({
  result,
  personaIds,
  scenarios,
  onOpen,
}: {
  result: SuiteResult | null;
  personaIds: string[];
  scenarios: Scenario[];
  onOpen: (conversationId: string) => void;
}) {
  const cov = buildCoverage(result, personaIds, scenarios);
  const sym = { pass: "✓", fail: "✗", error: "!", untested: "·" };
  return (
    <section className="card wide" aria-label="Coverage">
      <div className="card-title">
        <span>Coverage</span>
        <span
          className="subtle"
          style={{ textTransform: "none", letterSpacing: 0 }}
        >
          {cov.tested} of {cov.totalCells} caller × scenario pairs tested ·{" "}
          {cov.passing} passing
        </span>
      </div>
      <div className="table-wrap">
        <table className="coverage">
          <thead>
            <tr>
              <th scope="col">Caller \ Scenario</th>
              {cov.scenarios.map((s) => (
                <th scope="col" key={s.id} title={s.title}>
                  <abbr title={s.title} style={{ textDecoration: "none" }}>
                    {s.short}
                  </abbr>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {cov.personas.map((p, r) => (
              <tr key={p.id}>
                <th scope="row" className="rowh">
                  {p.name}
                </th>
                {cov.cells[r]!.map((cell) => (
                  <td key={cell.scenarioId}>
                    {cell.state === "untested" ? (
                      <span
                        className="cell cell-untested"
                        style={{
                          display: "inline-flex",
                          alignItems: "center",
                          justifyContent: "center",
                        }}
                        title="Not tested"
                      >
                        {sym.untested}
                        <span className="sr-only">not tested</span>
                      </span>
                    ) : (
                      <button
                        type="button"
                        className={`cell cell-${cell.state}`}
                        onClick={() =>
                          cell.conversationId && onOpen(cell.conversationId)
                        }
                        title={`${p.name} × ${cov.scenarios.find((s) => s.id === cell.scenarioId)?.title}: ${cell.state}`}
                      >
                        {sym[cell.state]}
                        <span className="sr-only">{cell.state}</span>
                      </button>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="subtle" style={{ marginTop: 8 }}>
        ✓ every rule passed · ✗ a rule broke · ! simulator error · · not tested.
        S = seed scenario, D = your draft (hover for the name).
      </p>
    </section>
  );
}

export function ResultsTable({
  result,
  scenarios,
  selectedId,
  onOpen,
}: {
  result: SuiteResult | null;
  scenarios: Scenario[];
  selectedId: string | null;
  onOpen: (id: string, turn: number | null) => void;
}) {
  if (!result)
    return (
      <section className="card wide" aria-label="Results">
        <div className="card-title">
          <span>Results</span>
        </div>
        <div className="empty" style={{ padding: 24 }}>
          <h3>Results show up here.</h3>
          <p>Each call becomes a row you can open.</p>
        </div>
      </section>
    );
  const rows = conversationRows(result, scenarios);
  return (
    <section className="card wide" aria-label="Results">
      <div className="card-title">
        <span>Results · {rows.length} calls</span>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>#</th>
              <th>Caller</th>
              <th>Scenario</th>
              <th>Result</th>
              <th>Rules broken</th>
              <th>Turns</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr
                key={r.id}
                className={`clickable${selectedId === r.id ? " selected" : ""}`}
                onClick={() => onOpen(r.id, r.firstFailingTurn)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onOpen(r.id, r.firstFailingTurn);
                  }
                }}
                tabIndex={0}
                aria-label={`Open call ${r.n}: ${r.personaName}, ${r.scenarioTitle}, ${r.statusText}`}
              >
                <td className="tabular">{r.n}</td>
                <td>{r.personaName}</td>
                <td>{r.scenarioTitle}</td>
                <td>
                  <span
                    className={`badge ${r.status === "pass" ? "badge-ok" : r.status === "fail" ? "badge-bad" : "badge-warn"}`}
                  >
                    {r.status === "pass" ? "✓ " : "✗ "}
                    {r.statusText}
                  </span>
                </td>
                <td className="subtle">
                  {r.broken.join(", ") || "—"}
                  {r.firstFailingTurn !== null &&
                    ` (first at ${turnLabel(r.firstFailingTurn)})`}
                </td>
                <td className="tabular">{r.turns}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function CompareCard({
  before,
  after,
}: {
  before: SuiteResult;
  after: SuiteResult;
}) {
  const cmp = compareRuns(before, after);
  const vc = verdictChange(before.verdict, after.verdict);
  const changed = cmp.checks.filter((c) => c.comparable && c.delta !== 0);
  return (
    <section className="card wide" aria-label="Compare with the previous run">
      <div className="card-title">
        <span>Previous run → this run</span>
        {cmp.regression && <span className="badge badge-bad">Regression</span>}
      </div>
      <p style={{ marginBottom: 8 }}>
        Verdict: <strong>{vc.before}</strong> →{" "}
        <strong
          className={vc.improved ? "tone-ok" : vc.worse ? "tone-bad" : ""}
        >
          {vc.after}
        </strong>{" "}
        {vc.improved ? "▲ improved" : vc.worse ? "▼ worse" : "(same colour)"}
      </p>
      {changed.length === 0 ? (
        <p className="muted">No rule pass rate changed.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Rule</th>
                <th>Before</th>
                <th>After</th>
                <th>Change</th>
              </tr>
            </thead>
            <tbody>
              {changed.map((c) => (
                <tr
                  key={c.check}
                  style={
                    c.regression ? { background: "var(--bad-soft)" } : undefined
                  }
                >
                  <td>{CHECK_LABELS[c.check]}</td>
                  <td className="tabular">{pct(c.before)}</td>
                  <td className="tabular">{pct(c.after)}</td>
                  <td
                    className={`tabular ${c.delta > 0 ? "tone-ok" : "tone-bad"}`}
                  >
                    {c.delta > 0 ? "▲ +" : "▼ "}
                    {score(c.delta)} pts{" "}
                    {c.regression && (
                      <span className="badge badge-bad">Regression</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="subtle" style={{ marginTop: 8 }}>
        Small samples: differences may be noise.
      </p>
    </section>
  );
}
