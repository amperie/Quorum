import { describe, expect, it } from "vitest";
import { listPage, parsePage, screenOf } from "./navigation";

describe("workspace routes", () => {
  it("preserves inventory and diagnostic tabs on refresh", () => {
    for (const tab of [5,6]) expect(parsePage("#"+encodeURIComponent(JSON.stringify({run:"r",tab})))).toMatchObject({run:"r",tab});
  });
  it("rejects invalid URLs without breaking startup", () => {
    for (const value of ["#%", "#null", "#[]", "#7"])
      expect(parsePage(value)).toEqual({});
    expect(
      parsePage(
        "#" +
          encodeURIComponent(JSON.stringify({ run: {}, comparison: ["only"] })),
      ),
    ).toEqual({});
    expect(
      parsePage(
        "#" +
          encodeURIComponent(
            JSON.stringify({
              arm: { bad: true },
              filters: { search: "ok", status: [] },
              event: { id: [] },
            }),
          ),
      ),
    ).toEqual({ filters: { search: "ok" } });
  });
  it("returns to the same experiment, arm and filters", () => {
    const page = listPage({
      experiment: "e",
      arm: "a",
      run: "r",
      filters: { search: "seed" },
    });
    expect(page).toMatchObject({
      experiment: "e",
      arm: "a",
      filters: { search: "seed" },
      run: null,
      experimentTab: "Runs",
    });
    expect(screenOf(page)).toBe("experiment");
  });
  it("shows exactly one workspace", () => {
    expect(screenOf({ experiment: "e", run: "r" })).toBe("run");
    expect(screenOf({ experiment: "e", comparison: ["a", "b"] })).toBe(
      "comparison",
    );
    expect(screenOf({})).toBe("experiments");
  });
});
// The shared spaces and task-evidence tabs must survive saved URL navigation.
it("preserves extension and information-space tabs", () => {
  for (const tab of [7, 8]) expect(parsePage(`#${encodeURIComponent(JSON.stringify({run:"run",tab}))}`).tab).toBe(tab);
});
