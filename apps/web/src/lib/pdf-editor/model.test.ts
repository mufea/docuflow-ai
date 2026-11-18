import { describe, expect, it } from "vitest";
import { annotationContains, createPages, hasEdits, hitTest, movePage, normalizeBox, removePageAt, rotatePage } from "./model";

describe("pdf editor model", () => {
  it("creates one working page per source page", () => {
    expect(createPages(3).map((page) => page.sourceIndex)).toEqual([0, 1, 2]);
  });

  it("normalizes drag boxes and hit-tests them", () => {
    const box = { id: "1", type: "cover" as const, color: "#fff", ...normalizeBox(80, 10, 20, 40) };
    expect(box).toMatchObject({ x: 20, y: 10, width: 60, height: 30 });
    expect(annotationContains(box, 25, 20)).toBe(true);
    expect(hitTest([box], 0, 0)).toBeNull();
  });

  it("rotates, reorders, and refuses to delete the last page", () => {
    const pages = createPages(2);
    expect(rotatePage(pages, 0, 90)[0].rotation).toBe(90);
    expect(movePage(pages, 0, 1).map((page) => page.sourceIndex)).toEqual([1, 0]);
    expect(removePageAt(pages, 0)).toHaveLength(1);
    expect(removePageAt(createPages(1), 0)).toHaveLength(1);
  });

  it("detects edits", () => {
    const pages = createPages(1);
    expect(hasEdits(pages)).toBe(false);
    expect(hasEdits(rotatePage(pages, 0, 90))).toBe(true);
  });
});
