import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { ProgressBar } from "./ProgressBar";

it("places the pace tick at the club average", () => {
  render(<ProgressBar pct={30} pacePct={55} />);
  expect(screen.getByTestId("pace-tick")).toHaveStyle({ left: "55%" });
  expect(screen.getByTestId("bar-fill")).toHaveStyle({ width: "30%" }); // the bar itself drew
});

it("renders without a tick when nobody has any progress", () => {
  render(<ProgressBar pct={0} pacePct={0} />);
  expect(screen.getByTestId("bar-fill")).toBeInTheDocument(); // rendered, just no tick
  expect(screen.queryByTestId("pace-tick")).not.toBeInTheDocument();
});

it("still draws the tick when only she has not started", () => {
  render(<ProgressBar pct={0} pacePct={40} />);
  expect(screen.getByTestId("pace-tick")).toHaveStyle({ left: "40%" });
  expect(screen.getByTestId("bar-fill")).toHaveStyle({ width: "0%" });
});

it("keeps both marks inside the track whatever the numbers say", () => {
  render(<ProgressBar pct={140} pacePct={-5} />);
  expect(screen.getByTestId("bar-fill")).toHaveStyle({ width: "100%" });
  expect(screen.queryByTestId("pace-tick")).not.toBeInTheDocument(); // a negative pace is no pace
});
