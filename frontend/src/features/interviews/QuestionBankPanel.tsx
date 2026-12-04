import { BookOpen, Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState, ErrorState, InlineAlert, LoadingBlock } from "@/components/ui/Feedback";
import { Checkbox, Field, Select, Textarea } from "@/components/ui/Form";
import { Modal } from "@/components/ui/Overlay";
import { useToast } from "@/components/ui/Toast";
import { QUESTION_CATEGORY_LABEL } from "@/lib/constants";
import { errorMessage } from "@/lib/api";
import {
  useCreateInterviewQuestion,
  useDeleteInterviewQuestion,
  useInterviewQuestions,
  useInterviews,
  useUpdateInterviewQuestion,
} from "@/lib/queries";
import type { InterviewQuestion, QuestionCategory } from "@/lib/types";

const STARTER_QUESTIONS: { category: QuestionCategory; prompt: string }[] = [
  { category: "general", prompt: "Tell me about yourself." },
  { category: "project", prompt: "Walk me through a project you are proud of." },
  { category: "technical", prompt: "Describe a technical challenge you solved." },
  { category: "behavioral", prompt: "Tell me about a conflict and how you handled it." },
  { category: "role_specific", prompt: "Why are you interested in this role?" },
];

interface QuestionForm {
  prompt: string;
  category: QuestionCategory;
  notes: string;
  is_prepared: boolean;
  interview_id: string;
}

function emptyForm(interviewId?: string | null): QuestionForm {
  return {
    prompt: "",
    category: "general",
    notes: "",
    is_prepared: false,
    interview_id: interviewId ?? "",
  };
}

function clean(value: string): string | null {
  return value.trim() || null;
}

export function QuestionBankPanel({ interviewId }: { interviewId?: string | null }) {
  const toast = useToast();
  const [category, setCategory] = useState("all");
  const [prepared, setPrepared] = useState("all");
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<InterviewQuestion | null>(null);
  const [form, setForm] = useState<QuestionForm>(() => emptyForm(interviewId));
  const [formError, setFormError] = useState<string | null>(null);

  const questions = useInterviewQuestions({
    category: category === "all" ? undefined : category,
    prepared: prepared === "all" ? undefined : prepared === "prepared",
    interview_id: interviewId ?? undefined,
  });
  const interviews = useInterviews({ scope: "all" });
  const createQuestion = useCreateInterviewQuestion();
  const updateQuestion = useUpdateInterviewQuestion();
  const deleteQuestion = useDeleteInterviewQuestion();

  const items = questions.data?.items ?? [];
  const interviewOptions = interviews.data?.items ?? [];
  const filtersActive = category !== "all" || prepared !== "all";

  function openNew() {
    setEditing(null);
    setForm(emptyForm(interviewId));
    setFormError(null);
    setOpen(true);
  }

  function openEdit(question: InterviewQuestion) {
    setEditing(question);
    setForm({
      prompt: question.prompt,
      category: question.category,
      notes: question.notes ?? "",
      is_prepared: question.is_prepared,
      interview_id: question.interview_id ?? "",
    });
    setFormError(null);
    setOpen(true);
  }

  function save() {
    const prompt = form.prompt.trim();
    if (!prompt) {
      setFormError("Write the question first.");
      return;
    }
    setFormError(null);
    const payload = {
      prompt,
      category: form.category,
      notes: clean(form.notes),
      is_prepared: form.is_prepared,
      interview_id: form.interview_id || null,
    };
    const options = {
      onSuccess: () => {
        setOpen(false);
        toast.success(editing ? "Question updated" : "Question added");
      },
      onError: (mutationError: unknown) => setFormError(errorMessage(mutationError)),
    };
    if (editing) {
      updateQuestion.mutate({ id: editing.id, payload }, options);
    } else {
      createQuestion.mutate(payload, options);
    }
  }

  async function addStarters() {
    try {
      for (const starter of STARTER_QUESTIONS) {
        await createQuestion.mutateAsync({
          ...starter,
          interview_id: interviewId ?? null,
        });
      }
      toast.success("Starter questions added");
    } catch (mutationError) {
      toast.error(errorMessage(mutationError));
    }
  }

  return (
    <section className="space-y-4" aria-labelledby="question-bank-heading">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 id="question-bank-heading" className="text-sm font-semibold text-fg">
            Question bank
          </h3>
          <p className="mt-0.5 text-xs text-muted">
            Prepare answers and mark questions ready. This is your own bank, not AI-generated.
          </p>
        </div>
        <Button
          variant="secondary"
          size="sm"
          onClick={openNew}
          icon={<Plus className="h-4 w-4" />}
        >
          Add question
        </Button>
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Category" htmlFor="question-category-filter">
          <Select
            id="question-category-filter"
            value={category}
            onChange={(event) => setCategory(event.target.value)}
          >
            <option value="all">All categories</option>
            {Object.entries(QUESTION_CATEGORY_LABEL).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Preparation status" htmlFor="question-prepared-filter">
          <Select
            id="question-prepared-filter"
            value={prepared}
            onChange={(event) => setPrepared(event.target.value)}
          >
            <option value="all">All questions</option>
            <option value="prepared">Prepared</option>
            <option value="unprepared">Not prepared</option>
          </Select>
        </Field>
      </div>

      {questions.isLoading ? (
        <LoadingBlock label="Loading questions…" />
      ) : questions.isError ? (
        <ErrorState
          message="Questions could not be loaded."
          onRetry={() => void questions.refetch()}
        />
      ) : items.length === 0 ? (
        <EmptyState
          className="py-10"
          icon={<BookOpen className="h-5 w-5" />}
          title={filtersActive ? "No questions match these filters" : "No questions yet"}
          description={
            filtersActive
              ? "Try another category or preparation status."
              : "Add your own questions, or start with a small practical set."
          }
          action={
            !filtersActive ? (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => void addStarters()}
                loading={createQuestion.isPending}
              >
                Add starter questions
              </Button>
            ) : undefined
          }
        />
      ) : (
        <ul className="space-y-2">
          {items.map((question) => (
            <li key={question.id} className="rounded-xl border border-line bg-surface p-3.5">
              <div className="flex items-start justify-between gap-3">
                <div className="flex flex-wrap items-center gap-1.5">
                  <Badge tone="accent">{QUESTION_CATEGORY_LABEL[question.category]}</Badge>
                  <Badge tone={question.is_prepared ? "success" : "neutral"}>
                    {question.is_prepared ? "Prepared" : "Not prepared"}
                  </Badge>
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  <button
                    type="button"
                    onClick={() => openEdit(question)}
                    aria-label={`Edit question: ${question.prompt}`}
                    className="flex h-7 w-7 items-center justify-center rounded-md text-subdued hover:bg-surface-2 hover:text-fg"
                  >
                    <Pencil className="h-3.5 w-3.5" aria-hidden />
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      deleteQuestion.mutate(question.id, {
                        onError: (mutationError) => toast.error(errorMessage(mutationError)),
                      })
                    }
                    aria-label={`Delete question: ${question.prompt}`}
                    className="flex h-7 w-7 items-center justify-center rounded-md text-subdued hover:bg-danger-soft hover:text-danger"
                  >
                    <Trash2 className="h-3.5 w-3.5" aria-hidden />
                  </button>
                </div>
              </div>
              <p className="mt-2 text-sm font-medium text-fg">{question.prompt}</p>
              {question.notes && (
                <p className="mt-1.5 whitespace-pre-wrap rounded-lg bg-surface-2/60 px-2.5 py-2 text-xs leading-relaxed text-muted">
                  {question.notes}
                </p>
              )}
              <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                <Checkbox
                  label="Prepared"
                  aria-label={`Mark question prepared: ${question.prompt}`}
                  checked={question.is_prepared}
                  onChange={() =>
                    updateQuestion.mutate({
                      id: question.id,
                      payload: { is_prepared: !question.is_prepared },
                    })
                  }
                />
                {question.interview_label && (
                  <span className="text-[11px] text-subdued">
                    Linked to {question.interview_label}
                  </span>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}

      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title={editing ? "Edit question" : "Add question"}
        description="Write the question, add a draft answer, and link it to an interview if it helps."
        size="md"
        footer={
          <>
            <Button variant="ghost" onClick={() => setOpen(false)} disabled={createQuestion.isPending}>
              Cancel
            </Button>
            <Button
              variant="primary"
              onClick={save}
              loading={createQuestion.isPending || updateQuestion.isPending}
            >
              {editing ? "Save question" : "Add question"}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Field label="Question" htmlFor="question-prompt" required>
            <Textarea
              id="question-prompt"
              rows={2}
              maxLength={500}
              value={form.prompt}
              onChange={(event) => setForm({ ...form, prompt: event.target.value })}
              placeholder="e.g. Explain how you would design a rate limiter."
            />
          </Field>
          <Field label="Category" htmlFor="question-category">
            <Select
              id="question-category"
              value={form.category}
              onChange={(event) =>
                setForm({ ...form, category: event.target.value as QuestionCategory })
              }
            >
              {Object.entries(QUESTION_CATEGORY_LABEL).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Preparation notes or draft answer" htmlFor="question-notes">
            <Textarea
              id="question-notes"
              rows={4}
              maxLength={20_000}
              value={form.notes}
              onChange={(event) => setForm({ ...form, notes: event.target.value })}
            />
          </Field>
          <Checkbox
            label="Marked as prepared"
            checked={form.is_prepared}
            onChange={(event) => setForm({ ...form, is_prepared: event.target.checked })}
          />
          <Field
            label="Link to interview"
            htmlFor="question-interview"
            hint="Optional. Questions can live in the bank without an interview."
          >
            <Select
              id="question-interview"
              value={form.interview_id}
              onChange={(event) => setForm({ ...form, interview_id: event.target.value })}
            >
              <option value="">Not linked</option>
              {interviewOptions.map((interview) => (
                <option key={interview.id} value={interview.id}>
                  Round {interview.round_no} · {interview.application.title} —{" "}
                  {interview.application.company_name}
                </option>
              ))}
            </Select>
          </Field>
          {formError && <InlineAlert title="Could not save question">{formError}</InlineAlert>}
        </div>
      </Modal>
    </section>
  );
}
