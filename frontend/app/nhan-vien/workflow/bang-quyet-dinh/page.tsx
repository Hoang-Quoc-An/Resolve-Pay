"use client";

import { useCallback, useMemo, useState } from "react";
import { StaffShell } from "../../../components/StaffShell";
import { Alert, Badge, Button, Card, Field } from "../../../components/ui";
import {
  ApiError,
  activateRegistryDraft,
  createRegistryDraft,
  getRegistryOverview,
  saveRegistryRules,
  signRegistryDraft,
  simulateRegistryDraft,
  type DecisionRule,
  type RegistryOverview,
  type RulePayload,
  type SimulationReport,
  type ValidationFinding,
  type WorkflowDraft,
} from "../../../../lib/api";
import { roleLabel, staffStateLabel, workflowStatusLabel } from "../../../../lib/format";
import { useAsyncData } from "../../../../lib/hooks";
import type { StaffSession } from "../../../../types";

const CATEGORY_LABEL: Record<string, string> = {
  chuyen_nham: "Bảng A · Chuyển nhầm",
  tien_chua_ve: "Bảng B · Tiền chưa về",
  tru_tien_hai_lan: "Bảng C · Trừ tiền hai lần",
  hoan_tien: "Bảng D · Hoàn tiền",
};

const TARGET_STATES = [
  "NO_ACTION_NEEDED",
  "PROPOSED",
  "AWAITING_RECIPIENT",
  "AWAITING_PARTNER",
  "AWAITING_MERCHANT",
  "PENDING_HUMAN_REVIEW",
  "ESCALATED_FRAUD",
];

/** Quyền theo vai — gương của `WORKFLOW_PERMISSIONS` trong `rbac.py`.
 *  Trục này tách hẳn khỏi thang duyệt tiền (ADR-006): một người duyệt được hồ
 *  sơ L4 không đương nhiên soạn được rule, và ngược lại. */
const CAN_DRAFT = new Set(["workflow_admin", "workflow_editor"]);
const CAN_ACTIVATE = new Set(["workflow_admin", "staff_l4"]);

const SEVERITY_TONE: Record<string, "danger" | "warning" | "neutral"> = {
  red: "danger",
  orange: "warning",
  grey: "neutral",
};

/** Điều kiện `when` in ra dạng người đọc được. Không có OR, không có NOT. */
function conditionText(rule: DecisionRule): string {
  const entries = Object.entries(rule.when ?? {});
  if (entries.length === 0) return "mặc định — bắt phần còn lại";
  return entries
    .map(([fact, value]) =>
      typeof value === "object" && value !== null
        ? `${fact} ${Object.entries(value as Record<string, unknown>).map(([op, v]) => `${op} ${v}`).join(", ")}`
        : `${fact} = ${String(value)}`,
    )
    .join("  ·  ");
}

export default function DecisionTablePage() {
  return <StaffShell>{(session) => <DecisionTableView session={session} />}</StaffShell>;
}

function DecisionTableView({ session }: { session: StaffSession }) {
  const token = session.sessionToken;
  const load = useCallback(() => getRegistryOverview(token), [token]);
  const { data, error, loading, reload } = useAsyncData<RegistryOverview>(load);

  const [draftEdits, setDraftEdits] = useState<RulePayload | null>(null);
  const [findings, setFindings] = useState<ValidationFinding[]>([]);
  const [message, setMessage] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [newSemver, setNewSemver] = useState("");

  const activeVersion = data?.versions.find((item) => item.status === "ACTIVE");
  const draft: WorkflowDraft | undefined = data?.drafts[0];
  const payload = draftEdits ?? draft?.payload ?? null;
  const simulation: SimulationReport | null = draft?.simulation ?? null;

  const findingByRule = useMemo(() => {
    const map = new Map<string, ValidationFinding[]>();
    for (const finding of findings) {
      const key = finding.rule_id ?? "__chung__";
      map.set(key, [...(map.get(key) ?? []), finding]);
    }
    return map;
  }, [findings]);

  async function run(action: () => Promise<unknown>, okMessage: string) {
    setBusy(true);
    setMessage("");
    setProblem("");
    setFindings([]);
    try {
      await action();
      setDraftEdits(null);
      await reload();
      setMessage(okMessage);
    } catch (err) {
      if (err instanceof ApiError) {
        const detail = err.detail as { findings?: ValidationFinding[]; message?: string } | undefined;
        if (detail?.findings?.length) setFindings(detail.findings);
        setProblem(detail?.message ?? err.message);
      } else {
        setProblem(err instanceof Error ? err.message : "Thao tác không thành công.");
      }
    } finally {
      setBusy(false);
    }
  }

  function editRule(ruleId: string, key: string, value: unknown) {
    if (!payload) return;
    const next: RulePayload = JSON.parse(JSON.stringify(payload));
    const rule = next.rules.decision_rules.find((item) => item.rule_id === ruleId);
    if (!rule) return;
    rule.then[key] = value;
    setDraftEdits(next);
  }

  const canDraft = CAN_DRAFT.has(session.role);
  const canActivate = CAN_ACTIVATE.has(session.role);
  const dirty = draftEdits !== null;
  const signatures = draft?.signatures ?? [];
  const canActivateNow =
    canActivate &&
    signatures.length >= 2 &&
    // Backend đòi đúng một chữ ký `staff_l4`. Nới ở đây thì nút bật rồi API
    // 409 — giao diện phải nói đúng luật, không nói dễ hơn luật.
    signatures.some((item) => item.role === "staff_l4") &&
    Boolean(simulation);

  return (
    <div className="page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">Quản trị quy trình · W2 → W3 → W4</span>
          <h1>Bảng quyết định</h1>
          <p>
            Mỗi dòng là một nhánh xử lý. Sửa ở đây rồi chạy mô phỏng để xem thay đổi ảnh hưởng
            những ca nào <strong>trước khi</strong> kích hoạt — đường từ sửa tới duyệt bắt buộc đi
            qua mô phỏng.
          </p>
        </div>
        {activeVersion ? (
          <Badge tone="success">
            Đang chạy: {activeVersion.semver} · {activeVersion.rule_count} quy tắc
          </Badge>
        ) : null}
      </div>

      <Alert tone={canDraft || canActivate ? "info" : "warning"}>
        Bạn đang đăng nhập là <strong>{session.approverId}</strong> ({roleLabel(session.role)}).{" "}
        {canDraft && canActivate
          ? "Vai này soạn được quy tắc và ký được một phiếu. Kích hoạt vẫn cần thêm chữ ký của một người duyệt cấp L4."
          : canDraft
            ? "Vai này soạn và mô phỏng được, nhưng không tự kích hoạt. Cần một người duyệt cấp L4 ký phiếu còn lại."
            : canActivate
              ? "Vai này ký kích hoạt được nhưng không soạn được quy tắc. Nhờ người quản trị hoặc người soạn quy trình tạo bản nháp trước."
              : "Vai này chỉ xem được. Sửa quy trình cần vai quản trị hoặc soạn quy trình."}
      </Alert>

      {message ? <Alert tone="success">{message}</Alert> : null}
      {problem ? <Alert tone="danger">{problem}</Alert> : null}
      {error ? <Alert tone="danger">Không tải được danh mục quy tắc.</Alert> : null}

      {!draft ? (
        <Card>
          <h2>Tạo bản nháp</h2>
          <p>
            Bản nháp luôn sao chép từ bản đang chạy, không tạo từ số 0. Yêu cầu đã tiếp nhận vẫn
            chạy theo bản cũ — sửa quy tắc không hồi tố.
          </p>
          <div style={{ display: "flex", gap: "0.75rem", alignItems: "flex-end", flexWrap: "wrap" }}>
            <Field label="Số hiệu bản mới" hint="Ví dụ 1.1.0">
              <input value={newSemver} onChange={(event) => setNewSemver(event.target.value)} placeholder="1.1.0" />
            </Field>
            <Button
              loading={busy}
              disabled={!newSemver.trim() || !canDraft}
              onClick={() => void run(() => createRegistryDraft(newSemver.trim(), token), `Đã tạo bản nháp ${newSemver}.`)}
            >
              Tạo bản nháp
            </Button>
          </div>
        </Card>
      ) : (
        <Card>
          <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.75rem" }}>
            <div>
              <h2>
                Bản nháp {draft.semver} <Badge>{workflowStatusLabel(draft.status)}</Badge>
              </h2>
              <p style={{ margin: 0 }}>
                Sao chép từ {draft.parent_semver} · người soạn {draft.author_id}
              </p>
            </div>
            <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
              <Button
                variant="secondary"
                loading={busy}
                disabled={!dirty || !payload || !canDraft}
                onClick={() => void run(() => saveRegistryRules(draft.semver, payload as RulePayload, token), "Đã lưu. Mô phỏng và chữ ký cũ hết hiệu lực.")}
              >
                Lưu quy tắc
              </Button>
              <Button
                variant="secondary"
                loading={busy}
                disabled={dirty}
                onClick={() => void run(() => simulateRegistryDraft(draft.semver, token), "Đã chạy mô phỏng.")}
              >
                Chạy mô phỏng
              </Button>
            </div>
          </div>
          {dirty ? (
            <Alert tone="warning">
              Có thay đổi chưa lưu. Lưu xong bộ kiểm tra sẽ chạy — không đạt thì không lưu được.
            </Alert>
          ) : null}
        </Card>
      )}

      {findings.length ? (
        <Alert tone="danger" title={`${findings.length} lỗi cấu hình — không lưu được`}>
          <ul style={{ margin: "0.5rem 0 0", paddingLeft: "1.1rem" }}>
            {findings.map((finding, index) => (
              <li key={index}>
                <strong>{finding.rule_id ?? finding.category ?? "chung"}</strong> · quy tắc{" "}
                {finding.validator_rule}: {finding.message}
              </li>
            ))}
          </ul>
        </Alert>
      ) : null}

      {loading && !payload ? <p>Đang tải bảng quyết định…</p> : null}

      {payload
        ? Object.entries(
            payload.rules.decision_rules.reduce<Record<string, DecisionRule[]>>((groups, rule) => {
              groups[rule.category] = [...(groups[rule.category] ?? []), rule];
              return groups;
            }, {}),
          ).map(([category, rules]) => (
            <Card key={category}>
              <h2>{CATEGORY_LABEL[category] ?? category}</h2>
              <div style={{ overflowX: "auto" }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Quy tắc</th>
                      <th>Ưu tiên</th>
                      <th>Điều kiện</th>
                      <th>Phân loại</th>
                      <th>Trạng thái đích</th>
                      <th>Đề xuất</th>
                      <th>Căn cứ</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rules
                      .slice()
                      .sort((left, right) => left.priority - right.priority)
                      .map((rule) => {
                        const rowFindings = findingByRule.get(rule.rule_id) ?? [];
                        const modified = simulation?.modified_rule_ids.includes(rule.rule_id);
                        return (
                          <tr key={rule.rule_id} style={rowFindings.length ? { background: "rgba(220,38,38,0.08)" } : undefined}>
                            <td>
                              <strong>{rule.rule_id}</strong>
                              {modified ? <Badge tone="warning">đã sửa</Badge> : null}
                            </td>
                            <td>{rule.priority}</td>
                            <td style={{ fontFamily: "var(--font-mono, monospace)", fontSize: "0.85em" }}>
                              {conditionText(rule)}
                            </td>
                            <td>
                              <input
                                value={String(rule.then.classification ?? "")}
                                disabled={!draft || !canDraft}
                                onChange={(event) => editRule(rule.rule_id, "classification", event.target.value)}
                              />
                            </td>
                            <td>
                              <select
                                value={String(rule.then.target_state ?? "")}
                                disabled={!draft || !canDraft}
                                onChange={(event) => editRule(rule.rule_id, "target_state", event.target.value)}
                              >
                                {TARGET_STATES.map((state) => (
                                  <option key={state} value={state}>
                                    {staffStateLabel(state)}
                                  </option>
                                ))}
                              </select>
                            </td>
                            <td>
                              <label style={{ display: "flex", gap: "0.35rem", alignItems: "center" }}>
                                <input
                                  type="checkbox"
                                  checked={Boolean(rule.then.creates_proposal)}
                                  disabled={!draft || !canDraft}
                                  onChange={(event) => editRule(rule.rule_id, "creates_proposal", event.target.checked)}
                                />
                                {rule.then.option ? String(rule.then.option) : "—"}
                              </label>
                            </td>
                            <td>
                              <input
                                value={String(rule.then.clause_code ?? "")}
                                disabled={!draft || !canDraft}
                                onChange={(event) => editRule(rule.rule_id, "clause_code", event.target.value)}
                              />
                            </td>
                          </tr>
                        );
                      })}
                  </tbody>
                </table>
              </div>
            </Card>
          ))
        : null}

      {simulation ? <SimulationPanel report={simulation} /> : null}

      {draft && simulation ? (
        <Card>
          <h2>W4 · Ký kích hoạt</h2>
          <Alert tone="warning">
            Thay đổi <strong>không hồi tố</strong>: ticket đang mở vẫn chạy theo bản đã gán lúc
            tiếp nhận. Muốn áp bản mới thì phải cho hệ điều tra chạy lại yêu cầu đó.
          </Alert>

          {signatures.length ? (
            <ul>
              {signatures.map((signature) => (
                <li key={signature.approver_id}>
                  <strong>{signature.approver_id}</strong> ({roleLabel(signature.role)}) — {signature.note}
                </li>
              ))}
            </ul>
          ) : (
            <p>Chưa có chữ ký nào. Cần 2 người khác nhau, ít nhất 1 người duyệt cấp L4.</p>
          )}

          <Field label="Ghi chú" required hint="Bắt buộc ở mọi phiếu ký, không có ngoại lệ.">
            <input value={note} onChange={(event) => setNote(event.target.value)} placeholder="Lý do thay đổi" />
          </Field>
          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
            <Button
              loading={busy}
              disabled={!note.trim() || !canActivate}
              onClick={() =>
                void run(() => signRegistryDraft(draft.semver, note.trim(), token), "Đã ghi nhận chữ ký.").then(() =>
                  setNote(""),
                )
              }
            >
              Ký phiếu
            </Button>
            <Button
              variant="primary"
              loading={busy}
              disabled={!canActivateNow}
              onClick={() => void run(() => activateRegistryDraft(draft.semver, token), `Đã kích hoạt ${draft.semver}.`)}
            >
              Kích hoạt
            </Button>
          </div>
        </Card>
      ) : null}
    </div>
  );
}

function SimulationPanel({ report }: { report: SimulationReport }) {
  const uncovered = report.coverage.filter((item) => item.uncovered);
  const modified = report.coverage.filter((item) => item.modified);

  return (
    <Card>
      <h2>W3 · Mô phỏng và so sánh khác biệt</h2>
      <p>
        {report.baseline_semver} → {report.candidate_semver} · {report.total_cases} ca chạy lại ·{" "}
        {report.unchanged} giữ nguyên · <strong>{report.changed} đổi kết quả</strong>
      </p>

      {uncovered.length ? (
        <Alert tone="danger" title="Quy tắc đã sửa nhưng không ca nào chạm tới">
          {uncovered.map((item) => item.rule_id).join(", ")}. Kết quả “0 thay đổi” ở đây trông y hệt
          “thay đổi an toàn” — phải ghi rõ lý do trong ghi chú trước khi ký.
        </Alert>
      ) : null}

      {report.changes.length === 0 ? (
        <p>Không ca nào đổi kết quả.</p>
      ) : (
        <table className="data-table">
          <thead>
            <tr>
              <th>Mức</th>
              <th>Ca</th>
              <th>Thay đổi</th>
              <th>Trạng thái</th>
            </tr>
          </thead>
          <tbody>
            {report.changes.map((change) => (
              <tr key={change.case_id}>
                <td>
                  <Badge tone={SEVERITY_TONE[change.severity] ?? "neutral"}>
                    {change.severity === "red" ? "Đỏ" : change.severity === "orange" ? "Vàng" : "Xám"}
                  </Badge>
                </td>
                <td>{change.case_id}</td>
                <td>{change.label}</td>
                <td>
                  {staffStateLabel(change.before_state)} → {staffStateLabel(change.after_state)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {modified.length ? (
        <p style={{ marginTop: "0.75rem" }}>
          <strong>Độ phủ các quy tắc đã sửa:</strong>{" "}
          {modified
            .map((item) => `${item.rule_id} ${item.hit_count}/${item.total_cases}${item.uncovered ? " ⚠" : ""}`)
            .join(" · ")}
        </p>
      ) : null}
    </Card>
  );
}
