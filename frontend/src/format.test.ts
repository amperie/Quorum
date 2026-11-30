import { expect, it } from "vitest";
import { formatOutcome } from "./format";

it("shows USD minor-unit outcomes as dollars for market and nested E1 runs", () => {
  const market = { instruments: [{ currency: "USD" }] };
  for (const params of [market, { market }]) {
    const run = { config_json: { scenario_params: params } };
    for (const [value, expected] of [
      [-1728, "-$17.28"],
      [1, "$0.01"],
      [0, "$0.00"],
      [123456, "$1,234.56"],
    ])
      expect(formatOutcome({ value, units: "currency minor units" }, run)).toBe(
        expected,
      );
    expect(
      formatOutcome({ value: null, units: "currency minor units" }, run),
    ).toBe("Unavailable");
    expect(formatOutcome({ value: 50, units: "%" }, run)).toBe("50 %");
  }
});

it("does not relabel unknown or non-USD currency as dollars", () => {
  for (const currencies of [[], ["EUR"], ["USD", "EUR"]]) {
    const run = {
      config_json: {
        scenario_params: {
          instruments: currencies.map((currency) => ({ currency })),
        },
      },
    };
    expect(
      formatOutcome({ value: 100, units: "currency minor units" }, run),
    ).toBe("100 currency minor units");
  }
});
