const objectFamilies: ReadonlyArray<readonly [readonly string[], string]> = [
  [
    [
      "D02",
      "D03",
      "D04",
      "D05",
      "D06",
      "D07",
      "D08",
      "D09",
      "D10",
      "D11",
      "D12",
      "D13",
      "D14",
      "D15",
    ],
    "project",
  ],
  [
    [
      "F02",
      "F03",
      "F04",
      "F05",
      "F06",
      "F07",
      "F08",
      "F09",
      "F10",
      "F11",
      "F12",
      "F13",
      "F14",
    ],
    "flow",
  ],
  [["A02"], "agent"],
  [["S02", "S03", "S04", "S05", "S06"], "skill"],
  [["T02", "T03", "T04", "T06", "T09"], "tool"],
  [["T12", "T13", "T05", "T10", "T14"], "api"],
  [["M03", "M04", "M05", "M06", "M07", "M08", "M12"], "model"],
  [["N02", "N03", "N06"], "source"],
  [["N05"], "batch"],
  [["N08", "N09", "N10", "N11", "N13", "N14"], "definition"],
  [["N16"], "table"],
  [
    ["R02", "R03", "R04", "R05", "R06", "R07", "R08", "R09", "L07", "L17"],
    "run",
  ],
  [["V04"], "alert"],
  [
    ["K04", "K05", "K06", "K07", "K08", "K09", "K11", "K12", "K14", "K19"],
    "document",
  ],
  [["K17"], "personal"],
  [["K18", "K21"], "submission"],
  [["B27", "B02", "B26"], "request"],
  [
    [
      "B03",
      "B04",
      "B05",
      "B06",
      "B07",
      "B08",
      "B09",
      "B10",
      "B11",
      "B12",
      "B13",
      "B14",
      "B18",
      "B25",
    ],
    "scene",
  ],
  [["Z04", "Z05", "Z06", "Z07"], "device"],
  [["U09", "G03"], "employee"],
  [["Y23"], "session"],
  [["W13"], "artifact"],
  [["U04"], "call"],
];

export function objectIdentity(screen_id: string, params: URLSearchParams) {
  if (params.has("object_id")) return params.get("object_id");
  if (screen_id === "R09" && params.has("devrun")) return params.get("devrun");
  if (screen_id === "J08" && params.has("feedback") && !params.has("project"))
    return params.get("feedback");
  if (
    (/^[FJ]/.test(screen_id) || ["K10", "K13"].includes(screen_id)) &&
    params.has("project")
  )
    return params.get("project");
  const family = objectFamilies.find(([pages]) => pages.includes(screen_id));
  return family ? params.get(family[1]) : null;
}

export function discoverable(screen_id: string, role: string) {
  if (["Y22", "Y23", "K20", "K21", "U08", "U09", "H03"].includes(screen_id))
    return role === "governance";
  if (screen_id === "H02") return role !== "developer";
  if (role === "employee")
    return (
      /^[HWAOEIPCQ]/.test(screen_id) ||
      /^Y(0[1-9]|1\d|20|21)$/.test(screen_id) ||
      [
        "K01",
        "K15",
        "K16",
        "K17",
        "K18",
        "K19",
        "B01",
        "B02",
        "B26",
        "B27",
        "B19",
        "B20",
        "B21",
        "B22",
        "B23",
        "B24",
        "R02",
        "R03",
        "R04",
        "R05",
        "R06",
        "U04",
        "L03",
        "L04",
        "L05",
        "L06",
        "X02",
        "X03",
        "X04",
      ].includes(screen_id)
    );
  if (role === "developer")
    return (
      !/^[GZ]/.test(screen_id) &&
      (!/^K/.test(screen_id) ||
        ["K01", "K10", "K13", "K15", "K16", "K17", "K18", "K19"].includes(
          screen_id,
        )) &&
      (!/^B/.test(screen_id) ||
        ["B01", "B02", "B26", "B27"].includes(screen_id))
    );
  return !/^D/.test(screen_id) || ["D01", "D04", "D05"].includes(screen_id);
}
