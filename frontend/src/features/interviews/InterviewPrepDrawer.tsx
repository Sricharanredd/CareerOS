import { useState } from "react";

import { Badge } from "@/components/ui/Badge";
import { ErrorState, LoadingBlock } from "@/components/ui/Feedback";
import { Drawer } from "@/components/ui/Overlay";
import { Tabs } from "@/components/ui/Tabs";
import { ChecklistPanel } from "@/features/interviews/ChecklistPanel";
import { ImprovementAreasPanel } from "@/features/interviews/ImprovementAreasPanel";
import { InterviewNotesForm } from "@/features/interviews/InterviewNotesForm";
import { QuestionBankPanel } from "@/features/interviews/QuestionBankPanel";
import { INTERVIEW_OUTCOME_LABEL, INTERVIEW_TYPE_LABEL } from "@/lib/constants";
import { formatDateTime } from "@/lib/format";
import { useInterview } from "@/lib/queries";

type PrepTab = "prepare" | "questions" | "debrief" | "improve";

const TABS: { value: PrepTab; label: string }[] = [
  { value: "prepare", label: "Prepare" },
  { value: "questions", label: "Questions" },
  { value: "debrief", label: "Debrief" },
  { value: "improve", label: "Improve" },
];

export function InterviewPrepDrawer({
  interviewId,
  onClose,
}: {
  interviewId: string | null;
  onClose: () => void;
}) {
  const [tab, setTab] = useState<PrepTab>("prepare");
  const interview = useInterview(interviewId);

  const data = interview.data;

  return (
    <Drawer
      open={Boolean(interviewId)}
      onClose={onClose}
      title={data ? `Round ${data.round_no} · ${data.application.company_name}` : "Interview preparation"}
      subtitle={
        data ? (
          <span className="flex flex-wrap items-center gap-2">
            <span>
              {INTERVIEW_TYPE_LABEL[data.type]} · {formatDateTime(data.scheduled_at)}
            </span>
            <Badge tone={data.outcome === "passed" ? "success" : data.outcome === "failed" ? "danger" : "neutral"}>
              {INTERVIEW_OUTCOME_LABEL[data.outcome]}
            </Badge>
          </span>
        ) : undefined
      }
      width="max-w-3xl"
    >
      {interview.isLoading ? (
        <LoadingBlock label="Loading interview…" />
      ) : interview.isError || !data ? (
        <ErrorState
          message="This interview could not be loaded."
          onRetry={() => void interview.refetch()}
        />
      ) : (
        <div className="space-y-5">
          <Tabs<PrepTab> items={TABS} value={tab} onChange={setTab} />
          {tab === "prepare" && (
            <div className="space-y-6">
              <ChecklistPanel interviewId={data.id} />
              <div className="border-t border-line pt-5">
                <InterviewNotesForm
                  key={`${data.id}-${data.updated_at}-before`}
                  interview={data}
                  mode="before"
                />
              </div>
            </div>
          )}
          {tab === "questions" && <QuestionBankPanel interviewId={data.id} />}
          {tab === "debrief" && (
            <InterviewNotesForm
              key={`${data.id}-${data.updated_at}-after`}
              interview={data}
              mode="after"
            />
          )}
          {tab === "improve" && <ImprovementAreasPanel interviewId={data.id} />}
        </div>
      )}
    </Drawer>
  );
}
