import { PAGE_SIZE_OPTIONS } from "./catalog-constants";

export interface PaginationProps {
  total: number | string | null;
  page: number;
  pageSize: number;
  onPageChange: (page: number) => void;
  onPageSizeChange: (size: number) => void;
  pageSizes?: readonly number[];
  hasNextPage?: boolean;
  onLastPage?: () => void;
}

/**
 * 表格分页，对应原型 `pagination()`（app.js:59）。
 * 首页、上一页、下一页、末页按当前页输出 `disabled`。
 */
export function Pagination({
  total,
  page,
  pageSize,
  onPageChange,
  onPageSizeChange,
  pageSizes = PAGE_SIZE_OPTIONS,
  hasNextPage,
  onLastPage,
}: PaginationProps) {
  if (
    !Number.isSafeInteger(page) ||
    page < 1 ||
    !Number.isSafeInteger(pageSize) ||
    pageSize < 1
  )
    throw new Error("分页位置和每页条数必须为正整数");
  if (typeof total === "number" && !Number.isSafeInteger(total))
    throw new Error("超出安全整数范围的记录总数必须使用字符串");
  if (total === null && (hasNextPage === undefined || onLastPage === undefined))
    throw new Error("未知总数的分页需要当前cursor状态及末页读取操作");
  const count = total === null ? null : BigInt(total);
  if (count !== null && count < 0n) throw new Error("记录总数不能小于零");
  const size = BigInt(pageSize);
  const pages =
    count === null ? null : count === 0n ? 1n : (count + size - 1n) / size;
  const numbers = [page - 1, page, page + 1].filter(
    (number) =>
      Number.isSafeInteger(number) &&
      number >= 1 &&
      (pages === null
        ? number <= page + (hasNextPage ? 1 : 0)
        : BigInt(number) <= pages),
  );
  const finalPage =
    hasNextPage === undefined ? BigInt(page) === pages : !hasNextPage;
  const maximum =
    pages === null || pages > BigInt(Number.MAX_SAFE_INTEGER)
      ? undefined
      : Number(pages);
  const last = () => {
    if (onLastPage) {
      onLastPage();
      return;
    }
    if (maximum === undefined)
      throw new Error("当前总页数需要服务端cursor末页操作");
    onPageChange(maximum);
  };
  return (
    <div className="table-footer pagination">
      <span>{total === null ? "记录总数尚未取得" : `共 ${total} 条`}</span>
      <div>
        <select
          id="page-size"
          aria-label="每页条数"
          value={pageSize}
          onChange={(event) => onPageSizeChange(Number(event.target.value))}
        >
          {pageSizes.map((size) => (
            <option key={size} value={size}>
              {size} 条 / 页
            </option>
          ))}
        </select>
        <button
          className="button"
          data-page="1"
          disabled={page === 1}
          onClick={() => onPageChange(1)}
        >
          首页
        </button>
        <button
          className="button"
          data-page={page - 1}
          disabled={page === 1}
          onClick={() => onPageChange(page - 1)}
        >
          上一页
        </button>
        {numbers.map((number) => (
          <button
            key={number}
            className={
              number === page
                ? "button page-number selected"
                : "button page-number"
            }
            data-page={number}
            aria-label={`第 ${number} 页`}
            aria-current={number === page ? "page" : undefined}
            onClick={() => onPageChange(number)}
          >
            {number}
          </button>
        ))}
        <span>
          {page} / {pages?.toString() ?? "—"}
        </span>
        <button
          className="button"
          data-page={page + 1}
          disabled={finalPage}
          onClick={() => onPageChange(page + 1)}
        >
          下一页
        </button>
        <button
          className="button"
          data-page={pages?.toString()}
          disabled={finalPage}
          onClick={last}
        >
          末页
        </button>
        <label>
          跳至{" "}
          <input
            id="page-jump"
            aria-label="跳至页码"
            type="number"
            min="1"
            max={maximum}
            value={page}
            onChange={(event) => {
              const entered = Number(event.target.value);
              if (!Number.isSafeInteger(entered) || entered < 1) return;
              const next =
                maximum === undefined ? entered : Math.min(maximum, entered);
              onPageChange(next);
            }}
          />
        </label>
      </div>
    </div>
  );
}
