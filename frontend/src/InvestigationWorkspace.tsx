
import { useState } from "react";
import {
  BrainCircuit,
  Search,
  Loader2,
  CheckCircle2,
  AlertTriangle,
  Database,
  ListChecks,
  Play,
  Code2,
  Table2,
  ShieldCheck,
} from "lucide-react";

const API = "http://localhost:8000/api/v1";

type Metric = {
  name: string;
  description: string;
  calculation: string;
  relevant_tables: string[];
};

type Step = {
  step_number: number;
  objective: string;
  analysis_type: string;
  relevant_tables: string[];
  expected_output: string;
};

type InvestigationPlan = {
  business_question: string;
  objective: string;
  business_context: string;
  relevant_datasets: string[];
  metrics: Metric[];
  investigation_steps: Step[];
  assumptions: string[];
  limitations: string[];
  additional_data_required: string[];
  confidence: string;
  confidence_reason: string;
};

type PlanAPIResponse = {
  success?: boolean;
  plan?: Partial<InvestigationPlan>;
  detail?: string;
};

type ExecutionResult = {
  success: boolean;
  columns: string[];
  rows: Record<string, unknown>[];
  row_count: number;
  truncated: boolean;
  max_result_rows: number;
  execution_engine: string;
  read_only: boolean;
};

type VerificationCheck = {
  status: "passed" | "failed" | "warning" | "not_checked";
  message: string;
};

type VerificationAnalysis = {
  referenced_tables: string[];
  join_count: number;
  aggregation_count: number;
  division_count: number;
  returned_rows: number;
  result_truncated: boolean;
};

type VerificationResult = {
  status: string;
  checks: Record<string, VerificationCheck>;
  result_status: string;
  warnings: string[];
  findings: string[];
  limitations: string[];
  analysis: VerificationAnalysis;
};

type StepRunResult = {
  success: boolean;
  business_question: string;
  step_objective: string;
  sql_proposal: {
    sql: string;
    explanation: string;
    tables_used: string[];
    assumptions: string[];
  };
  execution: ExecutionResult;
  verification: VerificationResult;
};

type StepRunAPIResponse = StepRunResult & {
  detail?: string;
};

export default function InvestigationWorkspace() {
  const [question, setQuestion] = useState("");
  const [plan, setPlan] = useState<InvestigationPlan | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const [runningStep, setRunningStep] = useState<number | null>(null);
  const [stepResults, setStepResults] = useState<
    Record<number, StepRunResult>
  >({});
  const [stepErrors, setStepErrors] = useState<
    Record<number, string>
  >({});

  async function generatePlan() {
    if (question.trim().length < 10) {
      setError(
        "Please enter a business question with at least 10 characters."
      );
      return;
    }

    setLoading(true);
    setError("");
    setPlan(null);
    setStepResults({});
    setStepErrors({});

    try {
      const response = await fetch(`${API}/investigations/plan`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          question: question.trim(),
        }),
      });

      const result: PlanAPIResponse & Partial<InvestigationPlan> =
        await response.json();

      if (!response.ok || result.success === false) {
        throw new Error(
          typeof result.detail === "string"
            ? result.detail
            : "Could not generate investigation plan."
        );
      }

      const rawPlan: Partial<InvestigationPlan> =
        result.plan ?? result;

      const safePlan: InvestigationPlan = {
        business_question:
          rawPlan.business_question ?? question.trim(),

        objective:
          rawPlan.objective ?? "Investigation objective unavailable",

        business_context:
          rawPlan.business_context ?? "No business context provided.",

        relevant_datasets: Array.isArray(rawPlan.relevant_datasets)
          ? rawPlan.relevant_datasets
          : [],

        metrics: Array.isArray(rawPlan.metrics)
          ? rawPlan.metrics
          : [],

        investigation_steps: Array.isArray(rawPlan.investigation_steps)
          ? rawPlan.investigation_steps
          : [],

        assumptions: Array.isArray(rawPlan.assumptions)
          ? rawPlan.assumptions
          : [],

        limitations: Array.isArray(rawPlan.limitations)
          ? rawPlan.limitations
          : [],

        additional_data_required: Array.isArray(
          rawPlan.additional_data_required
        )
          ? rawPlan.additional_data_required
          : [],

        confidence: rawPlan.confidence ?? "Unknown",

        confidence_reason:
          rawPlan.confidence_reason ??
          "No confidence explanation provided.",
      };

      setPlan(safePlan);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "An unexpected error occurred while generating the plan."
      );
    } finally {
      setLoading(false);
    }
  }

  async function executeStep(step: Step) {
    if (!plan || runningStep !== null) {
      return;
    }

    setRunningStep(step.step_number);

    setStepErrors((previous) => ({
      ...previous,
      [step.step_number]: "",
    }));

    try {
      const response = await fetch(
        `${API}/investigations/run-step`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            business_question: plan.business_question,
            step_objective: step.objective,
            relevant_tables: step.relevant_tables,
          }),
        }
      );

      const result: StepRunAPIResponse = await response.json();

      if (!response.ok || result.success !== true) {
        throw new Error(
          typeof result.detail === "string"
            ? result.detail
            : `Could not execute investigation step ${step.step_number}.`
        );
      }

      setStepResults((previous) => ({
        ...previous,
        [step.step_number]: result,
      }));
    } catch (err) {
      setStepErrors((previous) => ({
        ...previous,
        [step.step_number]:
          err instanceof Error
            ? err.message
            : "Unexpected error while executing this step.",
      }));
    } finally {
      setRunningStep(null);
    }
  }

  function renderExecutionResult(result: StepRunResult) {
    const execution = result.execution;
    const verification = result.verification;

    return (
      <div className="step-execution-result">
        <div className="execution-heading">
          <h4>
            <CheckCircle2 size={17} />
            Execution completed
          </h4>

          <span className="execution-status">
            {execution.execution_engine} · Read-only
          </span>
        </div>

        <div className="execution-summary">
          <div>
            <small>Returned rows</small>
            <strong>{execution.row_count}</strong>
          </div>

          <div>
            <small>Columns</small>
            <strong>{execution.columns.length}</strong>
          </div>

          <div>
            <small>Truncated</small>
            <strong>{execution.truncated ? "Yes" : "No"}</strong>
          </div>
        </div>

        <div className="execution-section">
          <h4>
            <Code2 size={16} />
            Generated SQL
          </h4>

          <pre className="generated-sql">
            <code>{result.sql_proposal.sql}</code>
          </pre>

          <p className="sql-explanation">
            {result.sql_proposal.explanation}
          </p>

          <small>
            Tables used: {result.sql_proposal.tables_used.join(", ")}
          </small>

          {result.sql_proposal.assumptions.length > 0 && (
            <div className="execution-assumptions">
              <b>SQL assumptions</b>
              <ul>
                {result.sql_proposal.assumptions.map(
                  (item, index) => (
                    <li key={index}>{item}</li>
                  )
                )}
              </ul>
            </div>
          )}
        </div>

        <div className="execution-section">
          <h4>
            <Table2 size={16} />
            Query results
          </h4>

          {execution.rows.length > 0 ? (
            <div className="result-table-wrapper">
              <table className="result-table">
                <thead>
                  <tr>
                    {execution.columns.map((column) => (
                      <th key={column}>{column}</th>
                    ))}
                  </tr>
                </thead>

                <tbody>
                  {execution.rows.map((row, rowIndex) => (
                    <tr key={rowIndex}>
                      {execution.columns.map((column) => (
                        <td key={column}>
                          {row[column] === null ||
                          row[column] === undefined
                            ? "—"
                            : String(row[column])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="empty-results">
              Query executed successfully but returned no rows.
            </p>
          )}

          {execution.truncated && (
            <p className="execution-warning">
              <AlertTriangle size={15} />
              Results were limited to {execution.max_result_rows} rows.
            </p>
          )}
        </div>

        {/* Evidence and verification panel */}
        <div className="execution-section verification-section">
          <h4>
            <ShieldCheck size={17} />
            Evidence and verification
          </h4>

          <div className="verification-status">
            <span
              className={`verification-status-label ${verification.status}`}
            >
              {verification.status.replace(/_/g, " ")}
            </span>

            <span className="verification-result-label">
              Result: {verification.result_status}
            </span>
          </div>

          <div className="verification-grid">
            {Object.entries(verification.checks).map(
              ([name, check]) => (
                <div className="verification-item" key={name}>
                  {check.status === "passed" ? (
                    <CheckCircle2 size={15} />
                  ) : (
                    <AlertTriangle size={15} />
                  )}

                  <div>
                    <span>{name.replace(/_/g, " ")}</span>
                    <small>{check.status.replace(/_/g, " ")}</small>
                    <p>{check.message}</p>
                  </div>
                </div>
              )
            )}
          </div>

          {verification.findings.length > 0 && (
            <div className="verification-warnings">
              <b>Findings</b>
              <ul>
                {verification.findings.map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            </div>
          )}

          {verification.limitations.length > 0 && (
            <div className="verification-warnings">
              <b>Verification limitations</b>
              <ul>
                {verification.limitations.map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            </div>
          )}

          <div className="verification-analysis">
            <b>Query analysis</b>

            <div className="execution-summary">
              <div>
                <small>Referenced tables</small>
                <strong>
                  {verification.analysis.referenced_tables.length}
                </strong>
              </div>

              <div>
                <small>Joins</small>
                <strong>{verification.analysis.join_count}</strong>
              </div>

              <div>
                <small>Aggregations</small>
                <strong>{verification.analysis.aggregation_count}</strong>
              </div>

              <div>
                <small>Divisions</small>
                <strong>{verification.analysis.division_count}</strong>
              </div>
            </div>

            <small>
              Tables:{" "}
              {verification.analysis.referenced_tables.join(", ") || "None"}
            </small>

            <small>
              Verified returned rows: {verification.analysis.returned_rows}
            </small>

            {verification.analysis.result_truncated && (
              <p className="execution-warning">
                <AlertTriangle size={15} />
                The verification analysis indicates that results were truncated.
              </p>
            )}
          </div>

          <p className="plan-disclaimer">
            Structural verification checks SQL and result integrity.
            It does not establish that the query fully answers the
            business question or proves causation.
          </p>
        </div>
      </div>
    );
  }

  return (
    <section className="investigation-workspace">
      <div className="investigation-header">
        <div>
          <p className="eyebrow">AI INVESTIGATION ENGINE</p>
          <h2>Ask your business data</h2>
          <p className="panel-description">
            Describe a business problem. InsightPilot will build an
            investigation plan using your warehouse schema.
          </p>
        </div>

        <div className="investigation-icon">
          <BrainCircuit size={27} />
        </div>
      </div>

      <div className="investigation-input-area">
        <textarea
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="Example: Why are customers giving low ratings to delivered orders?"
          rows={4}
          maxLength={2000}
          disabled={loading || runningStep !== null}
        />

        <div className="investigation-controls">
          <span>{question.length}/2000 characters</span>

          <button
            onClick={() => void generatePlan()}
            disabled={
              loading ||
              runningStep !== null ||
              question.trim().length < 10
            }
          >
            {loading ? (
              <>
                <Loader2 size={16} className="spin" />
                Generating plan...
              </>
            ) : (
              <>
                <Search size={16} />
                Generate investigation plan
              </>
            )}
          </button>
        </div>
      </div>

      {error && (
        <div className="investigation-error">
          <AlertTriangle size={18} />
          {error}
        </div>
      )}

      {plan && (
        <div className="investigation-results">
          <div className="plan-title">
            <div>
              <p className="eyebrow">GENERATED INVESTIGATION</p>
              <h3>{plan.objective}</h3>
            </div>

            <span className="confidence-label">
              {plan.confidence} confidence
            </span>
          </div>

          <div className="plan-context">
            <b>Business context</b>
            <p>{plan.business_context}</p>
          </div>

          <div className="plan-section">
            <h3>
              <Database size={18} /> Relevant datasets
            </h3>

            <div className="dataset-tags">
              {plan.relevant_datasets.map((dataset) => (
                <span key={dataset}>{dataset}</span>
              ))}
            </div>
          </div>

          <div className="plan-section">
            <h3>
              <ListChecks size={18} /> Investigation metrics
            </h3>

            <div className="plan-card-grid">
              {plan.metrics.map((metric, index) => (
                <article
                  className="plan-card"
                  key={`${metric.name}-${index}`}
                >
                  <b>{metric.name}</b>
                  <p>{metric.description}</p>
                  <small>Calculation: {metric.calculation}</small>
                  <small>
                    Tables: {metric.relevant_tables.join(", ")}
                  </small>
                </article>
              ))}
            </div>
          </div>

          <div className="plan-section">
            <h3>
              <CheckCircle2 size={18} /> Investigation steps
            </h3>

            <div className="investigation-steps">
              {plan.investigation_steps.map((step) => {
                const isRunning =
                  runningStep === step.step_number;

                const result = stepResults[step.step_number];
                const stepError = stepErrors[step.step_number];

                return (
                  <article
                    className="investigation-step"
                    key={step.step_number}
                  >
                    <div className="step-number">
                      {step.step_number}
                    </div>

                    <div className="step-content">
                      <b>{step.objective}</b>

                      <p>{step.expected_output}</p>

                      <small>
                        Analysis: {step.analysis_type} · Tables:{" "}
                        {step.relevant_tables.join(", ")}
                      </small>

                      <div className="step-actions">
                        <button
                          className="execute-step-button"
                          onClick={() => void executeStep(step)}
                          disabled={
                            runningStep !== null || loading
                          }
                        >
                          {isRunning ? (
                            <>
                              <Loader2
                                size={15}
                                className="spin"
                              />
                              Executing...
                            </>
                          ) : result ? (
                            <>
                              <CheckCircle2 size={15} />
                              Run again
                            </>
                          ) : (
                            <>
                              <Play size={15} />
                              Execute step
                            </>
                          )}
                        </button>

                        {result && (
                          <span className="step-completed-label">
                            <CheckCircle2 size={14} />
                            Executed
                          </span>
                        )}
                      </div>

                      {stepError && (
                        <div className="investigation-error step-error">
                          <AlertTriangle size={16} />
                          {stepError}
                        </div>
                      )}

                      {result && renderExecutionResult(result)}
                    </div>
                  </article>
                );
              })}
            </div>
          </div>

          <div className="plan-section plan-caveats">
            <h3>
              <AlertTriangle size={18} /> Assumptions and limitations
            </h3>

            <b>Assumptions</b>
            <ul>
              {plan.assumptions.map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>

            <b>Limitations</b>
            <ul>
              {plan.limitations.map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>

            <b>Additional data required</b>
            <ul>
              {plan.additional_data_required.map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>

            <p className="confidence-reason">
              Confidence rationale: {plan.confidence_reason}
            </p>
          </div>

          <p className="plan-disclaimer">
            AI-generated investigation plans and SQL require
            validation. Execution checks confirm basic query and
            result integrity; they do not prove business causation.
          </p>
        </div>
      )}
    </section>
  );
}
