import { expect, it } from "vitest";
import { formatNumber, formatOutcome, formatSimTime } from "./format";

it("preserves short simulated event times instead of rounding them to zero", () => {
  expect(formatSimTime(91, 300)).toBe("91 µs");
  expect(formatSimTime(91, 3000)).toBe("0.091 ms");
  expect(formatSimTime(5250000, 6000000)).toBe("5.3 seconds");
  expect(formatSimTime(30000000, 120000000)).toBe("0.5 min");
});

it("caps displayed numbers at two decimals without changing values", () => {
  for (const [value, text] of [
    [23.969949, "23.97"],
    [-7.416309, "-7.42"],
    [1.999, "2"],
    [12, "12"],
    [-0.0001, "0"],
  ])
    expect(formatNumber(value)).toBe(text);
  const outcome = { value: 23.969949, units: "%" };
  expect(formatOutcome(outcome, {})).toBe("23.97 %");
  expect(outcome.value).toBe(23.969949);
  expect(formatNumber("9007199254740993")).toBe("9007199254740993");
});

it("uses explicit pack display metadata regardless of configuration shape", () => {
  const market = { instruments: [{ currency: "USD" }] };
  for (const params of [market, { market }]) {
    const run = { config_json: { scenario_params: params } };
    for (const [value, expected] of [
      [-1728, "-$17.28"],
      [1, "$0.01"],
      [0, "$0.00"],
      [123456, "$1,234.56"],
    ])
      expect(formatOutcome({ value, units: "currency minor units", display_divisor: 100, display_units: "USD" }, run)).toBe(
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
