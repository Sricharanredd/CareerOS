import { ListChecks, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/Button";
import { EmptyState, ErrorState, LoadingBlock } from "@/components/ui/Feedback";
import { Checkbox, Field, Input } from "@/components/ui/Form";
import { useToast } from "@/components/ui/Toast";
import { errorMessage } from "@/lib/api";
import {
  useCreateChecklistItem,
  useDeleteChecklistItem,
  useInterviewChecklist,
  useSeedInterviewChecklist,
  useUpdateChecklistItem,
} from "@/lib/queries";

export function ChecklistPanel({ interviewId }: { interviewId: string }) {
  const toast = useToast();
  const checklist = useInterviewChecklist(interviewId);
  const createItem = useCreateChecklistItem();
  const updateItem = useUpdateChecklistItem();
  const deleteItem = useDeleteChecklistItem();
  const seedChecklist = useSeedInterviewChecklist();
  const [label, setLabel] = useState("");
  const [error, setError] = useState<string | null>(null);

  function addItem() {
    const trimmed = label.trim();
    if (!trimmed) {
      setError("Give the checklist item a name.");
      return;
    }
    setError(null);
    createItem.mutate(
      { interviewId, label: trimmed },
      {
        onSuccess: () => setLabel(""),
        onError: (mutationError) => setError(errorMessage(mutationError)),
      },
    );
  }

  function remove(id: string) {
    deleteItem.mutate(id, {
      onError: (mutationError) => toast.error(errorMessage(mutationError)),
    });
  }

  function seed() {
    seedChecklist.mutate(interviewId, {
      onError: (mutationError) => toast.error(errorMessage(mutationError)),
    });
  }

  if (checklist.isLoading) return <LoadingBlock label="Loading checklist…" />;
  if (checklist.isError) {
    return (
      <ErrorState
        message="The preparation checklist could not be loaded."
        onRetry={() => void checklist.refetch()}
      />
    );
  }

  const data = checklist.data;
  if (!data) return null;

  return (
    <section className="space-y-4" aria-labelledby="checklist-heading">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 id="checklist-heading" className="text-sm font-semibold text-fg">
            Preparation checklist
          </h3>
          <p className="mt-0.5 text-xs text-muted">
            {data.completed} of {data.total} complete
          </p>
        </div>
        <span className="text-sm font-semibold text-fg">{data.progress}%</span>
      </div>

      <div
        className="h-2 overflow-hidden rounded-full bg-surface-3"
        role="progressbar"
        aria-label="Checklist progress"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={data.progress}
      >
        <div
          className="h-full rounded-full bg-accent transition-all"
          style={{ width: `${data.progress}%` }}
        />
      </div>

      {data.items.length === 0 ? (
        <EmptyState
          className="py-8"
          icon={<ListChecks className="h-5 w-5" />}
          title="No checklist items yet"
          description="Start with the standard preparation list, then add anything specific to this interview."
          action={
            <Button
              variant="secondary"
              size="sm"
              onClick={seed}
              loading={seedChecklist.isPending}
            >
              Add standard checklist
            </Button>
          }
        />
      ) : (
        <ul className="space-y-1">
          {data.items.map((item) => (
            <li
              key={item.id}
              className="group flex items-start justify-between gap-3 rounded-lg px-1 py-1.5 hover:bg-surface-2/60"
            >
              <Checkbox
                id={`checklist-${item.id}`}
                label={
                  <span className={item.completed ? "text-muted line-through" : undefined}>
                    {item.label}
                  </span>
                }
                checked={item.completed}
                onChange={() =>
                  updateItem.mutate({
                    id: item.id,
                    payload: { completed: !item.completed },
                  })
                }
              />
              <button
                type="button"
                onClick={() => remove(item.id)}
                aria-label={`Delete ${item.label}`}
                className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-subdued opacity-0 transition-opacity hover:bg-danger-soft hover:text-danger group-hover:opacity-100 focus:opacity-100"
              >
                <Trash2 className="h-3.5 w-3.5" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}

      <div className="flex items-end gap-2 border-t border-line pt-3">
        <Field label="Add a checklist item" htmlFor="checklist-new" error={error ?? undefined} className="flex-1">
          <Input
            id="checklist-new"
            value={label}
            maxLength={250}
            placeholder="e.g. Review the take-home prompt"
            onChange={(event) => setLabel(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                addItem();
              }
            }}
          />
        </Field>
        <Button
          variant="secondary"
          onClick={addItem}
          loading={createItem.isPending}
          icon={<Plus className="h-4 w-4" />}
        >
          Add
        </Button>
      </div>
    </section>
  );
}
