import { Save } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/Button";
import { InlineAlert } from "@/components/ui/Feedback";
import { Field, Select, Textarea } from "@/components/ui/Form";
import { useToast } from "@/components/ui/Toast";
import { INTERVIEW_OUTCOME_LABEL } from "@/lib/constants";
import { errorMessage } from "@/lib/api";
import { useUpdateInterview } from "@/lib/queries";
import type { Interview, InterviewOutcome } from "@/lib/types";

interface BeforeForm {
  prep_notes: string;
  topics_to_revise: string;
  questions_to_ask: string;
}

interface AfterForm {
  outcome: InterviewOutcome;
  feedback: string;
  questions_asked: string;
  questions_unanswered: string;
  improvement_topics: string;
  self_assessment: string;
  next_steps: string;
}

function beforeForm(interview: Interview): BeforeForm {
  return {
    prep_notes: interview.prep_notes ?? "",
    topics_to_revise: interview.topics_to_revise ?? "",
    questions_to_ask: interview.questions_to_ask ?? "",
  };
}

function afterForm(interview: Interview): AfterForm {
  return {
    outcome: interview.outcome,
    feedback: interview.feedback ?? "",
    questions_asked: interview.questions_asked ?? "",
    questions_unanswered: interview.questions_unanswered ?? "",
    improvement_topics: interview.improvement_topics ?? "",
    self_assessment: interview.self_assessment ?? "",
    next_steps: interview.next_steps ?? "",
  };
}

function clean(value: string): string | null {
  return value.trim() || null;
}

export function InterviewNotesForm({
  interview,
  mode,
}: {
  interview: Interview;
  mode: "before" | "after";
}) {
  const toast = useToast();
  const updateInterview = useUpdateInterview();
  const [before, setBefore] = useState<BeforeForm>(() => beforeForm(interview));
  const [after, setAfter] = useState<AfterForm>(() => afterForm(interview));
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setBefore(beforeForm(interview));
    setAfter(afterForm(interview));
    setError(null);
  }, [interview]);

  function save() {
    setError(null);
    const payload =
      mode === "before"
        ? {
            prep_notes: clean(before.prep_notes),
            topics_to_revise: clean(before.topics_to_revise),
            questions_to_ask: clean(before.questions_to_ask),
          }
        : {
            outcome: after.outcome,
            feedback: clean(after.feedback),
            questions_asked: clean(after.questions_asked),
            questions_unanswered: clean(after.questions_unanswered),
            improvement_topics: clean(after.improvement_topics),
            self_assessment: clean(after.self_assessment),
            next_steps: clean(after.next_steps),
          };
    updateInterview.mutate(
      { id: interview.id, payload },
      {
        onSuccess: () => toast.success(mode === "before" ? "Preparation notes saved" : "Debrief saved"),
        onError: (mutationError) => setError(errorMessage(mutationError)),
      },
    );
  }

  return (
    <section className="space-y-4" aria-labelledby={`${mode}-notes-heading`}>
      <div>
        <h3 id={`${mode}-notes-heading`} className="text-sm font-semibold text-fg">
          {mode === "before" ? "Before the interview" : "After the interview"}
        </h3>
        <p className="mt-0.5 text-xs text-muted">
          {mode === "before"
            ? "Preparation notes, topics to revise and questions to ask."
            : "Experience, questions asked, feedback and honest self-assessment."}
        </p>
      </div>

      {mode === "before" ? (
        <div className="space-y-4">
          <Field label="Preparation notes" htmlFor="note-prep">
            <Textarea
              id="note-prep"
              rows={3}
              maxLength={20_000}
              value={before.prep_notes}
              onChange={(event) => setBefore({ ...before, prep_notes: event.target.value })}
              placeholder="What matters for this conversation?"
            />
          </Field>
          <Field label="Topics to revise" htmlFor="note-revise">
            <Textarea
              id="note-revise"
              rows={3}
              maxLength={20_000}
              value={before.topics_to_revise}
              onChange={(event) => setBefore({ ...before, topics_to_revise: event.target.value })}
              placeholder="e.g. SQL joins, caching, the last project timeline"
            />
          </Field>
          <Field label="Questions to ask the interviewer" htmlFor="note-ask">
            <Textarea
              id="note-ask"
              rows={3}
              maxLength={20_000}
              value={before.questions_to_ask}
              onChange={(event) => setBefore({ ...before, questions_to_ask: event.target.value })}
              placeholder="One question per line"
            />
          </Field>
        </div>
      ) : (
        <div className="space-y-4">
          <Field label="Outcome" htmlFor="note-outcome">
            <Select
              id="note-outcome"
              value={after.outcome}
              onChange={(event) =>
                setAfter({ ...after, outcome: event.target.value as InterviewOutcome })
              }
            >
              {(Object.keys(INTERVIEW_OUTCOME_LABEL) as InterviewOutcome[]).map((value) => (
                <option key={value} value={value}>
                  {INTERVIEW_OUTCOME_LABEL[value]}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Interview experience and notes" htmlFor="note-experience">
            <Textarea
              id="note-experience"
              rows={3}
              maxLength={20_000}
              value={after.feedback}
              onChange={(event) => setAfter({ ...after, feedback: event.target.value })}
              placeholder="How did the conversation go?"
            />
          </Field>
          <Field label="Questions asked by the interviewer" htmlFor="note-asked">
            <Textarea
              id="note-asked"
              rows={3}
              maxLength={20_000}
              value={after.questions_asked}
              onChange={(event) => setAfter({ ...after, questions_asked: event.target.value })}
            />
          </Field>
          <Field label="Questions I could not answer" htmlFor="note-unanswered">
            <Textarea
              id="note-unanswered"
              rows={3}
              maxLength={20_000}
              value={after.questions_unanswered}
              onChange={(event) => setAfter({ ...after, questions_unanswered: event.target.value })}
            />
          </Field>
          <Field label="Topics that need improvement" htmlFor="note-improve">
            <Textarea
              id="note-improve"
              rows={3}
              maxLength={20_000}
              value={after.improvement_topics}
              onChange={(event) =>
                setAfter({ ...after, improvement_topics: event.target.value })
              }
            />
          </Field>
          <Field label="My self-assessment" htmlFor="note-self">
            <Textarea
              id="note-self"
              rows={3}
              maxLength={20_000}
              value={after.self_assessment}
              onChange={(event) => setAfter({ ...after, self_assessment: event.target.value })}
            />
          </Field>
          <Field label="Next steps or follow-up notes" htmlFor="note-next">
            <Textarea
              id="note-next"
              rows={2}
              maxLength={20_000}
              value={after.next_steps}
              onChange={(event) => setAfter({ ...after, next_steps: event.target.value })}
            />
          </Field>
        </div>
      )}

      {error && <InlineAlert title="Could not save notes">{error}</InlineAlert>}

      <div className="flex justify-end">
        <Button
          variant="primary"
          size="sm"
          onClick={save}
          loading={updateInterview.isPending}
          icon={<Save className="h-4 w-4" />}
        >
          Save notes
        </Button>
      </div>
    </section>
  );
}
