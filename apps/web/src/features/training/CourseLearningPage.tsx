import { useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  DetailScreen,
  type FieldEntry,
  type ScreenDefinition,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import {
  getCourse,
  saveProgress,
  type CourseView,
  type ProgressInput,
} from "./api";
import { StateView } from "./support";

export function CourseLearningPage({ context, api, params }: ScreenProps) {
  const courseId = params.get("course");
  const course = useQuery({
    queryKey: resourceKey(context, "training-course", { courseId }),
    queryFn: ({ signal }) => getCourse(api, courseId!, signal),
    enabled: courseId !== null,
  });
  if (courseId === null)
    return (
      <StateView pending={false} error={new Error("缺少课程编号")}>
        {null}
      </StateView>
    );
  if (course.isLoading)
    return (
      <StateView pending error={null}>
        {null}
      </StateView>
    );
  if (course.error)
    return (
      <StateView pending={false} error={course.error}>
        {null}
      </StateView>
    );
  if (!course.data)
    return <StateView pending={false} empty error={null}>{null}</StateView>;
  return (
    <LearningContent
      key={`${courseId}/${course.data.syllabus_version}`}
      api={api}
      data={course.data}
      readSaved={() => course.refetch({ throwOnError: true })}
    />
  );
}

function LearningContent({
  api,
  data,
  readSaved,
}: {
  api: ScreenProps["api"];
  data: CourseView;
  readSaved: () => Promise<unknown>;
}) {
  const [draft, setDraft] = useState<number[] | null>(null);
  const submission = useRef<{ input: string; key: string } | null>(null);
  const completed =
    draft ??
    data.chapters.filter((item) => item.completed).map(({ index }) => index);
  const progress = useMutation({
    mutationFn: async (input: ProgressInput) => {
      const fingerprint = JSON.stringify(input);
      if (submission.current?.input !== fingerprint) {
        submission.current = {
          input: fingerprint,
          key: `progress-${crypto.randomUUID()}`,
        };
      }
      await saveProgress(
        api,
        data.course_id,
        input,
        submission.current.key,
        new AbortController().signal,
      );
      await readSaved();
    },
    onSuccess: () => {
      setDraft(null);
      submission.current = null;
    },
  });
  const enrollment = data.enrollment;
  const courseParam = encodeURIComponent(data.course_id);
  const examHref = `#O04?course=${courseParam}`;
  const fields: FieldEntry[] = [
    { name: "课程版本", value: data.syllabus_version },
    { name: "适用岗位", value: data.position },
    { name: "章节数量", value: `${data.chapters.length} 章` },
    {
      name: "学习进度",
      value: enrollment === null ? "未开始" : `${enrollment.progress}%`,
    },
    { name: "学习状态", value: enrollment?.state_label ?? "未开始" },
  ];
  const screen: ScreenDefinition = {
    screen_id: "O03",
    title: data.title,
    module: "门店运营",
    layout: "detail",
    fields,
    sections: [
      { id: "O02", label: "岗位课程", href: "#O02" },
      { id: "O03", label: "课程学习", href: `#O03?course=${courseParam}` },
      { id: "O04", label: "岗位考核", href: examHref },
    ],
    primary_action: "进入岗位考核",
    role: "门店员工",
  };
  const body = (
    <div>
      {data.chapters.map((chapter) => (
        <section key={chapter.index} className="section-space">
          <h3>
            {chapter.index + 1} · {chapter.title}
          </h3>
          <p>{chapter.content}</p>
          <label>
            <input
              type="checkbox"
              checked={completed.includes(chapter.index)}
              disabled={progress.isPending}
              onChange={({ target }) =>
                setDraft(
                  target.checked
                    ? [...completed, chapter.index].sort(
                        (first, second) => first - second,
                      )
                    : completed.filter((index) => index !== chapter.index),
                )
              }
            />
            完成{chapter.title}
          </label>
          {chapter.completed ? (
            <span className="pill green">已完成</span>
          ) : null}
        </section>
      ))}
      <div className="form-actions">
        <button
          type="button"
          className="button"
          disabled={progress.isPending || draft === null}
          onClick={() =>
            progress.mutate({
              completed_chapters: completed,
              intent:
                completed.length === data.chapters.length ? "complete" : "save",
            })
          }
        >
          保存学习进度
        </button>
        {enrollment?.state === "Retraining" && (
          <button
            type="button"
            className="button"
            disabled={progress.isPending}
            onClick={() =>
              progress.mutate({ completed_chapters: [], intent: "save" })
            }
          >
            开始复训
          </button>
        )}
      </div>
      {progress.error && <ErrorPanel error={progress.error} />}
    </div>
  );
  return (
    <DetailScreen
      screen={screen}
      parent={{ id: "O02", label: "岗位课程", href: "#O02" }}
      primaryHref={examHref}
      sections={screen.sections}
      currentSection="O03"
      fields={fields}
      document={{
        tag: "内部资料",
        title: data.title,
        body,
      }}
      related={[
        {
          id: "O04",
          label: "进入岗位考核",
          href: examHref,
        },
        ...(data.latest_attempt_id
          ? [
              {
                id: "O05",
                label: "查看考核结果",
                href: `#O05?attempt=${encodeURIComponent(data.latest_attempt_id)}`,
              },
            ]
          : []),
      ]}
    />
  );
}
