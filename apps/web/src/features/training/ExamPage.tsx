import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  FormScreen,
  type FieldEntry,
  type FieldValue,
  type ScreenDefinition,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import {
  getExam,
  submitAttempt,
  type AttemptInput,
  type ExamView,
} from "./api";
import { StateView, formatTime } from "./support";

export function ExamPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const courseId = params.get("course");
  const exam = useQuery({
    queryKey: resourceKey(context, "training-exam", { courseId }),
    queryFn: ({ signal }) => getExam(api, courseId!, signal),
    enabled: courseId !== null,
  });
  if (courseId === null)
    return (
      <StateView pending={false} error={new Error("缺少课程编号")}>
        {null}
      </StateView>
    );
  if (exam.isLoading)
    return (
      <StateView pending error={null}>
        {null}
      </StateView>
    );
  if (exam.error)
    return (
      <StateView pending={false} error={exam.error}>
        {null}
      </StateView>
    );
  if (!exam.data)
    return <StateView pending={false} empty error={null}>{null}</StateView>;
  return (
    <ExamForm
      key={`${courseId}/${exam.data.question_bank_version}`}
      api={api}
      courseId={courseId}
      exam={exam.data}
      onSubmitted={(attemptId) =>
        navigate(`/O05?attempt=${encodeURIComponent(attemptId)}`)
      }
      onCancel={() => navigate(`/O03?course=${encodeURIComponent(courseId)}`)}
    />
  );
}

function ExamForm({
  api,
  courseId,
  exam,
  onSubmitted,
  onCancel,
}: {
  api: ScreenProps["api"];
  courseId: string;
  exam: ExamView;
  onSubmitted: (attemptId: string) => void;
  onCancel: () => void;
}) {
  const [fields, setFields] = useState<FieldEntry[]>(() =>
    exam.questions.map((question, index) => ({
      name: `第 ${index + 1} 题 · ${question.question}`,
      value: ["请选择答案", ...question.options],
    })),
  );
  const [missing, setMissing] = useState<number | null>(null);
  const submission = useRef<{ fingerprint: string; key: string }>(null);
  const request = useRef<AbortController>(null);
  useEffect(() => () => request.current?.abort(), []);
  const mutation = useMutation({
    mutationFn: ({
      input,
      key,
      controller,
    }: {
      input: AttemptInput;
      key: string;
      controller: AbortController;
    }) => submitAttempt(api, courseId, input, key, controller.signal),
    onSuccess: (attempt, { controller }) => {
      if (!controller.signal.aborted) onSubmitted(attempt.attempt_id);
    },
    onSettled: () => {
      request.current = null;
    },
  });
  const submit = () => {
    if (request.current) return;
    const answers = exam.questions.map((question, index) => {
      const field = fields[index];
      if (!field) throw new Error(`第 ${index + 1} 题尚未初始化作答字段`);
      const selected = Array.isArray(field.value)
        ? String(field.value[0] ?? "")
        : String(field.value ?? "");
      return { question_index: question.index, answer: selected };
    });
    const missingIndex = answers.findIndex(
      ({ answer }) => answer === "请选择答案",
    );
    if (missingIndex >= 0) {
      setMissing(missingIndex);
      return;
    }
    setMissing(null);
    const input = {
      question_bank_version: exam.question_bank_version,
      answers,
    };
    const fingerprint = JSON.stringify(input);
    if (submission.current?.fingerprint !== fingerprint)
      submission.current = { fingerprint, key: `exam-${crypto.randomUUID()}` };
    const controller = new AbortController();
    request.current = controller;
    mutation.mutate({ input, key: submission.current.key, controller });
  };
  const change = (name: string, next: FieldValue) => {
    if (missing !== null && fields[missing]?.name === name) setMissing(null);
    setFields((current) =>
      current.map((field) => {
        if (field.name !== name) return field;
        if (Array.isArray(field.value)) {
          const selected = String(next);
          const rest = field.value.filter((option) => option !== selected);
          return { ...field, value: [selected, ...rest] };
        }
        return { ...field, value: next };
      }),
    );
  };
  const courseParam = encodeURIComponent(courseId);
  const learnHref = `#O03?course=${courseParam}`;
  const latestResult = exam.latest_attempt_id
    ? {
        id: "O05",
        label: "查看最近答卷",
        href: `#O05?attempt=${encodeURIComponent(exam.latest_attempt_id)}`,
      }
    : undefined;
  const screen: ScreenDefinition = {
    screen_id: "O04",
    title: `${exam.title}考核`,
    module: "门店运营",
    layout: "form",
    fields,
    sections: [
      { id: "O03", label: "课程学习", href: learnHref },
      { id: "O04", label: "岗位考核", href: `#O04?course=${courseParam}` },
      ...(latestResult ? [{ ...latestResult, label: "考核结果" }] : []),
    ],
    primary_action: "提交答卷",
    role: "门店员工",
  };
  return (
    <>
      <FormScreen
        screen={screen}
        parent={{
          id: "O03",
          label: "课程学习",
          href: learnHref,
        }}
        sections={screen.sections}
        currentSection="O04"
        fields={fields}
        onFieldChange={change}
        onSubmit={submit}
        onCancel={onCancel}
        submitting={mutation.isPending}
        feedback={
          missing === null ? null : (
            <p className="caption" role="alert">
              第 {missing + 1} 题尚未选择答案
            </p>
          )
        }
        operator="门店员工"
        updatedAt={formatTime(new Date().toISOString())}
        objectTitle={`${exam.title} · 题库 ${exam.question_bank_version}`}
        related={latestResult ? [latestResult] : []}
      />
      {mutation.error ? <ErrorPanel error={mutation.error} /> : null}
      {mutation.isPending ? (
        <p className="caption" role="status">
          正在提交答卷并评分
        </p>
      ) : null}
    </>
  );
}
