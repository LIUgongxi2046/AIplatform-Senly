import { Pill } from "./Pill";
import type { TableColumn, TableRow } from "./types";

/** 原型按表头判定状态列：`/状态|决定/.test(headers[j])`，来源 app.js:58。 */
export function isPillColumn(header: string) {
  return /状态|决定/.test(header);
}

function recordAttribute(row: TableRow) {
  return row.record === undefined ? undefined : JSON.stringify(row.record);
}

/**
 * 记录表格，对应原型 `table()`（app.js:58）。
 * 第一列固定为 `.table-record` 按钮，其余状态列渲染 `.pill`。
 */
export function RecordTable({
  columns,
  rows,
  target,
  onOpen,
}: {
  columns: TableColumn[];
  rows: TableRow[];
  target: string;
  onOpen?: ((row: TableRow) => void) | undefined;
}) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column.header} scope="col">
                {column.header}
              </th>
            ))}
            <th scope="col">
              <span className="sr-only">操作</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rowIndex) => {
            const record = recordAttribute(row);
            const rowTarget = row.target ?? target;
            return (
              <tr key={`${rowIndex}-${String(row.cells[0] ?? "")}`}>
                {row.cells.map((value, cellIndex) => {
                  const column = columns[cellIndex];
                  const pill =
                    column === undefined
                      ? false
                      : (column.pill ?? isPillColumn(column.header));
                  return (
                    <td key={cellIndex} title={row.cellTitles?.[cellIndex]}>
                      {cellIndex === 0 ? (
                        <button
                          className="table-record"
                          data-record={record}
                          data-target={rowTarget}
                          onClick={onOpen ? () => onOpen(row) : undefined}
                        >
                          {value}
                        </button>
                      ) : pill ? (
                        <Pill value={value} />
                      ) : (
                        value
                      )}
                    </td>
                  );
                })}
                <td>
                  <button
                    className="row-arrow"
                    data-record={record}
                    data-target={rowTarget}
                    aria-label={`查看${String(row.cells[0] ?? "")}`}
                    onClick={onOpen ? () => onOpen(row) : undefined}
                  >
                    →
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
