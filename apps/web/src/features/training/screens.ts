import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  O01: () =>
    import("./CourseListPage").then((module) => ({
      default: module.StoreCourseListPage,
    })),
  O02: () =>
    import("./CourseListPage").then((module) => ({
      default: module.PositionCourseListPage,
    })),
  O03: () =>
    import("./CourseLearningPage").then((module) => ({
      default: module.CourseLearningPage,
    })),
  O04: () =>
    import("./ExamPage").then((module) => ({
      default: module.ExamPage,
    })),
  O05: () =>
    import("./ExamResultPage").then((module) => ({
      default: module.ExamResultPage,
    })),
};
