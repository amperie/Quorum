import type { PageState } from "./types";

export function parsePage(hash: string): PageState {
  try {
    const page = JSON.parse(decodeURIComponent(hash.replace(/^#/, "")));
    if (!page || typeof page !== "object" || Array.isArray(page)) return {};
    for (const key of ["run", "experiment", "arm", "screen", "experimentTab"])
      if (page[key] != null && typeof page[key] !== "string") delete page[key];
    if (![0, 1, 2, 3, 4, 5, 6, 7, 8].includes(page.tab)) delete page.tab;
    if (page.filters)
      page.filters = Object.fromEntries(
        Object.entries(page.filters).filter(
          ([key, value]) =>
            [
              "search",
              "sort",
              "status",
              "scenario",
              "arm",
              "split",
              "campaign_kind",
              "template_id",
              "config_hash",
            ].includes(key) && typeof value === "string",
        ),
      );
    if (
      page.event &&
      (!page.event.id ||
        typeof page.event.id !== "string" ||
        typeof page.event.run !== "string")
    )
      delete page.event;
    if (
      !Array.isArray(page.comparison) ||
      page.comparison.length < 2 ||
      page.comparison.length > 20 ||
      page.comparison.some((id: unknown) => typeof id !== "string")
    )
      delete page.comparison;
    return page;
  } catch {
    return {};
  }
}

export function screenOf(page: PageState) {
  return page.run
    ? "run"
    : page.comparison
      ? "comparison"
      : page.experiment
        ? "experiment"
        : page.screen === "runs"
          ? "runs"
          : "experiments";
}

export function listPage(page: PageState): PageState {
  return {
    ...page,
    screen: page.experiment ? "experiment" : "runs",
    experimentTab: "Runs",
    run: null,
    comparison: null,
    event: null,
  };
}
