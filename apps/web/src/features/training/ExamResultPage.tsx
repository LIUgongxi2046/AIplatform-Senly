import { useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  DetailScreen,
  type FieldEntry,
  type ScreenDefinition,
} from "../../components/screen";
import { getAttempt } from "./api";
import { StateView, formatTime } from "./support";

export function ExamResultPage({ context, api, params }: ScreenProps) {
  const attemptId = params.get("attempt");
  const attempt = useQuery({
    queryKey: resourceKey(context, "training-attempt", { attemptId }),
    queryFn: ({ signal }) => getAttempt(api, attemptId!, signal),
    enabled: attemptId !== null,
  });
  if (attemptId === null)
    return (
      <StateView pending={false} error={new Error("缺少答卷编号")}>
        {null}
      </StateView>
    );
  if (attempt.isLoading)
    return (
      <StateView pending error={null}>
        {null}
      </StateView>
    );
  if (attempt.error)
    return (
      <StateView pending={false} error={attempt.error}>
        {null}
      </StateView>
    );
  if (!attempt.data)
    return <StateView pending={false} empty error={null}>{null}</StateView>;
  const data = attempt.data;
  const courseParam = encodeURIComponent(data.course_id);
  const examHref = `#O04?course=${courseParam}`;
  const resultHref = `#O05?attempt=${encodeURIComponent(data.attempt_id)}`;
  const fields: FieldEntry[] = [
    { name: "答卷编号", value: data.attempt_number },
    { name: "成绩", value: `${data.score} / ${data.pass_score}` },
    { name: "考核结果", value: data.passed ? "已通过" : "未通过" },
    { name: "完成时间", value: formatTime(data.submitted_at) },
    { name: "评分依据", value: `岗位题库 ${data.question_bank_version}` },
    {
      name: "复训要求",
      value: data.retraining_requirement ?? "无",
    },
    { name: "学习状态", value: data.state_label },
  ];
  const screen: ScreenDefinition = {
    screen_id: "O05",
    title: "考核结果",
    module: "门店运营",
    layout: "detail",
    fields,
    sections: [
      { id: "O04", label: "岗位考核", href: examHref },
      { id: "O05", label: "考核结果", href: resultHref },
    ],
    primary_action: "再次练习",
    role: "门店员工",
  };
  const body = (
    <div>
      {data.score_basis.map((item) => (
        <section key={item.question_index} className="section-space">
          <h3>
            {item.question_index + 1} · {item.question}
          </h3>
          <p>你的答案：{item.your_answer}</p>
          <p>正确答案：{item.correct_answer}</p>
          {item.basis && <p>评分依据：{item.basis}</p>}
          <span className={`pill ${item.correct ? "green" : "amber"}`}>
            {item.correct ? "正确" : "待复习"}
          </span>
        </section>
      ))}
    </div>
  );
  return (
    <DetailScreen
      screen={screen}
      parent={{ id: "O04", label: "岗位考核", href: examHref }}
      primaryHref={`#O03?course=${courseParam}`}
      sections={screen.sections}
      currentSection="O05"
      fields={fields}
      document={{
        tag: "答卷与依据",
        title: data.attempt_number,
        body,
      }}
      related={[
        {
          id: "O03",
          label: "回看课程内容",
          href: `#O03?course=${courseParam}`,
        },
      ]}
    />
  );
}
