import { Activity } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { WorkSections } from "./WorkSections";

test("selects one section and restores contents when the cached route reopens", () => {
  const work = <WorkSections />;
  const { rerender } = render(<Activity mode="visible">{work}</Activity>);
  const contents = screen.getByRole("button", { name: "目次" });
  const details = screen.getByRole("button", { name: "詳細" });
  const check = (selected: boolean) => {
    expect(details).toHaveAttribute("aria-pressed", String(selected));
    expect(contents).toHaveAttribute("aria-pressed", String(!selected));
  };
  check(false);
  fireEvent.click(details);
  check(true);
  fireEvent.click(contents);
  check(false);
  fireEvent.click(details);
  check(true);
  rerender(<Activity mode="hidden">{work}</Activity>);
  rerender(<Activity mode="visible">{work}</Activity>);
  check(false);
});
