import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export type EnrollmentState =
  | "Learning"
  | "PendingExam"
  | "Completed"
  | "Retraining";

export type AttemptState = "Submitted" | "Scored" | "Retraining";

export interface CourseSummary {
  course_id: string;
  course_number: string;
  title: string;
  position: string;
  chapter_count: number;
  syllabus_version: string;
  status: string;
  status_label: string;
  enrollment_state: string | null;
  enrollment_label: string | null;
  progress: number | null;
  can_learn: boolean;
  can_exam: boolean;
}

export interface CoursePage {
  items: CourseSummary[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface ChapterView {
  index: number;
  title: string;
  content: string;
  completed: boolean;
}

export interface EnrollmentView {
  environment_id: string;
  organization_id: string;
  enrollment_id: string;
  course_id: string;
  principal_id: string;
  position: string;
  progress: number;
  state: string;
  state_label: string;
  completed_chapters: number[];
  version: string;
  updated_at: string;
}

export interface CourseView {
  course_id: string;
  course_number: string;
  title: string;
  position: string;
  syllabus_version: string;
  status: string;
  status_label: string;
  chapters: ChapterView[];
  enrollment: EnrollmentView | null;
  latest_attempt_id?: string | null;
  can_learn: boolean;
  can_exam: boolean;
}

export interface ExamQuestionView {
  index: number;
  question: string;
  options: string[];
}

export interface ExamView {
  course_id: string;
  course_number: string;
  title: string;
  question_bank_version: string;
  questions: ExamQuestionView[];
  can_submit: boolean;
  latest_attempt_id?: string | null;
}

export interface ScoreBasisView {
  question_index: number;
  question: string;
  your_answer: string;
  correct_answer: string;
  correct: boolean;
  basis?: string | null;
}

export interface AttemptView {
  environment_id: string;
  organization_id: string;
  attempt_id: string;
  attempt_number: string;
  course_id: string;
  principal_id: string;
  question_bank_version: string;
  score: number;
  pass_score: number;
  passed: boolean;
  state: string;
  state_label: string;
  score_basis: ScoreBasisView[];
  retraining_requirement: string | null;
  version: string;
  submitted_at: string;
}

export interface ProgressInput {
  completed_chapters: number[];
  intent: "save" | "complete";
}

export interface AttemptAnswerInput {
  question_index: number;
  answer: string;
}

export interface AttemptInput {
  question_bank_version: string;
  answers: AttemptAnswerInput[];
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function text(value: unknown): boolean {
  return typeof value === "string";
}

function nullableText(value: unknown): boolean {
  return value === null || typeof value === "string";
}

function list(value: unknown, check: (item: unknown) => boolean): boolean {
  return Array.isArray(value) && value.every(check);
}

function validated<T>(check: (value: unknown) => boolean): ValidateFunction<T> {
  return ((value: unknown) => check(value)) as unknown as ValidateFunction<T>;
}

function search(input: Record<string, string | number | undefined>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(input)) {
    if (value === undefined || value === "") continue;
    query.set(key, String(value));
  }
  return query.toString();
}

const courseSummary = validated<CourseSummary>(
  (value) =>
    isRecord(value) &&
    text(value.course_id) &&
    text(value.course_number) &&
    text(value.title) &&
    text(value.position) &&
    typeof value.chapter_count === "number" &&
    text(value.syllabus_version) &&
    text(value.status) &&
    text(value.status_label) &&
    nullableText(value.enrollment_state) &&
    nullableText(value.enrollment_label) &&
    (value.progress === null || typeof value.progress === "number") &&
    typeof value.can_learn === "boolean" &&
    typeof value.can_exam === "boolean",
);

const coursePage = validated<CoursePage>(
  (value) =>
    isRecord(value) &&
    list(value.items, courseSummary) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number" &&
    text(value.as_of),
);

const chapterView = validated<ChapterView>(
  (value) =>
    isRecord(value) &&
    typeof value.index === "number" &&
    text(value.title) &&
    text(value.content) &&
    typeof value.completed === "boolean",
);

const enrollmentView = validated<EnrollmentView>(
  (value) =>
    isRecord(value) &&
    text(value.environment_id) &&
    text(value.organization_id) &&
    text(value.enrollment_id) &&
    text(value.course_id) &&
    text(value.principal_id) &&
    text(value.position) &&
    typeof value.progress === "number" &&
    text(value.state) &&
    text(value.state_label) &&
    list(value.completed_chapters, (item) => typeof item === "number") &&
    text(value.version) &&
    text(value.updated_at),
);

const courseView = validated<CourseView>(
  (value) =>
    isRecord(value) &&
    text(value.course_id) &&
    text(value.course_number) &&
    text(value.title) &&
    text(value.position) &&
    text(value.syllabus_version) &&
    text(value.status) &&
    text(value.status_label) &&
    list(value.chapters, chapterView) &&
    (value.enrollment === null || enrollmentView(value.enrollment)) &&
    (value.latest_attempt_id === undefined ||
      nullableText(value.latest_attempt_id)) &&
    typeof value.can_learn === "boolean" &&
    typeof value.can_exam === "boolean",
);

const examQuestionView = validated<ExamQuestionView>(
  (value) =>
    isRecord(value) &&
    typeof value.index === "number" &&
    text(value.question) &&
    list(value.options, text),
);

const examView = validated<ExamView>(
  (value) =>
    isRecord(value) &&
    text(value.course_id) &&
    text(value.course_number) &&
    text(value.title) &&
    text(value.question_bank_version) &&
    list(value.questions, examQuestionView) &&
    (value.latest_attempt_id === undefined ||
      nullableText(value.latest_attempt_id)) &&
    typeof value.can_submit === "boolean",
);

const scoreBasisView = validated<ScoreBasisView>(
  (value) =>
    isRecord(value) &&
    typeof value.question_index === "number" &&
    text(value.question) &&
    text(value.your_answer) &&
    text(value.correct_answer) &&
    typeof value.correct === "boolean" &&
    (value.basis === undefined || nullableText(value.basis)),
);

const attemptView = validated<AttemptView>(
  (value) =>
    isRecord(value) &&
    text(value.environment_id) &&
    text(value.organization_id) &&
    text(value.attempt_id) &&
    text(value.attempt_number) &&
    text(value.course_id) &&
    text(value.principal_id) &&
    text(value.question_bank_version) &&
    typeof value.score === "number" &&
    typeof value.pass_score === "number" &&
    typeof value.passed === "boolean" &&
    text(value.state) &&
    text(value.state_label) &&
    list(value.score_basis, scoreBasisView) &&
    nullableText(value.retraining_requirement) &&
    text(value.version) &&
    text(value.submitted_at),
);

export function idempotencyKey(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

export function listCourses(
  api: ApiClient,
  input: {
    status?: string | undefined;
    position?: string | undefined;
    query?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<CoursePage> {
  return api.read(
    `/api/v1/training/courses?${search({
      status: input.status,
      position: input.position,
      query: input.query,
      cursor: input.cursor,
      limit: input.limit ?? 8,
    })}`,
    coursePage,
    signal,
  );
}

export function getCourse(
  api: ApiClient,
  courseId: string,
  signal: AbortSignal,
): Promise<CourseView> {
  return api.read(
    `/api/v1/training/courses/${encodeURIComponent(courseId)}`,
    courseView,
    signal,
  );
}

export function saveProgress(
  api: ApiClient,
  courseId: string,
  body: ProgressInput,
  key: string,
  signal: AbortSignal,
): Promise<EnrollmentView> {
  return api.write(
    `/api/v1/training/courses/${encodeURIComponent(courseId)}/progress`,
    body,
    key,
    enrollmentView,
    signal,
  );
}

export function getExam(
  api: ApiClient,
  courseId: string,
  signal: AbortSignal,
): Promise<ExamView> {
  return api.read(
    `/api/v1/training/courses/${encodeURIComponent(courseId)}/exam`,
    examView,
    signal,
  );
}

export function submitAttempt(
  api: ApiClient,
  courseId: string,
  body: AttemptInput,
  key: string,
  signal: AbortSignal,
): Promise<AttemptView> {
  return api.write(
    `/api/v1/training/courses/${encodeURIComponent(courseId)}/attempts`,
    body,
    key,
    attemptView,
    signal,
  );
}

export function getAttempt(
  api: ApiClient,
  attemptId: string,
  signal: AbortSignal,
): Promise<AttemptView> {
  return api.read(
    `/api/v1/training/attempts/${encodeURIComponent(attemptId)}`,
    attemptView,
    signal,
  );
}
