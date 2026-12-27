import { useCallback, useEffect, useMemo, useState } from "react";

const API_BASE =
  (import.meta.env.VITE_API_URL as string | undefined) || "http://127.0.0.1:8000";

type Json = Record<string, any>;

const TABS = [
  "Overview",
  "Round History",
  "Agent Center",
  "Task Management",
  "Performance",
  "Improvement Center",
  "Audit & Governance"
] as const;

type Tab = (typeof TABS)[number];

function badgeTone(status: unknown): string {
  const text = String(status || "").toLowerCase();
  if (["ready", "accepted", "pass", "approved", "deployed", "completed"].some((x) => text.includes(x))) return "good";
  if (["conditional", "pending", "review", "awaiting", "proposed", "selected"].some((x) => text.includes(x))) return "warn";
  if (["blocked", "veto", "fail", "rejected", "invalid", "timeout", "unavailable", "incomplete"].some((x) => text.includes(x))) return "bad";
  return "neutral";
}

function Badge({ status }: { status: unknown }) {
  return <span className={`badge ${badgeTone(status)}`}>{String(status ?? "N/A")}</span>;
}

function Kpi({ label, value, tone = "neutral" }: { label: string; value: unknown; tone?: string }) {
  const text = value === null || value === undefined ? "N/A" : typeof value === "boolean" ? (value ? "yes" : "no") : String(value);
  return (
    <div className={`kpi ${tone}`}>
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">{text}</div>
    </div>
  );
}

function pct(value: unknown): string {
  return typeof value === "number" ? `${(value * 100).toFixed(1)}%` : "N/A";
}

async function apiFetch(path: string, apiKey: string, init?: RequestInit): Promise<any> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      "X-API-Key": apiKey,
      ...(init?.headers || {})
    }
  });
  const text = await response.text();
  let payload: any = null;
  try {
    payload = text ? JSON.parse(text) : null;
  } catch {
    payload = text;
  }
  if (!response.ok) {
    const detail = payload && typeof payload === "object" ? payload.detail || JSON.stringify(payload) : String(payload);
    throw new Error(`${response.status}: ${detail}`);
  }
  return payload;
}

export default function App() {
  const [apiKey, setApiKey] = useState(() => localStorage.getItem("mamf_api_key") || "dev-viewer-key");
  const [tab, setTab] = useState<Tab>("Overview");
  const [overview, setOverview] = useState<Json | null>(null);
  const [result, setResult] = useState<Json | null>(null);
  const [selectedRoundId, setSelectedRoundId] = useState<string>("");
  const [error, setError] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [baseRound, setBaseRound] = useState("");
  const [targetRound, setTargetRound] = useState("");
  const [comparison, setComparison] = useState<Json | null>(null);
  const [trends, setTrends] = useState<Json | null>(null);
  const [improvements, setImprovements] = useState<Json | null>(null);

  const rounds: Json[] = useMemo(() => overview?.rounds || [], [overview]);

  const loadOverview = useCallback(
    async (key: string) => {
      const data = await apiFetch("/api/overview", key);
      setOverview(data);
      if (data.rounds?.length) {
        const latestId = selectedRoundId || data.rounds[data.rounds.length - 1].round_id;
        setSelectedRoundId(latestId);
        const latestResult = await apiFetch(`/api/rounds/${encodeURIComponent(latestId)}/result`, key);
        setResult(latestResult);
      } else if (data.latest?.result) {
        setResult(data.latest.result);
      }
    },
    [selectedRoundId]
  );

  useEffect(() => {
    localStorage.setItem("mamf_api_key", apiKey);
    loadOverview(apiKey).catch((err) => setError(String(err.message || err)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function selectRound(roundId: string) {
    setError("");
    setSelectedRoundId(roundId);
    try {
      const data = await apiFetch(`/api/rounds/${encodeURIComponent(roundId)}/result`, apiKey);
      setResult(data);
      setTab("Overview");
    } catch (err: any) {
      setError(String(err.message || err));
    }
  }

  async function refreshWithKey() {
    setError("");
    setBusy(true);
    try {
      await loadOverview(apiKey);
    } catch (err: any) {
      setError(String(err.message || err));
    } finally {
      setBusy(false);
    }
  }

  async function startRound(live: boolean) {
    setError("");
    setBusy(true);
    try {
      const data = await apiFetch("/api/rounds", apiKey, {
        method: "POST",
        body: JSON.stringify({ live })
      });
      setResult(data.result);
      await loadOverview(apiKey);
      setTab("Overview");
    } catch (err: any) {
      setError(String(err.message || err));
    } finally {
      setBusy(false);
    }
  }

  async function approveRound(approved: boolean) {
    if (!selectedRoundId) return;
    const approver = window.prompt("Named human approver:");
    if (!approver) return;
    setError("");
    try {
      await apiFetch(`/api/rounds/${encodeURIComponent(selectedRoundId)}/approve`, apiKey, {
        method: "POST",
        body: JSON.stringify({ approved, approver, note: approved ? "Approved via React console" : "Rejected via React console" })
      });
      await loadOverview(apiKey);
    } catch (err: any) {
      setError(String(err.message || err));
    }
  }

  async function runCompare() {
    if (!baseRound || !targetRound) return;
    setError("");
    try {
      const data = await apiFetch(`/api/rounds/compare?base=${encodeURIComponent(baseRound)}&target=${encodeURIComponent(targetRound)}`, apiKey);
      setComparison(data);
    } catch (err: any) {
      setError(String(err.message || err));
    }
  }

  async function loadTrends() {
    setError("");
    try {
      setTrends(await apiFetch("/api/rounds/trends", apiKey));
    } catch (err: any) {
      setError(String(err.message || err));
    }
  }

  async function loadImprovements() {
    setError("");
    try {
      setImprovements(await apiFetch("/api/improvements", apiKey));
    } catch (err: any) {
      setError(String(err.message || err));
    }
  }

  useEffect(() => {
    if (tab === "Round History" && (!baseRound || !targetRound) && rounds.length) {
      setBaseRound(rounds[0].round_id);
      setTargetRound(rounds[rounds.length - 1].round_id);
      loadTrends();
    }
    if (tab === "Improvement Center") loadImprovements();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab]);

  const tasks: Json[] = result?.tasks || [];
  const findings: Json[] = result?.findings || [];
  const issues: Json[] = result?.issues || [];
  const improvementTasks: Json[] = result?.improvement_tasks || [];
  const roundInfo = result?.round_info || {};
  const verification = result?.verification || {};
  const riskGate = result?.risk_gate || {};
  const decision = result?.decision;
  const humanApproval = result?.human_approval || {};
  const governance = result?.governance || {};
  const nextRound = result?.next_round_proposal;
  const roundHistory = result?.round_history || {};

  function renderOverview() {
    if (!result) return <div className="panel">No round result yet. Start a round or load history.</div>;
    return (
      <>
        <div className="kpis">
          <Kpi label="Status" value={result.status} tone={badgeTone(result.status)} />
          <Kpi label="Publication allowed" value={result.publication_allowed} tone={result.publication_allowed ? "good" : "bad"} />
          <Kpi label="Waiting for approval" value={result.waiting_for_approval} tone="warn" />
          <Kpi label="Round" value={`#${roundInfo.round_number ?? "N/A"}`} />
          <Kpi label="Decision" value={decision?.action} />
          <Kpi label="TAVA" value={`${verification.status ?? "N/A"}${verification.score !== undefined ? ` (${verification.score})` : ""}`} tone={badgeTone(verification.status)} />
          <Kpi label="Risk gate" value={riskGate.status} tone={badgeTone(riskGate.status)} />
          <Kpi label="Issues / improvement tasks" value={`${issues.length} / ${improvementTasks.length}`} tone="warn" />
        </div>
        <div className="panel">
          <h3>Next Round Proposal</h3>
          {nextRound ? (
            <>
              <p><Badge status={nextRound.status} /> requires_human_approval={String(nextRound.requires_human_approval)}</p>
              <ul>{(nextRound.proposed_actions || []).map((a: string) => <li key={a}>{a}</li>)}</ul>
            </>
          ) : <p className="muted">No next-round proposal in this result.</p>}
        </div>
        <div className="panel">
          <h3>Human Approval</h3>
          <p><Badge status={humanApproval.approved ? "APPROVED" : "PENDING"} /> approver: {humanApproval.approver || "not recorded"} · {humanApproval.note}</p>
          <div className="row">
            <button onClick={() => approveRound(true)}>Record approval</button>
            <button className="secondary" onClick={() => approveRound(false)}>Record rejection</button>
          </div>
        </div>
        <div className="panel">
          <h3>Conditions</h3>
          <div className="row">{(result.conditions || []).map((c: string) => <span className="chip" key={c}>{c}</span>)}</div>
        </div>
      </>
    );
  }

  function renderRoundHistory() {
    return (
      <>
        <div className="panel">
          <h3>Round History</h3>
          <table>
            <thead><tr><th>Round</th><th>Status</th><th>Date</th><th>Agents</th><th>Issues</th><th>Improvement tasks</th><th>Quality</th><th>TAVA</th><th></th></tr></thead>
            <tbody>
              {rounds.map((r) => (
                <tr key={r.round_id} className={r.round_id === selectedRoundId ? "selected" : ""}>
                  <td><strong>#{r.round_number}</strong> {r.round_id}</td>
                  <td><Badge status={r.status} /></td>
                  <td>{r.market_date}</td>
                  <td>{r.agent_execution_count}</td>
                  <td>{r.issue_count}</td>
                  <td>{r.improvement_task_count}</td>
                  <td>{r.quality_average ?? "N/A"}</td>
                  <td><Badge status={r.tava_status} /></td>
                  <td><button onClick={() => selectRound(r.round_id)}>View details</button></td>
                </tr>
              ))}
              {!rounds.length && <tr><td colSpan={9}>No rounds recorded.</td></tr>}
            </tbody>
          </table>
        </div>
        <div className="panel">
          <h3>Compare Historical Rounds</h3>
          <div className="row">
            <label>Baseline <select value={baseRound} onChange={(e) => setBaseRound(e.target.value)}>{rounds.map((r) => <option key={r.round_id} value={r.round_id}>{r.round_id}</option>)}</select></label>
            <label>Comparison <select value={targetRound} onChange={(e) => setTargetRound(e.target.value)}>{rounds.map((r) => <option key={r.round_id} value={r.round_id}>{r.round_id}</option>)}</select></label>
            <button onClick={runCompare}>Compare rounds</button>
          </div>
          {comparison && (
            <>
              <p>Controlled quality eligible: <strong>{String(comparison.controlled_quality_comparison?.eligible)}</strong> · {comparison.controlled_quality_comparison?.interpretation}</p>
              <table>
                <thead><tr><th>Agent</th><th>Baseline</th><th>Comparison</th><th>Quality delta</th></tr></thead>
                <tbody>
                  {(comparison.agent_comparison || []).map((row: Json) => (
                    <tr key={row.agent_id}>
                      <td>{row.agent_id}</td>
                      <td>v{row.base?.agent_version} · {row.base?.quality_score}</td>
                      <td>v{row.target?.agent_version} · {row.target?.quality_score}</td>
                      <td>{row.delta?.quality_score}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </div>
        <div className="panel">
          <h3>Agent Performance Trends</h3>
          <button onClick={loadTrends}>Refresh trends</button>
          {trends && (
            <table>
              <thead><tr><th>Agent</th><th>Round</th><th>Version</th><th>Quality</th><th>Acceptance</th><th>Duration</th><th>Tokens</th></tr></thead>
              <tbody>
                {Object.entries(trends.agents || {}).flatMap(([agentId, entry]: [string, any]) =>
                  (entry.trend || []).map((point: Json) => (
                    <tr key={`${agentId}-${point.round_id}`}>
                      <td>{agentId}</td><td>{point.round_id}</td><td>v{point.agent_version}</td>
                      <td>{point.quality_score}</td><td>{pct(point.acceptance_rate)}</td><td>{point.duration_ms} ms</td><td>{point.token_usage ?? "N/A"}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          )}
        </div>
        <div className="panel">
          <h3>Round Detail</h3>
          <p className="muted">Current result round_history: {roundHistory.total_rounds ?? 0} recorded round(s); previous: {roundHistory.previous_round_id || "none"}.</p>
        </div>
      </>
    );
  }

  function renderAgentCenter() {
    return (
      <div className="agents">
        {tasks.map((task) => {
          const evaluation = task.evaluation || {};
          const executed = (task.skill_executions || []).filter((s: Json) => String(s.invocation_status).toUpperCase() === "EXECUTED").map((s: Json) => s.skill_id);
          return (
            <div className="agent-card" key={task.agent_id}>
              <div className="card-head"><strong>{task.agent_name}</strong><Badge status={task.status} /></div>
              <div className="muted">{task.agent_id} · v{task.agent_version} · {task.role}</div>
              <div className="kv">
                <span>Prompt / model</span><span>{task.prompt_version} / {task.model_config_ref}</span>
                <span>Verdict / score</span><span>{task.evaluation_verdict} · {task.score}</span>
                <span>Execution status</span><span>{task.execution_status}</span>
                <span>Skills executed</span><span>{executed.length ? executed.join(", ") : "none recorded"}</span>
                <span>Skills available</span><span>{(task.skills || []).join(", ")}</span>
                <span>Artifacts</span><span>{task.input_ref} → {task.output_ref}</span>
                <span>Error</span><span>{task.error || "none"}</span>
              </div>
              <p>{task.agent_result?.summary}</p>
              <p className="muted">Evaluation dimensions: {Object.entries(evaluation.dimensions || {}).map(([k, v]: [string, any]) => `${k}=${v}`).join(", ")}</p>
            </div>
          );
        })}
      </div>
    );
  }

  function renderTasks() {
    return (
      <div className="panel">
        <h3>Task Management</h3>
        <table>
          <thead><tr><th>Priority</th><th>Task</th><th>Agent</th><th>Status</th><th>Verdict / score</th><th>Dependencies</th><th>Duration / tokens</th><th>Error</th></tr></thead>
          <tbody>
            {tasks.map((task) => (
              <tr key={task.task_id}>
                <td>{task.priority}</td><td>{task.task_id}</td><td>{task.agent_id}</td>
                <td><Badge status={task.status} /></td><td>{task.evaluation_verdict} · {task.score}</td>
                <td>{(task.dependencies || []).join(", ") || "none"}</td>
                <td>{task.duration_ms ?? "N/A"} ms / {task.token_usage ?? "N/A"}</td><td>{task.error || "none"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  function renderPerformance() {
    const metrics = result?.metrics || {};
    return (
      <>
        <div className="kpis">
          <Kpi label="Success rate" value={pct(metrics.success_rate)} />
          <Kpi label="Acceptance rate" value={pct(metrics.acceptance_rate)} />
          <Kpi label="p95 execution" value={`${metrics.p95_execution_time_ms ?? "N/A"} ms`} />
          <Kpi label="Evidence coverage" value={pct(metrics.evidence_coverage)} />
          <Kpi label="Tokens" value={metrics.token_usage} />
          <Kpi label="Regression rate" value={pct(metrics.regression_rate)} />
        </div>
        <div className="panel">
          <h3>Agent Performance</h3>
          <table>
            <thead><tr><th>Agent</th><th>Version</th><th>Quality</th><th>Acceptance</th><th>Duration</th><th>Tokens</th><th>p95</th></tr></thead>
            <tbody>
              {tasks.map((task) => {
                const m = (metrics.agents || {})[task.agent_id] || {};
                return (
                  <tr key={task.agent_id}>
                    <td>{task.agent_id}</td><td>v{task.agent_version}</td><td>{task.score}</td>
                    <td>{pct(m.acceptance_rate)}</td><td>{task.duration_ms ?? "N/A"} ms</td>
                    <td>{task.token_usage ?? "N/A"}</td><td>{m.p95_execution_time_ms ?? "N/A"} ms</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </>
    );
  }

  function renderImprovements() {
    const records = improvementRecords();
    return (
      <>
        <div className="panel">
          <h3>Detected Issues</h3>
          <table>
            <thead><tr><th>Issue</th><th>Agent</th><th>Severity</th><th>Priority</th><th>Description</th><th>Status</th></tr></thead>
            <tbody>
              {issues.map((issue: Json) => (
                <tr key={issue.issue_id}><td>{issue.issue_id}</td><td>{issue.agent_id}</td><td>{issue.severity}</td><td>{issue.priority}</td><td>{issue.description}</td><td>{issue.status}</td></tr>
              ))}
              {!issues.length && <tr><td colSpan={6}>No issues.</td></tr>}
            </tbody>
          </table>
        </div>
        <div className="panel">
          <h3>Round Improvement Tasks</h3>
          <table>
            <thead><tr><th>Task / issue</th><th>Agent</th><th>Priority</th><th>Problem</th><th>Proposed change</th><th>Approval</th></tr></thead>
            <tbody>
              {improvementTasks.map((task: Json) => (
                <tr key={task.task_id}><td>{task.task_id}<div className="muted">{task.issue_id}</div></td><td>{task.agent_id}</td><td>{task.priority}</td><td>{task.problem}</td><td>{task.proposed_change}</td><td>{task.approval_status}</td></tr>
              ))}
              {!improvementTasks.length && <tr><td colSpan={6}>No round improvement tasks.</td></tr>}
            </tbody>
          </table>
        </div>
        <div className="panel">
          <h3>Improvement Proposals</h3>
          <button onClick={loadImprovements}>Refresh proposals</button>
          {records.map((record: Json) => (
            <div className="card" key={record.proposal_id}>
              <div className="card-head"><strong>{record.proposal_id}</strong><Badge status={record.status} /></div>
              <div className="muted">{record.agent_id} · {record.priority} · {record.category}</div>
              <p>{record.problem || record.summary}</p>
              <p className="muted">Proposed: {record.proposed_solution} · approved by {(record.approved_by || []).join(", ") || "none"}</p>
            </div>
          ))}
          {!records.length && <p className="muted">No improvement proposal records in history.</p>}
        </div>
      </>
    );
  }

  function improvementRecords(): Json[] {
    if (improvements?.improvement_records?.length) return improvements.improvement_records;
    return (result?.improvement_center?.records || []) as Json[];
  }

  function renderAudit() {
    return (
      <>
        <div className="columns">
          <div className="panel">
            <h3>Recommendation Provenance</h3>
            <div className="kv">
              <span>Agent / task</span><span>{decision?.agent_id} / {decision?.task_id}</span>
              <span>Action / accepted</span><span>{decision?.action} / {String(decision?.accepted)}</span>
              <span>Summary</span><span>{decision?.summary}</span>
              <span>Evidence refs</span><span>{(decision?.evidence_refs || []).join(", ")}</span>
            </div>
          </div>
          <div className="panel">
            <h3>Risk Gate &amp; TAVA</h3>
            <div className="kv">
              <span>Risk</span><span>{riskGate.status} · veto={String(riskGate.veto)} · hard_breach={String(riskGate.hard_breach)}</span>
              <span>TAVA</span><span>{verification.status} · score={verification.score} · verified={String(verification.verified)}</span>
              <span>Human approval</span><span>{String(humanApproval.approved)} by {humanApproval.approver || "not recorded"}</span>
            </div>
          </div>
        </div>
        <div className="columns">
          <div className="panel">
            <h3>Production Changes and Execution Mode</h3>
            <div className="kv">
              <span>Execution mode</span><span>{governance.execution_mode || result?.execution_mode}</span>
              <span>Broker execution enabled</span><span>{String(governance.broker_execution_enabled)}</span>
              <span>Immutable rules</span><span>{(governance.immutable_rules || []).join(", ")}</span>
            </div>
          </div>
          <div className="panel">
            <h3>Audit Trail</h3>
            <div className="kv">
              <span>Release / manifest</span><span>{result?.metadata?.release_id} v{result?.metadata?.release_version} · valid={String(result?.metadata?.release_manifest_valid)}</span>
              <span>Git commit / branch</span><span>{result?.metadata?.git_short_sha || result?.metadata?.git_commit_sha} · {result?.metadata?.git_branch} · dirty={String(result?.metadata?.git_dirty)}</span>
              <span>Registry hash</span><span>{result?.metadata?.registry_hash}</span>
              <span>Event log</span><span>{result?.metadata?.event_log_ref} (hash-chained JSONL)</span>
              <span>Round history</span><span>round_history/rounds.jsonl + immutable snapshots</span>
              <span>Live mode</span><span>{String(result?.metadata?.live_mode)}</span>
            </div>
          </div>
        </div>
        <div className="panel">
          <h3>Findings</h3>
          <table>
            <thead><tr><th>ID</th><th>Severity</th><th>Code</th><th>Agent</th><th>Description</th></tr></thead>
            <tbody>
              {findings.map((finding: Json) => (
                <tr key={finding.finding_id}><td>{finding.finding_id}</td><td><Badge status={finding.severity} /></td><td>{finding.code}</td><td>{finding.agent_id || finding.source}</td><td>{finding.description}</td></tr>
              ))}
              {!findings.length && <tr><td colSpan={5}>No findings.</td></tr>}
            </tbody>
          </table>
        </div>
      </>
    );
  }

  function renderTab() {
    switch (tab) {
      case "Overview": return renderOverview();
      case "Round History": return renderRoundHistory();
      case "Agent Center": return renderAgentCenter();
      case "Task Management": return renderTasks();
      case "Performance": return renderPerformance();
      case "Improvement Center": return renderImprovements();
      case "Audit & Governance": return renderAudit();
      default: return null;
    }
  }

  return (
    <div className="app">
      <header>
        <div>
          <div className="eyebrow">TRADING-MAMF / AGENT OPERATIONS CENTER</div>
          <h1>{result?.status ? `System ${result.status === "READY_FOR_REVIEW" ? "healthy" : "requires attention"}` : "Agent Management Console"}</h1>
          <div className="muted">
            {result ? `Round #${roundInfo.round_number ?? "N/A"} · ${result.run_id} · workflow ${result.workflow_id}` : "Connect to the MAMF API"}
          </div>
        </div>
        <div className="header-controls">
          <input aria-label="API key" value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="API key" />
          <button onClick={refreshWithKey} disabled={busy}>Refresh</button>
          <button onClick={() => startRound(false)} disabled={busy}>Start fixture round</button>
          <button onClick={() => startRound(true)} disabled={busy}>Start live round</button>
        </div>
      </header>
      {error && <div className="error">{error}</div>}
      <div className="layout">
        <aside>
          <div className="sidebar-title">TRADING MAMF</div>
          <nav>
            {TABS.map((item) => (
              <button key={item} className={tab === item ? "active" : ""} onClick={() => setTab(item)}>{item}</button>
            ))}
          </nav>
          <div className="sidebar-section">
            <div className="sidebar-title">ROUNDS</div>
            {rounds.slice().reverse().map((r) => (
              <button key={r.round_id} className={`round-link ${r.round_id === selectedRoundId ? "active" : ""}`} onClick={() => selectRound(r.round_id)}>
                #{r.round_number} {r.round_id}
              </button>
            ))}
          </div>
        </aside>
        <main>
          <h2>{tab}</h2>
          {busy && <div className="panel">Working...</div>}
          {renderTab()}
        </main>
      </div>
    </div>
  );
}
