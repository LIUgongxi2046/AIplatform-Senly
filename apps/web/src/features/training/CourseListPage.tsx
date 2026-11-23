import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  ListScreen,
  type ScreenDefinition,
  type TableRow,
} from "../../components/screen";
import { listCourses, type CourseSummary } from "./api";
import { ALL, ENROLLMENT_STATUS_OPTIONS, StateView, exportCsv } from "./support";

const columns = [
  { header: "课程名称" },
  { header: "岗位" },
  { header: "章节" },
  { header: "学习进度" },
  { header: "状态" },
];

function progressLabel(item: CourseSummary): string {
  return item.progress === null ? "未开始" : `${item.progress}%`;
}

function CourseList({
  context,
  api,
  screenId,
  position,
}: {
  context: ScreenProps["context"];
  api: ScreenProps["api"];
  screenId: "O01" | "O02";
  position: string | null;
}) {
  const navigate = useNavigate();
  const [status, setStatus] = useState(ALL);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const pageQuery = useQuery({
    queryKey: resourceKey(context, `training-list-${screenId}`, {
      status,
      position,
      query,
      page,
      pageSize,
    }),
    queryFn: ({ signal }) =>
      listCourses(
        api,
        {
          status:
            status === ALL
              ? undefined
              : ENROLLMENT_STATUS_OPTIONS.find((item) => item.label === status)
                  ?.value,
          position: position ?? undefined,
          query,
          cursor: page === 1 ? undefined : String((page - 1) * pageSize),
          limit: pageSize,
        },
        signal,
      ),
  });
  if (pageQuery.isPending) return <StateView pending error={null}>{null}</StateView>;
  if (pageQuery.error)
    return (
      <StateView pending={false} error={pageQuery.error}>
        {null}
      </StateView>
    );
  const data = pageQuery.data;
  const rows: TableRow[] = data.items.map((item) => ({
    cells: [
      item.title,
      item.position,
      `${item.chapter_count} 章`,
      progressLabel(item),
      item.enrollment_label ?? "未开始",
    ],
    record: { course_id: item.course_id, course_number: item.course_number },
  }));
  const open = (row: TableRow) => {
    const record = row.record as
      | { course_id: string; course_number: string }
      | undefined;
    if (!record) return;
    navigate(`/O03?course=${encodeURIComponent(record.course_id)}`);
  };
  const screen: ScreenDefinition = {
    screen_id: screenId,
    title: screenId === "O01" ? "门店运营" : "岗位课程",
    module: "门店运营",
    layout: "list",
    fields: [],
    sections: [
      { id: "O01", label: "门店运营", href: "#O01" },
      { id: "O02", label: "岗位课程", href: "#O02" },
    ],
    primary_action: screenId === "O01" ? "查询知识" : "继续学习",
    role: "门店员工",
  };
  return (
    <ListScreen
      screen={screen}
      primaryHref={screenId === "O01" ? "#W02" : "#O03"}
      sections={screen.sections}
      currentSection={screenId}
      toolbar={{
        statuses: ENROLLMENT_STATUS_OPTIONS.map((item) => item.label),
        activeStatus: status,
        onStatusChange: (value) => {
          setStatus(value);
          setPage(1);
        },
        query,
        onQueryChange: (value) => {
          setQuery(value);
          setPage(1);
        },
        onExport: () =>
          exportCsv(`课程-${screenId}`, [
            columns.map((column) => column.header),
            ...rows.map((row) => row.cells.map(String)),
          ]),
        searchPlaceholder: "搜索课程名称、岗位",
      }}
      table={{
        columns,
        rows,
        target: "O03",
        onOpen: open,
      }}
      pagination={{
        total: data.total,
        page,
        pageSize,
        onPageChange: setPage,
        onPageSizeChange: (size) => {
          setPageSize(size);
          setPage(1);
        },
      }}
      empty={{
        title: "没有找到相关记录",
        onClear: () => {
          setStatus(ALL);
          setQuery("");
          setPage(1);
        },
      }}
    />
  );
}

export function StoreCourseListPage(props: ScreenProps) {
  return <CourseList {...props} screenId="O01" position={null} />;
}

export function PositionCourseListPage({ context, api, params }: ScreenProps) {
  return (
    <CourseList
      context={context}
      api={api}
      screenId="O02"
      position={params.get("position")}
    />
  );
}
